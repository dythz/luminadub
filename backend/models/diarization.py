"""Quantas pessoas falam no vídeo e quem fala em cada trecho.

Usa um modelo WavLM treinado para reconhecer locutor: cada trecho de fala vira
um vetor (embedding), trechos parecidos são agrupados na mesma pessoa e o
número de pessoas sai sozinho do agrupamento. O resultado vai para
work/speakers.json: cada fala aponta para uma pessoa e cada pessoa tem um
clipe de referência para clonar a voz na dublagem.

Tudo é opcional: se algo falhar (modelo indisponível, áudio estranho), a
transcrição continua e a dublagem usa uma voz só, como antes.
"""
import json
import logging
import time
from pathlib import Path

import numpy as np

logger = logging.getLogger("dubbing")

SAMPLE_RATE = 16000


# ── Trechos de fala ──────────────────────────────────────────────────────────

def speech_segments(words: list[dict], gap: float = 0.5,
                    min_sec: float = 0.8, max_sec: float = 12.0) -> list[dict]:
    """Junta palavras seguidas em trechos (uma pessoa falando de cada vez).

    Separa num silêncio maior que `gap` ou quando o trecho fica longo demais.
    Trechos curtos demais (tosse, ruído) ficam de fora."""
    segments: list[dict] = []
    current = None
    for word in words:
        try:
            start, end = float(word.get("start", 0)), float(word.get("end", 0))
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        if current is None:
            current = {"start": start, "end": end, "words": [word]}
        elif start - current["end"] > gap or end - current["start"] > max_sec:
            segments.append(current)
            current = {"start": start, "end": end, "words": [word]}
        else:
            current["end"] = max(current["end"], end)
            current["words"].append(word)
    if current is not None:
        segments.append(current)
    return [s for s in segments if s["end"] - s["start"] >= min_sec]


# ── Embeddings de locutor ───────────────────────────────────────────────────

class SpeakerEmbedder:
    """WavLM de reconhecimento de locutor, carregado uma vez por processo."""

    def __init__(self, config):
        self.config = config
        self.model = None
        self.extractor = None

    def load(self) -> None:
        from models import model_cache
        key = ("speaker", self.config.SPEAKER_MODEL)
        cached = model_cache.get(key)
        if cached is not None:
            self.model, self.extractor = cached
            return
        import torch
        from transformers import AutoFeatureExtractor, WavLMForXVector
        t0 = time.time()
        logger.info(f"[SPEAKERS] Carregando {self.config.SPEAKER_MODEL}...")
        self.extractor = AutoFeatureExtractor.from_pretrained(self.config.SPEAKER_MODEL)
        self.model = WavLMForXVector.from_pretrained(self.config.SPEAKER_MODEL)
        self.model.eval()
        if self.config.DEVICE != "cpu" and torch.cuda.is_available():
            self.model = self.model.to(self.config.DEVICE)
        model_cache.put(key, (self.model, self.extractor))
        logger.info(f"[SPEAKERS] Modelo pronto em {time.time() - t0:.1f}s")

    def embed(self, wavs: list[np.ndarray], batch: int = 16) -> np.ndarray:
        """Um vetor normalizado por trecho; pedaços em lote para não encher a placa."""
        import torch
        device = next(self.model.parameters()).device
        vectors = []
        with torch.inference_mode():
            for i in range(0, len(wavs), batch):
                chunk = [np.asarray(w, dtype=np.float32) for w in wavs[i:i + batch]]
                inputs = self.extractor(chunk, sampling_rate=SAMPLE_RATE, return_tensors="pt", padding=True)
                inputs = {k: v.to(device) for k, v in inputs.items()}
                out = self.model(**inputs).embeddings
                vectors.append(torch.nn.functional.normalize(out, dim=-1).cpu().numpy())
        return np.concatenate(vectors, axis=0) if vectors else np.zeros((0, 512), dtype=np.float32)

    def unload(self) -> None:
        # O modelo fica no cache do processo para o próximo vídeo.
        self.model = None
        self.extractor = None


# ── Agrupamento em pessoas ──────────────────────────────────────────────────

