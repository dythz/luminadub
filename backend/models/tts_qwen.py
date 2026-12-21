import logging
import queue
import re
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

from config import Config
from models import model_cache
from utils import SRTCue

logger = logging.getLogger("dubbing")

MAX_TTS_CHARS = 250

# Translation output mangles decimals/versions ("Gamma 2 .2", "Rec .709"),
# which TTS models can't read and tend to babble on. Well-formed numbers get
# spelled out ("2,2" -> "dois vírgula dois").
_SPLIT_DECIMAL_RE = re.compile(r"(\d)\s+([.,])\s*(\d)")  # "2 .2" -> "2.2"
_LEADING_DOT_NUM_RE = re.compile(r"(?<![\w.,])\.(\d)")   # ".709" -> "709"
_DOT_DECIMAL_RE = re.compile(r"(\d)\.(\d{1,2}|\d{4,})\b")  # "2.2" -> "2,2" (pt decimal comma; "1.000" stays a thousand)
_REPEATED_WORD_RE = re.compile(r"\b(\w+)(\s+\1\b)+", re.IGNORECASE)  # "nós nós" -> "nós"

# Generous ceiling on how long a cue's audio may be: Portuguese speech runs at
# ~12-16 chars/s, so anything past ~6.7 chars/s plus a margin is babble,
# moaning or a hang, not speech.
_MAX_SEC_BASE = 1.5
_MAX_SEC_PER_CHAR = 0.15
_DIGIT_WEIGHT = 4  # a digit expands into a whole spoken word


def _clean_text(text: str) -> str:
    text = text.strip()
    words = text.split()
    if len(words) > 5:
        unique = set(words)
        if len(unique) < len(words) * 0.3:
            text = " ".join(list(dict.fromkeys(words))[:20])
    text = _SPLIT_DECIMAL_RE.sub(r"\1\2\3", text)
    text = _LEADING_DOT_NUM_RE.sub(r"\1", text)
    text = _DOT_DECIMAL_RE.sub(r"\1,\2", text)
    text = _REPEATED_WORD_RE.sub(r"\1", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:MAX_TTS_CHARS]


def _max_expected_seconds(text: str) -> float:
    chars = sum(_DIGIT_WEIGHT if c.isdigit() else 1 for c in text if not c.isspace())
    return _MAX_SEC_BASE + chars * _MAX_SEC_PER_CHAR


def _normalize_voice(wav: np.ndarray) -> np.ndarray:
    """Mesmo volume para todas as falas (e para todas as pessoas do vídeo)."""
    if len(wav) == 0:
        return wav
    rms = float(np.sqrt(np.mean(np.square(wav.astype(np.float64)))))
    if rms <= 1e-6:
        return wav
    gain_db = max(-_MAX_GAIN_DB, min(_MAX_GAIN_DB, _TARGET_RMS_DBFS - 20 * np.log10(rms)))
    out = wav * (10 ** (gain_db / 20))
    peak = float(np.max(np.abs(out)))
    if peak > 0.98:
        out = out * (0.98 / peak)
    return out.astype(np.float32)


