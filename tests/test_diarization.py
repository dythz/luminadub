"""Separação das falas por pessoa, sem carregar o modelo de voz."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
try:  # numpy/scipy não existem no CI leve, que só instala flask e psutil
    import numpy as np
    from models.diarization import (  # noqa: E402
        cluster_embeddings, cues_to_speakers, load_speaker_voices, speech_segments,
        split_cues_by_speaker, word_speakers,
    )
except ImportError as error:
    raise unittest.SkipTest(f"sem dependências de áudio: {error}")


def cue(index, start, end):
    return SimpleNamespace(index=index, start=start, end=end)


class SpeechSegments(unittest.TestCase):
    def test_merges_close_words_and_splits_on_silence(self):
        words = [
            {"start": 0.0, "end": 0.4}, {"start": 0.5, "end": 0.9},
            {"start": 3.0, "end": 3.4}, {"start": 3.5, "end": 4.2},
        ]
        segments = speech_segments(words, gap=0.5, min_sec=0.5)
        self.assertEqual(len(segments), 2)
        self.assertAlmostEqual(segments[0]["start"], 0.0)
        self.assertAlmostEqual(segments[0]["end"], 0.9)
        self.assertAlmostEqual(segments[1]["start"], 3.0)

    def test_drops_tiny_noise(self):
        self.assertEqual(speech_segments([{"start": 1.0, "end": 1.1}], min_sec=0.5), [])


class Clustering(unittest.TestCase):
    def test_separates_two_clear_voices(self):
        rng = np.random.default_rng(7)
        base_a = np.zeros(8); base_a[0] = 1
        base_b = np.zeros(8); base_b[1] = 1
        embeddings = np.vstack([
            base_a + rng.normal(0, 0.02, (4, 8)),
            base_b + rng.normal(0, 0.02, (4, 8)),
        ])
        embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True)
        labels = cluster_embeddings(embeddings, threshold=0.32, max_speakers=4)
        self.assertEqual(len(set(labels[:4])), 1)
        self.assertEqual(len(set(labels[4:])), 1)
        self.assertNotEqual(labels[0], labels[4])
        # Quem fala mais vira a pessoa 0 (o narrador).
        self.assertEqual(labels[0], 0)

    def test_one_voice_stays_one(self):
        rng = np.random.default_rng(3)
        embeddings = rng.normal(0, 0.01, (5, 8)) + np.array([1, 0, 0, 0, 0, 0, 0, 0])
        embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True)
        self.assertEqual(len(set(cluster_embeddings(embeddings, 0.32, 4))), 1)

    def test_respects_max_speakers(self):
        rng = np.random.default_rng(11)
        embeddings = []
        for i in range(6):
            base = np.zeros(8); base[i % 3] = 1
            embeddings.append(base + rng.normal(0, 0.01, 8))
        embeddings = np.array(embeddings)
        embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True)
        self.assertLessEqual(len(set(cluster_embeddings(embeddings, 0.1, 2))), 2)


class CueMapping(unittest.TestCase):
    def test_picks_the_speaker_with_most_overlap(self):
        segments = [{"start": 0.0, "end": 2.0}, {"start": 2.0, "end": 4.0}]
        cues = [cue(1, 0.2, 1.5), cue(2, 2.2, 3.8), cue(3, 1.5, 2.5)]
        by_cue = cues_to_speakers(cues, segments, [0, 1])
        self.assertEqual(by_cue, {1: 0, 2: 1, 3: 0})


class SplittingCues(unittest.TestCase):
    def test_splits_a_cue_when_the_speaker_changes(self):
        words = [
            {"word": "Hello", "start": 0.1, "end": 0.5},
            {"word": "there", "start": 0.6, "end": 1.0},
            {"word": "Hi", "start": 2.1, "end": 2.4},
            {"word": "friend", "start": 2.5, "end": 3.0},
        ]
        new_cues, by_cue = split_cues_by_speaker([cue(1, 0.0, 4.0)], words, [0, 0, 1, 1])
        self.assertEqual([c.text for c in new_cues], ["Hello there", "Hi friend"])
        self.assertEqual(by_cue, {1: 0, 2: 1})
        self.assertEqual(new_cues[0].start, 0.0)
        self.assertEqual(new_cues[-1].end, 4.0)

    def test_a_one_word_interjection_stays_with_the_neighbour(self):
        words = [
            {"word": "A", "start": 0.1, "end": 0.4}, {"word": "B", "start": 0.5, "end": 0.9},
            {"word": "ok", "start": 2.0, "end": 2.2},
            {"word": "C", "start": 3.0, "end": 3.4}, {"word": "D", "start": 3.5, "end": 3.9},
        ]
        new_cues, by_cue = split_cues_by_speaker([cue(1, 0.0, 4.0)], words, [0, 0, 1, 0, 0])
        self.assertEqual(len(new_cues), 1)
        self.assertEqual(by_cue, {1: 0})

    def test_word_gets_the_speaker_of_the_overlapping_segment(self):
        segments = [{"start": 0.0, "end": 2.0}, {"start": 2.0, "end": 4.0}]
        words = [{"start": 0.5, "end": 0.9}, {"start": 2.2, "end": 2.8}]
        self.assertEqual(word_speakers(words, segments, [0, 1]), [0, 1])


class SavedVoices(unittest.TestCase):
    def test_reads_voices_and_cue_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "speakers.json").write_text(json.dumps({
                "count": 2,
                "speakers": {"S0": {"reference": "a.wav"}, "S1": {"reference": "b.wav"}},
                "cues": {"1": "S0", "2": "S1"},
            }), encoding="utf-8")
            voices, speaker_of = load_speaker_voices(work)
            self.assertEqual(voices, {"S0": "a.wav", "S1": "b.wav"})
            self.assertEqual(speaker_of, {1: "S0", 2: "S1"})

    def test_one_voice_or_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self.assertEqual(load_speaker_voices(work), ({}, {}))
            (work / "speakers.json").write_text(json.dumps({
                "count": 1, "speakers": {"S0": {"reference": "a.wav"}}, "cues": {"1": "S0"},
            }), encoding="utf-8")
            self.assertEqual(load_speaker_voices(work), ({}, {}))


if __name__ == "__main__":
    unittest.main()