def _centroids(embeddings: np.ndarray, labels: np.ndarray) -> dict:
    out = {}
    for label in np.unique(labels):
        group = embeddings[labels == label]
        if len(group):
            center = group.mean(axis=0)
            norm = np.linalg.norm(center)
            out[int(label)] = center / norm if norm else center
    return out


def _merge_small(embeddings, labels, min_items: int) -> np.ndarray:
    """Grupo com fala demais curta (ou um trecho só) vira parte do mais parecido:
    uma pessoa de verdade fala várias vezes, ruído não."""
    labels = labels.copy()
    while True:
        unique, counts = np.unique(labels, return_counts=True)
        if len(unique) <= 1:
            return labels
        small = [int(u) for u, c in zip(unique, counts) if c < min_items]
        if not small:
            return labels
        centers = _centroids(embeddings, labels)
        for label in small:
            others = [k for k in centers if k != label]
            if not others:
                continue
            closest = max(others, key=lambda k: float(centers[k] @ centers[label]))
            labels[labels == label] = closest


def _limit(embeddings, labels, max_speakers: int) -> np.ndarray:
    """Junta os grupos mais parecidos até caber em `max_speakers`."""
    labels = labels.copy()
    while len(np.unique(labels)) > max(1, int(max_speakers)):
        centers = _centroids(embeddings, labels)
        keys = list(centers)
        best = max(((a, b) for i, a in enumerate(keys) for b in keys[i + 1:]),
                   key=lambda pair: float(centers[pair[0]] @ centers[pair[1]]))
        labels[labels == best[1]] = best[0]
    return labels


def cluster_embeddings(embeddings: np.ndarray, threshold: float,
                       max_speakers: int, min_items: int = 2) -> np.ndarray:
    """Rótulo de pessoa para cada trecho, do mais falante (0) ao menos."""
    n = len(embeddings)
    if n <= 1:
        return np.zeros(n, dtype=int)
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import pdist
    distances = np.nan_to_num(pdist(embeddings, metric="cosine"), nan=0.0, posinf=1.0)
    if len(distances) == 0 or distances.max() <= threshold:
        labels = np.zeros(n, dtype=int)
    else:
        tree = linkage(distances, method="average")
        labels = fcluster(tree, t=threshold, criterion="distance").astype(int) - 1
    labels = _limit(embeddings, _merge_small(embeddings, labels, min_items), max_speakers)
    # Renumera por quantidade de falas: 0 = quem mais fala (o narrador).
    order = sorted(np.unique(labels), key=lambda k: -int((labels == k).sum()))
    remap = {old: new for new, old in enumerate(order)}
    return np.array([remap[int(label)] for label in labels], dtype=int)


# ── Fala → pessoa ───────────────────────────────────────────────────────────

def word_speakers(words, segments, labels) -> list[int]:
    """Pessoa de cada palavra pela maior sobreposição com os trechos de fala."""
    out = []
    last = 0
    for word in words:
        try:
            start, end = float(word.get("start", 0)), float(word.get("end", 0))
        except (TypeError, ValueError):
            out.append(last)
            continue
        best, best_overlap = None, 0.0
        for seg, label in zip(segments, labels):
            overlap = min(end, seg["end"]) - max(start, seg["start"])
            if overlap > best_overlap:
                best, best_overlap = int(label), overlap
        if best is not None:
            last = best
        out.append(last)
    return out


def _merge_tiny_runs(runs, min_words: int, min_seconds: float):
    """Um "ok" de outra pessoa no meio da fala não vira uma fala sozinho:
    junta no vizinho com mais palavras."""
    while len(runs) > 1:
        small = None
        for i, (_, words) in enumerate(runs):
            if len(words) < min_words and words and words[-1]["end"] - words[0]["start"] < min_seconds:
                small = i
                break
        if small is None:
            break
        left = runs[small - 1] if small > 0 else None
        right = runs[small + 1] if small + 1 < len(runs) else None
        target = left if (left is not None and (right is None or len(left[1]) >= len(right[1]))) else right
        target[1].extend(runs[small][1])
        target[1].sort(key=lambda w: float(w.get("start", 0)))
        runs.pop(small)
    # Depois de juntar, dois vizinhos podem ter ficado com a mesma pessoa.
    merged = []
    for speaker, words in runs:
        if merged and merged[-1][0] == speaker:
            merged[-1][1].extend(words)
            merged[-1][1].sort(key=lambda w: float(w.get("start", 0)))
        else:
            merged.append([speaker, words])
    return merged


