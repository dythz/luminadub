import os
import sys
from pathlib import Path
from dataclasses import dataclass, field

_BASE = Path(os.environ.get("APP_BASE_DIR", str(Path(__file__).parent)))
_QWEN_DIR = _BASE / "data" / "models" / "qwen3-tts"
_QWEN_LOCAL = str(_QWEN_DIR / "Qwen3-TTS-12Hz-1.7B-Base")
QWEN_SIZES = ("1.7B", "0.6B")


def qwen_model_for(size: str) -> str:
    """Pasta local do modelo de voz desse tamanho; se não tiver, a outra que
    estiver instalada; se nenhuma, o id do Hugging Face (baixa sozinho)."""
    order = [size] + [s for s in QWEN_SIZES if s != size]
    for s in order:
        local = _QWEN_DIR / f"Qwen3-TTS-12Hz-{s}-Base"
        if (local / "model.safetensors").exists():
            return str(local)
    return f"Qwen/Qwen3-TTS-12Hz-{size}-Base"

@dataclass
class Config:
    BASE_DIR: Path = _BASE
    # Cada placa de um pod com várias GPUs tem a própria fila (DUB_PROJECTS_DIR);
    # modelos, vozes e a pasta de dublados são compartilhados.
    PROJECTS_DIR: Path = Path(os.environ.get("DUB_PROJECTS_DIR", str(_BASE / "data" / "projects")))
    MODEL_CACHE_DIR: Path = _BASE / "data" / "models"

    # GPU
    DEVICE: str = "cuda"
    MAX_VRAM_MB: int = 90000
    # Drop models the current stage doesn't use from VRAM (Qwen stays warm).
    EVICT_IDLE_MODELS: bool = False
    # Kinds (model_cache key[0]) never evicted, even with EVICT_IDLE_MODELS.
    ALWAYS_WARM_MODELS: list = field(default_factory=lambda: ["qwen3-tts", "qwen3-accent"])

    # --- Velocidade ---
    # Carrega o Qwen em segundo plano enquanto Demucs/Whisper/tradução rodam,
    # em vez de esperar a etapa de voz começar (~60 s a menos no 1º vídeo).
    QWEN_PRELOAD: bool = True
    # Quantas falas o Qwen gera ao mesmo tempo (cada uma num modelo próprio na
    # VRAM). 1 = uma por vez. Só vale com o backend "faster".
    QWEN_PARALLEL: int = 1
    # Pula o Demucs quando o fundo é silêncio (aula só com narração): mede o
    # volume nas pausas da fala; abaixo deste nível (dBFS) não há música.
    AUTO_SKIP_SEPARATION: bool = True
    SEPARATION_SILENCE_DB: float = -45.0
    # Enquanto um vídeo gera a voz, o próximo da fila já faz extrair, separar,
    # transcrever e traduzir. Só em placas com VRAM sobrando.
    PIPELINE_OVERLAP: bool = False
    # Depois que o vídeo fica pronto, apaga os áudios intermediários (~200 MB
    # por vídeo; num curso de 30 h passaria de 90 GB).
    CLEAN_WORK_AFTER_DONE: bool = True

    # Demucs
    # htdemucs_ft (4-model fine-tuned ensemble) separates cleaner but is ~4x slower.
    # Defaulting back to the fast single-model htdemucs; switch to htdemucs_ft if
    # separation quality becomes the bottleneck instead of speed.
    DEMUCS_MODEL: str = "htdemucs"
    DEMUCS_TWO_STEM: str = "vocals"
    DEMUCS_SEGMENT: float = 40.0
    # shifts=N re-runs inference N times on shifted copies of the audio and averages
    # the result — a small quality bump for a roughly Nx runtime cost. 1 = no shifting.
    DEMUCS_SHIFTS: int = 1
    DEMUCS_OVERLAP: float = 0.25

    # Whisper
    # large-v3-turbo: ~4x faster than large-v3 with only a small accuracy tradeoff
    # (fewer decoder layers) — worth it since transcription doesn't affect voice quality.
    WHISPER_MODEL: str = "large-v3-turbo"
    WHISPER_COMPUTE_TYPE: str = "float16"
    WHISPER_DEVICE: str = "cuda"
    WHISPER_LANGUAGE: str = "en"
    WHISPER_VAD_FILTER: bool = True
    WHISPER_BEAM_SIZE: int = 5
    # >1 = modo em lote do faster-whisper (vários trechos ao mesmo tempo).
    # 1 = sequencial, igual sempre foi.
    WHISPER_BATCH_SIZE: int = 1
    WORDS_PER_CUE: int = 7
    MAX_WORDS_PER_CUE: int = 10
    MAX_CHARS_PER_CUE: int = 45
    MIN_CUE_DURATION: float = 1.0
    MIN_CUE_GAP: float = 0.08
    MAX_CUE_DURATION: float = 10.0

    # Translation
    TRANSLATION_ENGINE: str = "opus-mt"
    TRANSLATION_MODEL: str = "Helsinki-NLP/opus-mt-tc-big-en-pt"
    OPUS_TARGET_TOKEN: str = ">>pob<<"  # Brazilian Portuguese (">>por<<" = European)
    TRANSLATION_DEVICE: str = "cuda"
    OLLAMA_MODEL: str = "llama3.2"
    OLLAMA_URL: str = "http://localhost:11434"
    # Ask Ollama to drop its model from VRAM once translation finishes, so the
    # LLM isn't still sitting on the GPU while TTS needs it.
    OLLAMA_UNLOAD_AFTER: bool = False

    # TTS
    TTS_DEFAULT: str = "qwen"
    # Qwen3-TTS: natural voice cloning (Apache 2.0). Downloaded into data/models
    # by the setup step; falls back to the Hugging Face repo id if it isn't there.
    QWEN_TTS_MODEL: str = _QWEN_LOCAL if Path(_QWEN_LOCAL).exists() else "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    QWEN_LANGUAGE: str = "portuguese"
    # "faster" = faster-qwen3-tts (CUDA graphs, ~2x faster); "transformers" = plain qwen-tts.
    QWEN_BACKEND: str = "faster"
    # "1.7B" = voz mais natural (~4,5 GB na placa); "0.6B" = ~2,6 GB, cabe
    # em placas de 6-8 GB. Na 3060 o 0.6B é só ~8% mais rápido (medido).
    QWEN_MODEL_SIZE: str = "1.7B"
    # "auto"/"bf16" = bfloat16. "fp32" = mais memória, opção para placas
    # antigas (RTX 20/GTX 16) se o bfloat16 ficar lento nelas. float16 NÃO
    # serve: o Qwen3-TTS estoura em fp16 (testado: erro na placa).
    QWEN_DTYPE: str = "auto"
    QWEN_BATCH_SIZE: int = 8
    # Also cap total characters per batch (VRAM scales with output length).
    QWEN_BATCH_CHARS: int = 10000
    QWEN_MAX_RETRIES: int = 2
    # Sampling temperature. The checkpoint default (0.9) lets each cue wander in
    # timbre/delivery; lower keeps one consistent voice across the whole dub.
    QWEN_TEMPERATURE: float = 0.7
    # Takes of the pt-BR example said in the target voice; the closest one
    # becomes the ICL context for every cue (0 = use the stock example as-is).
    QWEN_ANCHOR_TRIES: int = 4
    # Short pt-BR clips used as the speaking-style example when cloning a voice
    # that was recorded in another language (e.g. the course's English
    # narrator): the timbre still comes from that voice, the accent from these.
    # Off: the dub uses only the video's own voice (speaker embedding from the
    # cleanest narrator clip). Measured on a real lesson this is the most
    # consistent and closest to the narrator. On: borrow pt-BR delivery from the
    # example clips below — better accent, but lines drift towards the
    # example speaker's timbre and the voice audibly changes between lines.
    QWEN_BR_ACCENT_EXAMPLE: bool = False
    QWEN_ACCENT_DIR: str = str(_BASE / "data" / "models" / "qwen3-tts" / "sotaque_br")
    EDGE_TTS_VOICE: str = "pt-BR-ThalitaMultilingualNeural"
    EDGE_TTS_RATE: str = "+0%"

    # Reference audio enhancement (denoise the cloning clip if it's noisy)
    ENHANCE_REFERENCE_AUDIO: bool = True

    # --- Vozes por pessoa (diarização) ---
    # Detecta quantas pessoas falam no vídeo e clona uma voz para cada uma.
    DIARIZE_SPEAKERS: bool = True
    SPEAKER_MODEL: str = "microsoft/wavlm-base-plus-sv"
    # Distância de cosseno entre duas vozes: abaixo disso é a mesma pessoa.
    SPEAKER_CLUSTER_THRESHOLD: float = 0.32
    # Silêncio que separa uma fala da outra ao juntar as palavras.
    SPEAKER_GAP: float = 0.5
    SPEAKER_MIN_SECONDS: float = 0.8
    SPEAKER_MAX: int = 4
    # Tamanho do clipe usado para clonar a voz de cada pessoa (bem curto ainda
    # vale: melhor a voz própria de 2 s do que cair na do narrador).
    SPEAKER_REF_MIN: float = 1.5
    SPEAKER_REF_MAX: float = 12.0

    # Time sync
    MAX_SPEED_RATIO: float = 1.5
    # Slowing speech much below this sounds drawn-out/"moaning"; short cues are
    # padded with silence instead.
    MIN_SPEED_RATIO: float = 0.90
    STRETCH_METHOD: str = "atempo"
    TOLERANCE_RATIO: float = 0.08
    # Cues are never cut. A cue that still doesn't fit at MAX_SPEED_RATIO runs
    # into the next one's slot and pushes it later; once the dub is more than
    # SYNC_CATCHUP_AFTER_SEC behind the original, cues may speed up to
    # SYNC_CATCHUP_SPEED to win that time back.
    SYNC_CATCHUP_SPEED: float = 1.75
    SYNC_CATCHUP_AFTER_SEC: float = 0.5
    SYNC_MIN_GAP_SEC: float = 0.05
    # Safety valve: a cue that would leave the dub more than this far behind
    # (only happens with broken/babbling TTS output) is trimmed so one bad cue
    # can't push the rest of the video out of sync.
    SYNC_MAX_DRIFT_SEC: float = 3.0

    # Audio assembly
    FADE_MS: float = 30.0
    CROSSFADE_MS: float = 50.0

    # Merge
    BACKGROUND_VOLUME: float = 0.7
    DUB_VOLUME: float = 1.0
    AUDIO_BITRATE: str = "192k"

    # Pipeline
    STAGE_ORDER: list = field(default_factory=lambda: [
        "extract", "separate", "transcribe", "translate",
        "synthesize", "sync", "merge"
    ])
    STAGE_WEIGHTS: dict = field(default_factory=lambda: {
        "extract": 0.02, "separate": 0.25, "transcribe": 0.15,
        "translate": 0.08, "synthesize": 0.30, "sync": 0.10, "merge": 0.10
    })
    STAGE_NAMES: dict = field(default_factory=lambda: {
        "extract": "Extract Audio",
        "separate": "Vocal Separation",
        "transcribe": "Transcribe (Whisper)",
        "translate": "Translate EN→PT",
        "synthesize": "Synthesize (TTS)",
        "sync": "Time Sync",
        "merge": "Merge Video"
    })

    enable_vocal_separation: bool = True
    tts_engine: str = "qwen"
    reference_audio_path: str = ""
    reference_text: str = ""
    reference_language: str = ""

    def __post_init__(self):
        # DUB_PROFILE vazio ou "auto" = detecta a placa sozinho. Um nome de
        # PROFILES (ex.: "rtx3060") força aquele perfil.
        profile = os.environ.get("DUB_PROFILE", "").strip().lower() or "auto"
        if profile == "auto":
            profile, vram_mb, gpu_name = detect_profile()
            if vram_mb:
                self.MAX_VRAM_MB = max(vram_mb - 512, 1024)
            _log_profile_once(profile, gpu_name, vram_mb, auto=True)
        elif profile not in PROFILES:
            raise ValueError(f"Unknown DUB_PROFILE '{profile}'. Options: auto, {', '.join(PROFILES)}")
        else:
            _log_profile_once(profile, None, None, auto=False)
        for key, val in PROFILES[profile].items():
            setattr(self, key, val)
        # Ajuste fino sem mexer no código (ex.: no start.bat):
        #   set "DUB_QWEN_PARALLEL=2"  -> 2 falas ao mesmo tempo
        par = os.environ.get("DUB_QWEN_PARALLEL", "").strip()
        if par.isdigit() and int(par) >= 1:
            self.QWEN_PARALLEL = int(par)
        #   set "DUB_QWEN_BACKEND=faster"  -> uma fala por vez com CUDA graphs
        #   set "DUB_QWEN_BATCH=24"        -> falas por lote (modo transformers)
        backend = os.environ.get("DUB_QWEN_BACKEND", "").strip().lower()
        if backend in ("faster", "transformers"):
            self.QWEN_BACKEND = backend
        batch = os.environ.get("DUB_QWEN_BATCH", "").strip()
        if batch.isdigit() and int(batch) >= 1:
            self.QWEN_BATCH_SIZE = int(batch)
        #   set "DUB_QWEN_MODEL=1.7B"  -> força o modelo de voz grande
        size = os.environ.get("DUB_QWEN_MODEL", "").strip().upper()
        if size in QWEN_SIZES:
            self.QWEN_MODEL_SIZE = size
        dtype = os.environ.get("DUB_QWEN_DTYPE", "").strip().lower()
        if dtype in ("auto", "bf16", "fp32"):
            self.QWEN_DTYPE = dtype
        if os.environ.get("DUB_QWEN_MODEL_PATH"):
            self.QWEN_TTS_MODEL = os.environ["DUB_QWEN_MODEL_PATH"]
        else:
            self.QWEN_TTS_MODEL = qwen_model_for(self.QWEN_MODEL_SIZE)

    def ensure_dirs(self):
        self.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        self.MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)


