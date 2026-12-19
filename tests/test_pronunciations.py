"""Dicionário de pronúncia: o que a IA fala sem mudar a legenda."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from pronunciations import PronunciationStore, apply  # noqa: E402


class PronunciationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "data" / "pronunciations.json"
        self.store = PronunciationStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_update_remove_and_reload(self):
        self.store.add("ComfyUI", "cômfi you ai")
        self.store.add("Nuke", "nuke")
        self.assertEqual(self.store.add("comfyui", "cômfi u i")["to"], "cômfi u i")  # mesma chave
        self.assertEqual(len(self.store.entries()), 2)
        self.assertEqual(PronunciationStore(self.path).mapping(),
                         {"comfyui": "cômfi u i", "Nuke": "nuke"})
        self.assertTrue(self.store.remove("Nuke"))
        self.assertFalse(self.store.remove("Nuke"))

    def test_rejects_empty(self):
        for source, spoken in [("", "x"), ("x", ""), (None, "x"), ("x", 3)]:
            with self.assertRaises(ValueError):
                self.store.add(source, spoken)

    def test_apply_only_whole_words(self):
        mapping = {"Nuke": "nuke", "ComfyUI": "cômfi you ai"}
        self.assertEqual(apply("Abra o ComfyUI e o Nuke", mapping), "Abra o cômfi you ai e o nuke")
        self.assertEqual(apply("Nukebot não muda", mapping), "Nukebot não muda")
        self.assertEqual(apply("NUKE em maiúsculas", mapping), "nuke em maiúsculas")

    def test_broken_file_starts_empty(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("não é json", encoding="utf-8")
        self.assertEqual(PronunciationStore(self.path).entries(), [])


if __name__ == "__main__":
    unittest.main()