def split_cues_by_speaker(cues, words, speakers, min_words: int = 2, min_seconds: float = 0.8):
    """Divide uma fala quando a pessoa muda no meio. Devolve (falas, fala -> pessoa)."""
    from utils import SRTCue
    new_cues, cue_speaker = [], {}
    index = 0
    for cue in cues:
        inside = [(w, s) for w, s in zip(words, speakers)
                  if cue.start <= (float(w.get("start", 0)) + float(w.get("end", 0))) / 2 < cue.end]
        runs = []
        for word, speaker in inside:
            if runs and runs[-1][0] == speaker:
                runs[-1][1].append(word)
            else:
                runs.append([speaker, [word]])
        runs = _merge_tiny_runs(runs, min_words, min_seconds)
        if not runs:
            index += 1
            new_cues.append(SRTCue(index=index, start=cue.start, end=cue.end, text=cue.text))
            cue_speaker[index] = 0
            continue
        for i, (speaker, run_words) in enumerate(runs):
            index += 1
            start = cue.start if i == 0 else float(run_words[0].get("start", cue.start))
            end = cue.end if i == len(runs) - 1 else float(run_words[-1].get("end", cue.end))
            text = " ".join(str(w.get("word", "")).strip() for w in run_words).strip() or cue.text
            new_cues.append(SRTCue(index=index, start=max(start, cue.start), end=min(max(end, start + 0.2), cue.end), text=text))
            cue_speaker[index] = speaker
    return new_cues, cue_speaker


def cues_to_speakers(cues, segments, labels) -> dict:
    """Para cada fala, a pessoa que mais ocupa o tempo dela (ou a mais próxima)."""
    by_cue = {}
    for cue in cues:
        best, best_overlap = None, 0.0
        for seg, label in zip(segments, labels):
            overlap = min(cue.end, seg["end"]) - max(cue.start, seg["start"])
            if overlap > best_overlap:
                best, best_overlap = int(label), overlap
        if best is None:
            # Sem sobreposição (fala deslocada): pessoa do trecho mais perto.
            distances = [min(abs(cue.start - s["end"]), abs(s["start"] - cue.end)) for s in segments]
            if distances:
                best = int(labels[int(np.argmin(distances))])
        if best is not None:
            by_cue[cue.index] = best
    return by_cue


# ── Áudio ───────────────────────────────────────────────────────────────────

def _read_segment(path: Path, start: float, end: float) -> tuple[np.ndarray, int]:
    import soundfile as sf
    info = sf.info(str(path))
    a = max(int(start * info.samplerate), 0)
    b = min(int(end * info.samplerate), info.frames)
    data, sr = sf.read(str(path), start=a, stop=b, dtype="float32", always_2d=False)
    if getattr(data, "ndim", 1) > 1:
        data = data.mean(axis=1)
    return np.asarray(data, dtype=np.float32), sr


def _to_16k(wav: np.ndarray, sr: int) -> np.ndarray:
    if sr == SAMPLE_RATE:
        return wav
    import librosa
    return librosa.resample(wav, orig_sr=sr, target_sr=SAMPLE_RATE)


def _cut_reference(path: Path, start: float, end: float, out_path: Path) -> bool:
    wav, sr = _read_segment(path, start, end)
    if len(wav) < sr * 1.0:
        return False
    import soundfile as sf
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), wav, sr)
    return True