# Hardware profiles, picked with the DUB_PROFILE env var (start.bat sets it).
# Only keys the web UI doesn't send per job belong here — anything the UI sends
# (tts_engine, translation engine, cue sizes...) overrides the profile anyway.
PROFILES: dict[str, dict] = {
    # 6-10GB (RTX 2060/2060 Super/2070/2080, 3050, 3060 Ti/3070, 4060).
    # O Qwen 1.7B (~4,5 GB) não cabe junto do resto numa placa de 6 GB, então
    # usa o 0.6B (~2,6 GB), com a voz um pouco menos natural. Tudo que não
    # está em uso sai da placa.
    "gpu8": {
        "MAX_VRAM_MB": 7500,
        "QWEN_MODEL_SIZE": "0.6B",
        "EVICT_IDLE_MODELS": True,
        "QWEN_BATCH_CHARS": 240,
        "WHISPER_COMPUTE_TYPE": "int8_float16",
        "WHISPER_BEAM_SIZE": 1,
        "OLLAMA_UNLOAD_AFTER": True,
        "ALWAYS_WARM_MODELS": ["qwen3-tts", "qwen3-accent", "demucs", "translation"],
        "QWEN_PRELOAD": False,
        "QWEN_PARALLEL": 1,
        "PIPELINE_OVERLAP": False,
    },
    # RTX 3060 12GB, local. All models cached together plus Qwen generating 8
    # long cues at once went past 12GB and spilled into (slow) system RAM, so
    # idle models are freed per stage and Qwen batches are capped by text size.
    "rtx3060": {
        "MAX_VRAM_MB": 11500,
        "EVICT_IDLE_MODELS": True,
        "QWEN_BATCH_CHARS": 360,
        # int8 weights with fp16 compute: ~half the VRAM of float16 and faster
        # on Ampere, with no audible accuracy loss on clean course audio.
        "WHISPER_COMPUTE_TYPE": "int8_float16",
        # Greedy decoding: ~2x faster than beam 5; course narration is clean
        # studio speech, where beam search buys almost nothing.
        "WHISPER_BEAM_SIZE": 1,
        # A 7-8B Ollama model takes ~5GB — free it before TTS loads.
        "OLLAMA_UNLOAD_AFTER": True,
        # Demucs (~0.3GB), Opus-MT (~1GB) e Whisper int8 (~1,5GB) cabem junto do
        # Qwen: ficam carregados entre vídeos em vez de recarregar a cada um. Se
        # a placa reclamar de VRAM, o pipeline libera tudo e tenta de novo.
        "ALWAYS_WARM_MODELS": ["qwen3-tts", "qwen3-accent", "demucs", "translation", "whisper"],
        # Carregar o Qwen DURANTE o Demucs deixou os dois ~5x mais lentos aqui
        # (disco e VRAM disputados). Os modelos já carregam quando o servidor
        # liga (worker.warmup_models), então não precisa.
        "QWEN_PRELOAD": False,
        "QWEN_PARALLEL": 1,
        # Enquanto a voz do vídeo atual é gerada, o próximo já extrai, separa,
        # transcreve e traduz. O worker só começa se houver VRAM livre
        # suficiente (worker._start_prefetch), então numa 3060 é oportunista.
        "PIPELINE_OVERLAP": True,
    },
    # 16-24GB (RTX 4080/4090/3090, A5000, L4). Whisper + Demucs + Opus-MT +
    # Qwen cabem juntos, então nada é descarregado entre etapas (sem recarregar
    # modelo = mais rápido). Ollama ainda sai antes do TTS por segurança.
    "gpu24": {
        "EVICT_IDLE_MODELS": False,
        # Voz em lotes (transformers): numa placa grande, várias falas no mesmo
        # lote rendem bem mais que uma por vez com CUDA graphs. Numa 3060,
        # 24 falas por lote já saíram em 2,0s por fala contra 3,8s.
        "QWEN_BACKEND": "transformers",
        "QWEN_BATCH_SIZE": 16,
        "QWEN_BATCH_CHARS": 4000,
        "WHISPER_COMPUTE_TYPE": "float16",
        "WHISPER_BEAM_SIZE": 1,
        "OLLAMA_UNLOAD_AFTER": True,
        # Várias cópias do Qwen em paralelo travaram numa A40 (GPU em 100% sem
        # terminar nenhuma fala). Fica 1 até isso ser corrigido; quem quiser
        # testar usa DUB_QWEN_PARALLEL=2.
        "QWEN_PARALLEL": 1,
        "PIPELINE_OVERLAP": True,
        "WHISPER_BATCH_SIZE": 8,
    },
    # 32GB ou mais (RTX 5090, A6000, L40S, RTX 6000 Ada, A100, H100...).
    # Tudo fica carregado o tempo todo, inclusive o Ollama.
    "gpu48": {
        "EVICT_IDLE_MODELS": False,
        "QWEN_BACKEND": "transformers",  # veja gpu24
        "QWEN_BATCH_SIZE": 32,
        "QWEN_BATCH_CHARS": 10000,
        "WHISPER_COMPUTE_TYPE": "float16",
        "WHISPER_BEAM_SIZE": 1,
        "OLLAMA_UNLOAD_AFTER": False,
        "QWEN_PARALLEL": 1,  # veja gpu24
        "PIPELINE_OVERLAP": True,
        "WHISPER_BATCH_SIZE": 16,
    },
    # Sem GPU NVIDIA: roda na CPU (muito lento, só pra não quebrar).
    "cpu": {
        "DEVICE": "cpu",
        "WHISPER_DEVICE": "cpu",
        "WHISPER_COMPUTE_TYPE": "int8",
        "WHISPER_BEAM_SIZE": 1,
        "TRANSLATION_DEVICE": "cpu",
        "QWEN_BACKEND": "transformers",
        "QWEN_BATCH_CHARS": 360,
        "EVICT_IDLE_MODELS": True,
        "QWEN_PRELOAD": False,
        "QWEN_PARALLEL": 1,
    },
}