def _trim_silence(wav: np.ndarray, sr: int, pad_ms: float = 80.0) -> np.ndarray:
    """Cut leading/trailing silence and faint tail noise."""
    frame = int(sr * 0.02)
    n = len(wav) // frame
    if n < 3:
        return wav
    rms = np.sqrt((wav[: n * frame].reshape(n, frame).astype(np.float64) ** 2).mean(axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    active = np.where(db > db.max() - 40)[0]
    if not len(active):
        return wav
    pad = int(sr * pad_ms / 1000)
    start = max(active[0] * frame - pad, 0)
    end = min((active[-1] + 1) * frame + pad, len(wav))
    return wav[start:end]

# Qwen's ICL cloning wants a few seconds of clean speech plus its exact transcript.
REF_MIN_SEC = 6.0
REF_MAX_SEC = 12.0
REF_MAX_GAP_SEC = 0.4
_MIN_SEC_FOR_TEXT = 0.3  # non-empty text that comes out shorter than this was dropped
_CODEC_FPS = 24000 / 1920  # Qwen3-TTS 12Hz tokenizer: 12.5 codec frames per second of audio
# Volume das falas: vozes diferentes saem com níveis diferentes e a dublagem
# pulava de volume. Deixa cada fala no mesmo RMS, com ganho limitado para não
# levantar o ruído de uma fala fraca.
_TARGET_RMS_DBFS = -20.0
_MAX_GAIN_DB = 6.0
_SILENT_RMS_DBFS = -45.0


def pick_reference_window(en_cues: list[SRTCue], score_fn=None) -> tuple[float, float, str] | None:
    """Run of back-to-back English cues lasting REF_MIN_SEC..REF_MAX_SEC to clone from.
    Only looks at the middle 80% of the video (intros/outros carry music, other
    voices). With score_fn(start, end) -> float the cleanest window wins,
    otherwise the longest."""
    windows = []
    n = len(en_cues)
    first, last = (n // 10, n - n // 10) if n > 20 else (0, n)
    for i in range(first, last):
        start = en_cues[i].start
        j = i
        while (j + 1 < last
               and en_cues[j + 1].start - en_cues[j].end <= REF_MAX_GAP_SEC
               and en_cues[j + 1].end - start <= REF_MAX_SEC):
            j += 1
        if en_cues[j].end - start >= REF_MIN_SEC:
            windows.append((start, en_cues[j].end, " ".join(c.text for c in en_cues[i:j + 1])))
    if not windows:
        return None
    if score_fn is None:
        return max(windows, key=lambda w: w[1] - w[0])
    return max(windows, key=lambda w: score_fn(w[0], w[1]))


def reference_scorer(work_dir: Path):
    """Score a candidate clip: confident words, little music under the voice,
    longer is slightly better. Uses what earlier stages already produced."""
    import json
    words = []
    wp = work_dir / "en_words.json"
    if wp.exists():
        try:
            words = json.loads(wp.read_text(encoding="utf-8"))
        except Exception:
            words = []
    vocals, background = work_dir / "vocals.wav", work_dir / "background.wav"
    have_stems = vocals.exists() and background.exists()

    def rms(path, start, end):
        info = sf.info(str(path))
        data, _ = sf.read(str(path), start=int(start * info.samplerate), stop=int(end * info.samplerate))
        return float(np.sqrt(np.mean(np.square(data, dtype=np.float64)))) if len(data) else 0.0

    def score(start, end):
        probs = [w.get("probability", 0.5) for w in words if start <= w["start"] < end]
        conf = sum(probs) / len(probs) if probs else 0.5
        clean = 1.0
        if have_stems:
            v, b = rms(vocals, start, end), rms(background, start, end)
            clean = v / (v + b + 1e-9)  # 1.0 = voice only, 0.5 = as loud as the music
        return conf * clean * (0.85 + 0.15 * min((end - start) / REF_MAX_SEC, 1.0))

    return score


def cut_reference_clip(vocals_path: Path, start: float, end: float, out_path: Path) -> Path:
    info = sf.info(str(vocals_path))
    pad = 0.1
    a = max(int((start - pad) * info.samplerate), 0)
    b = min(int((end + pad) * info.samplerate), info.frames)
    data, sr = sf.read(str(vocals_path), start=a, stop=b)
    if data.ndim > 1:
        data = data.mean(axis=1)
    sf.write(str(out_path), data, sr)
    return out_path


_load_lock = threading.Lock()
_preload_thread: threading.Thread | None = None
_slot_limit = 99  # lowered if a parallel copy ever fails to fit in VRAM
# Prompts de voz já prontos (o mesmo narrador se repete em todas as aulas do
# curso): evita reextrair embedding e tokens do clipe a cada vídeo.
_prompt_cache: dict = {}


def _fast_available(config: Config) -> bool:
    if config.QWEN_BACKEND != "faster":
        return False
    try:
        import faster_qwen3_tts  # noqa: F401
        return True
    except ImportError:
        logger.warning("[QWEN] faster-qwen3-tts not installed; using the plain transformers backend")
        return False


def _model_key(config: Config, use_fast: bool, slot: int = 0) -> tuple:
    key = ("qwen3-tts", config.QWEN_TTS_MODEL, "faster" if use_fast else "hf")
    return key if slot == 0 else key + (f"slot{slot}",)


def _gpu_count(config: Config) -> int:
    if config.DEVICE == "cpu":
        return 0
    try:
        if not torch.cuda.is_available():
            return 0
        return max(1, torch.cuda.device_count())
    except Exception:
        return 0


def _slot_device(config: Config, slot: int) -> str:
    """Placa de cada cópia paralela da voz: com 2 GPUs, a cópia 2 vai para a 2ª.

    Com uma placa só (o caso comum), continua tudo em cuda:0.
    """
    count = _gpu_count(config)
    if count == 0:
        return "cpu"
    return f"cuda:{slot % count}" if count > 1 else "cuda:0"


def _build_model(config: Config, use_fast: bool, device: str = "cuda:0"):
    from transformers.utils import logging as hf_logging
    # qwen_tts logs "<x>_config is None" on every load and every batch, and
    # transformers repeats "Setting pad_token_id" per generate() — pure noise.
    logging.getLogger("qwen_tts").setLevel(logging.WARNING)
    hf_logging.set_verbosity_error()
    from config import qwen_torch_dtype
    dtype = qwen_torch_dtype(config) if config.DEVICE != "cpu" else torch.float32
    logger.info(f"[QWEN] Loading {config.QWEN_TTS_MODEL} ({'CUDA graphs' if use_fast else 'transformers'}, {str(dtype).replace('torch.', '')}, {device})...")
    from models.weight_prefetch import prefetch_weights
    prefetch_weights(config.QWEN_TTS_MODEL, label="QWEN")
    if use_fast:
        # Same weights, decode loop replayed as CUDA graphs: ~2x the
        # throughput of batched transformers generation on a 3060, less VRAM.
        from faster_qwen3_tts import FasterQwen3TTS
        return FasterQwen3TTS.from_pretrained(config.QWEN_TTS_MODEL, device=device, dtype=dtype)
    from qwen_tts import Qwen3TTSModel
    return Qwen3TTSModel.from_pretrained(
        config.QWEN_TTS_MODEL,
        device_map=device,
        dtype=dtype,
        # flash_attention_2 has no Windows wheels; sdpa is PyTorch's built-in fast path.
        attn_implementation="sdpa",
    )


def get_model(config: Config, use_fast: bool, slot: int = 0, warm: bool = True):
    """Cached model for this slot, loading it if needed. The lock makes a
    caller wait for a background preload instead of loading a second copy.
    CUDA-graph warmup (capture) only ever runs from the caller's thread with
    warm=True — capturing while another thread uses the GPU is not safe."""
    key = _model_key(config, use_fast, slot)
    with _load_lock:
        model = model_cache.get(key)
        if model is None:
            t0 = time.time()
            device = _slot_device(config, slot)
            # Constrói já dentro da placa do slot: tensores internos criados no
            # dispositivo padrão (cuda:0) quebravam a captura da cópia 2.
            with torch.cuda.device(device):
                model = _build_model(config, use_fast, device)
            model_cache.put(key, model)
            logger.info(f"[QWEN] Slot {slot} weights loaded in {time.time() - t0:.1f}s")
        # A captura também fica sob o lock: o preload em segundo plano pode
        # estar carregando outra cópia na GPU, e capturar junto derrubava o
        # processo com "captures_underway.empty()".
        if warm and use_fast and not getattr(model, "_luminadub_warm", False):
            t0 = time.time()
            from gpu_manager import GPUManager
            GPUManager._capturing = True
            try:
                # A captura aloca streams e memória na placa ATUAL: sem entrar na
                # placa do slot, capturar a cópia da GPU 1 falhava.
                with torch.cuda.device(_slot_device(config, slot)):
                    model.warmup()
            finally:
                GPUManager._capturing = False
            model._luminadub_warm = True
            logger.info(f"[QWEN] Slot {slot} warmed up in {time.time() - t0:.1f}s")
    return model


def _log_vram() -> None:
    """Free VRAM after the voice models are in. On Windows a full card doesn't
    error, it silently spills into system RAM and gets slow — so warn early."""
    try:
        free_b, total_b = torch.cuda.mem_get_info()
    except Exception:
        return
    free_gb, total_gb = free_b / 1024**3, total_b / 1024**3
    logger.info(f"[QWEN] VRAM livre depois de carregar a voz: {free_gb:.1f} de {total_gb:.1f} GB")
    if free_gb < 0.8:
        logger.warning("[QWEN] VRAM quase cheia: pode transbordar pra RAM e ficar LENTO. "
                       "Se a voz ficar mais lenta, use DUB_QWEN_PARALLEL=1")


def preload_async(config: Config) -> None:
    """Start loading Qwen's weights in the background so they're ready when
    the voice stage starts; Demucs/Whisper/translation run meanwhile."""
    global _preload_thread
    if not config.QWEN_PRELOAD or config.tts_engine != "qwen":
        return
    use_fast = _fast_available(config)
    if model_cache.get(_model_key(config, use_fast)) is not None:
        return  # already loaded (warm from a previous video)
    if _preload_thread is not None and _preload_thread.is_alive():
        return

    slots = min(max(1, int(config.QWEN_PARALLEL)), _slot_limit) if use_fast else 1

    def _run():
        for slot in range(slots):
            try:
                get_model(config, use_fast, slot=slot, warm=False)
            except Exception as e:
                logger.warning(f"[QWEN] Background preload of slot {slot} failed ({e}); will load at the voice stage")
                break

    _preload_thread = threading.Thread(target=_run, name="qwen-preload", daemon=True)
    _preload_thread.start()
    logger.info("[QWEN] Preloading Qwen3-TTS in the background")


class QwenTTSWrapper:
    def __init__(self, config: Config):
        self.config = config
        self.model = None
        self.prompt = None
        # Vozes extras (uma por pessoa detectada no vídeo), por id "S1", "S2"...
        self.prompts: dict[str, list] = {}
        # Os mesmos prompts por cópia paralela: cada placa tem os seus tensores.
        self.slot_prompts: list[dict] = []
        self.fast = None
        self.fast_pool = []

    def load(self, reference_audio: str, ref_text: str | None = None, br_accent: bool = False,
             voices: dict[str, str] | None = None) -> None:
        self.fast = None
        self.fast_pool = []
        use_fast = _fast_available(self.config)
        cached = get_model(self.config, use_fast, slot=0)
        if use_fast:
            self.fast = cached
            self.model = cached.model  # the underlying Qwen3TTSModel, for building voice prompts
            self.fast_pool = [cached]
            # Extra copies so several cues generate at once (big GPUs only).
            global _slot_limit
            wanted = min(max(1, int(self.config.QWEN_PARALLEL)), _slot_limit)
            for slot in range(1, wanted):
                try:
                    self.fast_pool.append(get_model(self.config, use_fast, slot=slot))
                except Exception as e:
                    # Not enough VRAM for another copy: remember it so later
                    # videos don't retry, and go on with what we have.
                    _slot_limit = slot
                    logger.warning(f"[QWEN] Parallel slot {slot} unavailable ({e}); using {len(self.fast_pool)}")
                    torch.cuda.empty_cache()
                    break
            if len(self.fast_pool) > 1:
                logger.info(f"[QWEN] Generating {len(self.fast_pool)} cues at a time")
            _log_vram()
        else:
            self.model = cached

        if br_accent:
            self.prompt = self._br_accent_prompt(reference_audio)
            if self.prompt is not None:
                self._build_slot_prompts(reference_audio, ref_text, voices)
                return
        # Without a transcript only the speaker embedding is used (x-vector mode):
        # same timbre, a bit less of the original speaking style.
        self.prompt = self._voice_prompt(self.model, reference_audio, ref_text, x_vector_only=not ref_text)
        logger.info(f"[QWEN] Voice prompt ready ({'ICL' if ref_text else 'x-vector only'})")
        # Mais de uma pessoa no vídeo: cada uma clona a própria voz.
        for speaker, ref in (voices or {}).items():
            if not ref or ref == reference_audio:
                continue
            try:
                self.prompts[speaker] = self._voice_prompt(self.model, ref, x_vector_only=True)
            except Exception as e:
                logger.warning(f"[QWEN] Voz de {speaker} falhou ({e}); usando a do narrador")
        if self.prompts:
            logger.info(f"[QWEN] {len(self.prompts) + 1} vozes prontas: narrador + {', '.join(self.prompts)}")
        self._build_slot_prompts(reference_audio, ref_text, voices)

    def _build_slot_prompts(self, reference_audio, ref_text, voices) -> None:
        """Cada cópia paralela roda numa placa: os prompts precisam existir lá."""
        self.slot_prompts = [{None: self.prompt, **self.prompts}]
        for slot, fast in enumerate(self.fast_pool[1:], start=1):
            try:
                mapping = {None: self._voice_prompt(fast.model, reference_audio, ref_text, x_vector_only=not ref_text)}
                for speaker, ref in (voices or {}).items():
                    if ref and ref != reference_audio:
                        mapping[speaker] = self._voice_prompt(fast.model, ref, x_vector_only=True)
            except Exception as e:
                logger.warning(f"[QWEN] Prompts da cópia {slot} falharam ({e}); usando os da 1ª placa")
                mapping = dict(self.slot_prompts[0])
            self.slot_prompts.append(mapping)

    def _voice_prompt(self, model, ref_audio, ref_text=None, x_vector_only=True):
        """create_voice_clone_prompt com cache pelo arquivo e pela placa."""
        path = Path(ref_audio)
        try:
            stat = path.stat()
            stamp = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            stamp = None
        device = str(getattr(model, "device", "") or "")
        key = (self.config.QWEN_TTS_MODEL, str(path), stamp, ref_text or "", bool(x_vector_only), device)
        if stamp is not None and key in _prompt_cache:
            return _prompt_cache[key]
        prompt = model.create_voice_clone_prompt(
            ref_audio=ref_audio, ref_text=ref_text, x_vector_only_mode=x_vector_only,
        )
        if stamp is not None:
            if len(_prompt_cache) >= 8:
                _prompt_cache.pop(next(iter(_prompt_cache)))
            _prompt_cache[key] = prompt
        return prompt

    def _br_accent_prompt(self, reference_audio: str):
        """Timbre from the reference voice, speaking style from a pt-BR example.
        Cloning an English speaker straight into Portuguese drifts towards a
        European accent; the ICL example is what sets the accent, the speaker
        embedding is what sets whose voice it sounds like."""
        from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem

        accent_dir = Path(self.config.QWEN_ACCENT_DIR)
        examples = sorted(accent_dir.glob("*.wav")) if accent_dir.exists() else []
        if not examples:
            logger.warning(f"[QWEN] No pt-BR accent examples in {accent_dir}; cloning without them")
            return None

        target = self.model.create_voice_clone_prompt(ref_audio=reference_audio, x_vector_only_mode=True)[0]
        best, best_sim = None, -2.0
        for wav in examples:
            key = ("qwen3-accent", str(wav))
            item = model_cache.get(key)
            if item is None:
                text = wav.with_suffix(".txt").read_text(encoding="utf-8").strip()
                item = model_cache.put(key, self.model.create_voice_clone_prompt(ref_audio=str(wav), ref_text=text)[0])
            # Pick the example closest to the target voice (e.g. male vs female),
            # so its intonation doesn't fight the timbre.
            sim = torch.nn.functional.cosine_similarity(
                item.ref_spk_embedding.float().flatten(), target.ref_spk_embedding.float().flatten(), dim=0
            ).item()
            if sim > best_sim:
                best, best_sim = (wav, item), sim

        wav, item = best
        logger.info(f"[QWEN] pt-BR accent from '{wav.stem}' (similarity {best_sim:.2f})")
        hybrid = [VoiceClonePromptItem(
            ref_code=item.ref_code,
            ref_spk_embedding=target.ref_spk_embedding,
            x_vector_only_mode=False,
            icl_mode=True,
            ref_text=item.ref_text,
        )]
        if self.config.QWEN_ANCHOR_TRIES <= 0:
            return hybrid
        return self._self_anchor(hybrid, target.ref_spk_embedding, item.ref_text)

    def _self_anchor(self, hybrid, target_emb, text: str):
        """Replace the pt-BR example with the target voice saying it.
        With the stock example as ICL context, many cues drift towards the
        example speaker's timbre and the dub audibly switches voices between
        lines. So: say the example text a few times with the hybrid prompt, keep
        the take closest to the target voice, and use *that* as the ICL context —
        the context is now the target speaker already speaking pt-BR."""
        import librosa
        from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem

        spk_sr = self.model.model.speaker_encoder_sample_rate
        target = target_emb.float().flatten()
        self.prompt = hybrid
        best = None
        for _ in range(self.config.QWEN_ANCHOR_TRIES):
            wavs, sr = self._generate([text])
            take = _trim_silence(np.asarray(wavs[0], dtype=np.float32), sr)
            if self._looks_broken(take, sr, text):
                continue
            y = librosa.resample(take, orig_sr=sr, target_sr=spk_sr) if sr != spk_sr else take
            emb = torch.as_tensor(self.model.model.extract_speaker_embedding(audio=y, sr=spk_sr)).float().flatten()
            sim = torch.nn.functional.cosine_similarity(emb.to(target.device), target, dim=0).item()
            if best is None or sim > best[0]:
                best = (sim, take, sr)
        if best is None:
            logger.warning("[QWEN] Self-anchor takes all broken; keeping the stock pt-BR example")
            return hybrid
        sim, take, sr = best
        item = self.model.create_voice_clone_prompt(ref_audio=(take, sr), ref_text=text)[0]
        logger.info(f"[QWEN] Voice prompt ready (self-anchored pt-BR take, similarity to target {sim:.3f})")
        return [VoiceClonePromptItem(
            ref_code=item.ref_code,
            ref_spk_embedding=target_emb,
            x_vector_only_mode=False,
            icl_mode=True,
            ref_text=text,
        )]

    def _generate(self, texts: list[str], fast=None, prompt=None, **kwargs) -> tuple[list[np.ndarray], int]:
        # The checkpoint allows 8192 codec frames (~11 min) per item, and a batch
        # runs until its longest item stops — so one cue that never stops holds
        # the whole batch for minutes. Cap at a bit over the "broken" threshold:
        # a runaway gets cut early and still fails _looks_broken, so it's retried.
        if fast is None:
            fast = self.fast
        if prompt is None:
            prompt = self.prompt
        if fast is not None:
            # CUDA-graph path decodes one item at a time (no batching).
            wavs, sr = [], 24000
            for t in texts:
                out, sr = fast.generate_voice_clone(
                    text=t,
                    language=self.config.QWEN_LANGUAGE,
                    voice_clone_prompt=prompt,
                    max_new_tokens=int(_CODEC_FPS * _max_expected_seconds(t) * 1.15) + 12,
                    temperature=kwargs.get("temperature", self.config.QWEN_TEMPERATURE),
                    append_silence=False,
                )
                wavs.append(np.asarray(out[0], dtype=np.float32).flatten())
            return wavs, sr
        longest = max(_max_expected_seconds(t) for t in texts)
        kwargs.setdefault("max_new_tokens", int(_CODEC_FPS * longest * 1.15) + 12)
        kwargs.setdefault("temperature", self.config.QWEN_TEMPERATURE)
        return self.model.generate_voice_clone(
            text=texts,
            language=[self.config.QWEN_LANGUAGE] * len(texts),
            voice_clone_prompt=prompt * len(texts),
            **kwargs,
        )

    def _looks_broken(self, wav: np.ndarray, sr: int, text: str) -> bool:
        dur = len(wav) / sr
        too_short = dur < _MIN_SEC_FOR_TEXT and len(text.strip()) >= 4  # "Ok." can be short
        silent = bool(len(wav)) and float(np.sqrt(np.mean(np.square(wav.astype(np.float64))))) < 10 ** (_SILENT_RMS_DBFS / 20)
        return too_short or silent or dur > _max_expected_seconds(text)

    def _finish_cue(self, cue, text, wav, sr, segments_dir: Path, fast=None, prompt=None) -> str:
        """Retry a broken take (babble/too short), trim silence, write the wav."""
        wav = np.asarray(wav, dtype=np.float32)
        attempt = 0
        while self._looks_broken(wav, sr, text) and attempt < self.config.QWEN_MAX_RETRIES:
            attempt += 1
            logger.warning(
                f"[QWEN] Cue {cue.index}: {len(wav) / sr:.1f}s for {len(text)} chars, retry {attempt}"
            )
            retry, sr = self._generate(
                [text], fast=fast, prompt=prompt,
                temperature=max(self.config.QWEN_TEMPERATURE - 0.2 * attempt, 0.3),
            )
            wav = np.asarray(retry[0], dtype=np.float32)
        wav = _normalize_voice(_trim_silence(wav, sr))
        out_path = segments_dir / f"{cue.index:03d}.wav"
        sf.write(str(out_path), wav, sr)
        return str(out_path)

    def _synthesize_parallel(self, todo, segments_dir: Path, results: dict, progress=None) -> None:
        """Each Qwen copy runs in its own thread on its own CUDA stream, pulling
        cues from a shared queue (longest first, so no copy is left with one
        long cue at the end). A copy that errors puts its cue back and stops;
        whatever is left is finished one at a time on the first copy."""
        jobs: queue.Queue = queue.Queue()
        for item in sorted(todo, key=lambda ctp: len(ctp[1]), reverse=True):
            jobs.put(item)
        total = len(todo)
        lock = threading.Lock()
        done = [0]
        t0 = time.time()

        def _worker(fast, prompts, device):
            with torch.cuda.device(device):
                stream = torch.cuda.Stream()
                with torch.cuda.stream(stream):
                    while True:
                        try:
                            cue, text, speaker = jobs.get_nowait()
                        except queue.Empty:
                            return
                        prompt = prompts.get(speaker) or prompts.get(None)
                        try:
                            wavs, sr = self._generate([text], fast=fast, prompt=prompt)
                            path = self._finish_cue(cue, text, wavs[0], sr, segments_dir, fast=fast, prompt=prompt)
                        except Exception as e:
                            logger.warning(f"[QWEN] Parallel copy failed on cue {cue.index} ({e}); handing it back")
                            jobs.put((cue, text, speaker))
                            return
                        with lock:
                            results[cue.index] = path
                            done[0] += 1
                            n = done[0]
                        if progress:
                            rate = n / max(time.time() - t0, 1e-6)
                            progress(n / total, f"{n}/{total} cues ({len(self.fast_pool)} ao mesmo tempo, {rate:.1f}/s)")

        threads = []
        for i, fast in enumerate(self.fast_pool):
            prompts = self.slot_prompts[i] if i < len(self.slot_prompts) else self.slot_prompts[0]
            device = getattr(getattr(fast, "model", None), "device", None) or torch.device(f"cuda:{i % max(1, _gpu_count(self.config))}")
            threads.append(threading.Thread(target=_worker, args=(fast, prompts, device), daemon=True))
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        torch.cuda.synchronize()

        # Leftovers (every copy failed): finish them on the main copy, one by one.
        while not jobs.empty():
            cue, text, speaker = jobs.get_nowait()
            prompt = self.prompts.get(speaker, self.prompt)
            wavs, sr = self._generate([text], prompt=prompt)
            results[cue.index] = self._finish_cue(cue, text, wavs[0], sr, segments_dir, prompt=prompt)
            done[0] += 1
            if progress:
                progress(done[0] / total, f"{done[0]}/{total} cues")

    def _say(self, text: str) -> str:
        """Dicionário de pronúncia: troca só a fala, a legenda continua igual."""
        from pronunciations import apply
        return apply(text, getattr(self.config, "PRONUNCIATIONS", None) or {})

    def synthesize_batch(self, cues: list[SRTCue], segments_dir: Path, progress=None,
                         speaker_of: dict | None = None) -> list[str | None]:
        speaker_of = speaker_of or {}
        items = [(c, self._say(_clean_text(c.text))) for c in cues]
        results: dict[int, str | None] = {}
        batch_size = self.config.QWEN_BATCH_SIZE

        # Uma fila por pessoa: cada lote usa o prompt da voz certa.
        groups: dict[str, list] = {}
        for c, t in items:
            if not t:
                results[c.index] = None
                continue
            groups.setdefault(speaker_of.get(c.index, ""), []).append((c, t))

        # Sorted by length so each batch holds similar-length cues: a batch takes
        # as long as its longest cue, so mixing one long line with short ones
        # leaves the GPU padding the short ones for nothing.
        todo = []
        batches: list[tuple] = []
        for speaker, group in groups.items():
            group.sort(key=lambda ct: len(ct[1]))
            todo.extend((c, t, speaker) for c, t in group)

            # Batch by text length as well as count: VRAM grows with the longest
            # output in the batch, and 8 long cues at once is what filled a 12GB card.
            cur, cur_chars = [], 0
            for item in group:
                if cur and (len(cur) >= batch_size or cur_chars + len(item[1]) > self.config.QWEN_BATCH_CHARS):
                    batches.append((speaker, cur))
                    cur, cur_chars = [], 0
                cur.append(item)
                cur_chars += len(item[1])
            if cur:
                batches.append((speaker, cur))

        if len(self.fast_pool) > 1 and len(todo) > 1:
            self._synthesize_parallel(todo, segments_dir, results, progress)
            return [results.get(c.index) for c in cues]

        done = 0
        while batches:
            speaker, batch = batches.pop(0)
            prompt = self.prompts.get(speaker, self.prompt)
            try:
                wavs, sr = self._generate([t for _, t in batch], prompt=prompt)
            except torch.cuda.OutOfMemoryError:
                if len(batch) == 1:
                    raise
                # Lote grande demais para a VRAM livre: divide ao meio e segue.
                torch.cuda.empty_cache()
                half = len(batch) // 2
                logger.warning(f"[QWEN] Sem VRAM para {len(batch)} falas juntas; tentando {half} + {len(batch) - half}")
                batches[:0] = [(speaker, batch[:half]), (speaker, batch[half:])]
                continue
            for (cue, text), wav in zip(batch, wavs):
                results[cue.index] = self._finish_cue(cue, text, wav, sr, segments_dir, prompt=prompt)
            done += len(batch)
            if progress:
                progress(done / max(len(todo), 1), f"{done}/{len(todo)} cues")

        return [results.get(c.index) for c in cues]

    def unload(self):
        # Model stays in model_cache for the next job; drop per-video voice state.
        self.prompt = None
        self.prompts = {}
        self.slot_prompts = []
        self.model = None
        self.fast = None
        self.fast_pool = []
        try:
            for index in range(torch.cuda.device_count()):
                with torch.cuda.device(index):
                    torch.cuda.empty_cache()
        except Exception:
            pass