def load_speaker_voices(work_dir: Path) -> tuple[dict, dict]:
    """Lê work/speakers.json: ({pessoa: clipe de referência}, fala -> pessoa).

    Sem arquivo (ou com uma pessoa só) devolve vazio: a dublagem usa a voz do
    narrador, como sempre."""
    try:
        data = json.loads((work_dir / "speakers.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    if int(data.get("count") or 0) < 2:
        return {}, {}
    voices = {sid: info.get("reference")
              for sid, info in (data.get("speakers") or {}).items() if info.get("reference")}
    try:
        speaker_of = {int(index): sid for index, sid in (data.get("cues") or {}).items()}
    except (TypeError, ValueError):
        return {}, {}
    if len(voices) < 2:
        return {}, {}
    return voices, speaker_of


# ── Etapa completa ─────────────────────────────────────────────────────────

def detect_speakers(audio_path: Path, words: list[dict], cues, config,
                    work_dir: Path, progress=None) -> tuple[dict, list]:
    """Detecta as pessoas, divide a fala quando a pessoa muda e grava
    work/speakers.json. Devolve (dados, falas). Nunca levanta exceção: um
    problema aqui só significa dublar com uma voz só, como antes."""
    empty = {"count": 0, "speakers": {}, "cues": {}}
    path = work_dir / "speakers.json"
    try:
        if not config.DIARIZE_SPEAKERS or not audio_path.exists():
            return empty, cues
        segments = speech_segments(words, gap=config.SPEAKER_GAP,
                                   min_sec=config.SPEAKER_MIN_SECONDS)
        if len(segments) < 2:
            path.unlink(missing_ok=True)
            return empty, cues
        if progress:
            progress(0.05, desc=f"Ouvindo as vozes ({len(segments)} trechos)...")

        embedder = SpeakerEmbedder(config)
        embedder.load()
        wavs = []
        kept = []
        for seg in segments:
            wav, sr = _read_segment(audio_path, seg["start"], seg["end"])
            if len(wav) < sr * 0.4:
                continue
            wavs.append(_to_16k(wav, sr))
            kept.append(seg)
        if len(wavs) < 2:
            path.unlink(missing_ok=True)
            return empty, cues
        if progress:
            progress(0.35, desc=f"Comparando {len(wavs)} trechos de fala...")
        embeddings = embedder.embed(wavs)
        embedder.unload()

        if progress:
            progress(0.65, desc="Agrupando as pessoas...")
        labels = cluster_embeddings(
            embeddings, threshold=config.SPEAKER_CLUSTER_THRESHOLD,
            max_speakers=config.SPEAKER_MAX, min_items=2,
        )
        count = len(np.unique(labels))
        by_cue = cues_to_speakers(cues, kept, labels)
        if count > 1:
            # Uma legenda que mistura duas pessoas vira duas falas, cada uma com
            # a voz de quem está falando.
            cues, by_cue = split_cues_by_speaker(cues, words, word_speakers(words, kept, labels))

        speakers = {}
        ref_dir = work_dir / "speaker_refs"
        for label in range(count):
            members = [seg for seg, lab in zip(kept, labels) if int(lab) == label]
            cue_count = sum(1 for cue_label in by_cue.values() if cue_label == label)
            seconds = sum(s["end"] - s["start"] for s in members)
            # Clipe de referência: longo, mas com palavras de confiança alta.
            def _score(seg):
                probs = [w.get("probability", 0.5) for w in seg.get("words", [])]
                confidence = sum(probs) / len(probs) if probs else 0.5
                length = min(seg["end"] - seg["start"], config.SPEAKER_REF_MAX)
                return length * (0.5 + 0.5 * confidence)

            candidates = sorted(members, key=_score, reverse=True)
            reference = ""
            if candidates:
                seg = candidates[0]
                length = min(seg["end"] - seg["start"], config.SPEAKER_REF_MAX)
                ref_path = ref_dir / f"S{label}.wav"
                if length >= config.SPEAKER_REF_MIN and _cut_reference(audio_path, seg["start"], seg["start"] + length, ref_path):
                    reference = str(ref_path)
            speakers[f"S{label}"] = {
                "cues": cue_count, "seconds": round(seconds, 1), "reference": reference,
            }

        data = {
            "count": count if count > 1 else 1,
            "speakers": speakers if count > 1 else {},
            "cues": {str(index): f"S{label}" for index, label in by_cue.items()} if count > 1 else {},
        }
        if data["count"] > 1:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info("[SPEAKERS] " + ", ".join(f"S{i}: {s['cues']} falas" for i, s in speakers.items()))
        else:
            path.unlink(missing_ok=True)
            logger.info("[SPEAKERS] Uma pessoa só: dublagem com a voz do narrador")
        if progress:
            progress(1.0, desc=f"{data['count']} voz(es) detectada(s)")
        return data, cues
    except Exception as error:
        logger.warning(f"[SPEAKERS] Detecção de vozes falhou ({error}); usando uma voz só")
        return empty, cues