_detected: tuple | None = None
_logged = False


def _gpu_from_torch(torch) -> tuple[str, int] | None:
    if not torch.cuda.is_available():
        return None
    props = torch.cuda.get_device_properties(0)
    return props.name, props.total_memory // (1024 * 1024)


def _gpu_from_smi() -> tuple[str, int] | None:
    """Nome e VRAM pela nvidia-smi, SEM importar o PyTorch.

    Importar o torch custa caro (dezenas de segundos num HD), e o servidor da
    interface só precisa do perfil para ajustar as configurações: quem carrega
    os modelos é o processo worker, depois."""
    import subprocess
    cmd = ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
    # Pod com várias placas: a mesma que o CUDA do servidor enxerga.
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",")[0].strip()
    if visible.isdigit():
        cmd += ["-i", visible]
    result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=15)
    if result.returncode != 0:
        return None
    line = result.stdout.strip().splitlines()[0]
    name, memory = line.rsplit(",", 1)
    return name.strip(), int(memory)


def detect_profile() -> tuple[str, int, str]:
    """Olha a GPU 0 e escolhe o perfil pela VRAM. Retorna (perfil, vram_mb, nome).
    Resultado guardado: Config() é criado várias vezes por processo."""
    global _detected
    if _detected is not None:
        return _detected
    found = None
    torch = sys.modules.get("torch")
    if torch is not None:
        # Já carregado (worker, teste): é a visão exata que o processo tem.
        try:
            found = _gpu_from_torch(torch)
        except Exception:
            found = None
        if found is None:
            _detected = ("cpu", 0, "CPU")
            return _detected
    else:
        try:
            found = _gpu_from_smi()
        except Exception:
            found = None
        if found is None:
            try:
                import torch
                found = _gpu_from_torch(torch)
            except Exception:
                found = None
    if found is None:
        _detected = ("cpu", 0, "CPU")
        return _detected
    name, vram_mb = found
    # Margens: uma "12GB" reporta ~12288MB, uma "24GB" ~24564MB, etc.
    if vram_mb < 10500:
        profile = "gpu8"
    elif vram_mb < 14000:
        profile = "rtx3060"
    elif vram_mb < 30000:
        profile = "gpu24"
    else:
        profile = "gpu48"
    _detected = (profile, vram_mb, name)
    return _detected


def qwen_torch_dtype(config: "Config"):
    """dtype do Qwen: bfloat16, ou float32 se pedido (DUB_QWEN_DTYPE=fp32).
    float16 fica de fora de propósito: o modelo gera NaN e trava a placa."""
    import torch
    return torch.float32 if (config.QWEN_DTYPE or "").lower() == "fp32" else torch.bfloat16


def _log_profile_once(profile: str, gpu_name, vram_mb, auto: bool) -> None:
    global _logged
    if _logged:
        return
    _logged = True
    import logging
    log = logging.getLogger("dubbing")
    if auto:
        log.info(f"[GPU] {gpu_name} ({(vram_mb or 0) / 1024:.0f} GB) -> perfil automatico '{profile}'")
        if profile == "cpu":
            log.warning("[GPU] Nenhuma GPU NVIDIA encontrada: rodando na CPU (vai ser bem lento)")
    else:
        log.info(f"[GPU] Perfil forcado pelo DUB_PROFILE: '{profile}'")
