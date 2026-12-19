"""Limpeza de temporários e das cópias de entrada (só quando o original existe)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import storage_tools  # noqa: E402


def make_project(root, name, completed=True, source=None, input_bytes=100, work=(), library=False):
    project = root / name
    (project / "input").mkdir(parents=True)
    (project / "input" / "aula.mp4").write_bytes(b"v" * input_bytes)
    (project / "state.json").write_text(json.dumps({
        "completed_stages": ["extract", "merge"] if completed else ["extract"],
    }), encoding="utf-8")
    meta = {}
    if source:
        meta["source"] = source
    if library:
        meta["library"] = True
    (project / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    for rel, size in work:
        path = project / "work" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"w" * size)
    return project


class StorageTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.original = self.root / "curso" / "aula.mp4"
        self.original.parent.mkdir()
        self.original.write_bytes(b"o" * 100)
        make_project(self.root, "pode", source=str(self.original),
                     work=[("dubbed_vocals.wav", 50), ("pt_synced/1.wav", 30)])
        make_project(self.root, "semOriginal", source=str(self.root / "sumiu.mp4"),
                     work=[("final_audio.wav", 20)])
        make_project(self.root, "incompleta", completed=False, source=str(self.original))
        make_project(self.root, "ocupada", source=str(self.original),
                     work=[("dubbed_vocals.wav", 10)])

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_removes_only_regenerable_files_of_idle_completed(self):
        busy = {"ocupada"}
        items = storage_tools.candidates(self.root, busy)
        self.assertEqual({i["project"] for i in items}, {"pode", "semOriginal"})
        result = storage_tools.clean(self.root, busy)
        self.assertEqual(result["removed_bytes"], 50 + 30 + 20)
        self.assertFalse((self.root / "pode" / "work" / "dubbed_vocals.wav").exists())
        self.assertTrue((self.root / "ocupada" / "work" / "dubbed_vocals.wav").exists())
        self.assertTrue((self.root / "incompleta" / "input" / "aula.mp4").exists())

    def test_inputs_are_released_only_when_the_original_still_exists(self):
        busy = {"ocupada"}
        items = storage_tools.input_candidates(self.root, busy)
        self.assertEqual([i["project"] for i in items], ["pode"])
        result = storage_tools.clean_inputs(self.root, busy)
        self.assertEqual(result["removed_bytes"], 100)
        self.assertFalse((self.root / "pode" / "input").exists())
        self.assertTrue((self.root / "semOriginal" / "input" / "aula.mp4").exists())
        self.assertTrue((self.root / "incompleta" / "input" / "aula.mp4").exists())
        self.assertTrue((self.root / "ocupada" / "input" / "aula.mp4").exists())

    def test_summary_counts_both(self):
        data = storage_tools.summary(self.root, set())
        self.assertEqual(data["reclaimable_bytes"], 50 + 30 + 20 + 10)
        self.assertEqual(data["input_reclaimable_bytes"], 100 + 100)  # pode e ocupada
        self.assertEqual(data["input_projects"], 2)

    def test_archive_only_old_abandoned_projects_without_the_only_copy(self):
        cancelled = make_project(self.root, "antigo", completed=False, source=str(self.original))
        (cancelled / "cancelled.json").write_text("{}", encoding="utf-8")
        unique = make_project(self.root, "unico", completed=False, source=None)
        (unique / "state.json").write_text(json.dumps({"error": "falhou"}), encoding="utf-8")
        errored = make_project(self.root, "erro", completed=False, source=str(self.original))
        (errored / "state.json").write_text(json.dumps({"error": "falhou"}), encoding="utf-8")
        recent = make_project(self.root, "recente", completed=False, source=str(self.original))
        (recent / "cancelled.json").write_text("{}", encoding="utf-8")
        library = make_project(self.root, "naBiblioteca", completed=False, source=str(self.original), library=True)
        (library / "cancelled.json").write_text("{}", encoding="utf-8")
        past = time.time() - 30 * 86400
        for name in ("antigo", "unico", "erro", "naBiblioteca"):
            os.utime(self.root / name, (past, past))

        names = {i["project"] for i in storage_tools.archive_candidates(self.root, set())}
        self.assertEqual(names, {"antigo", "erro"})
        result = storage_tools.archive(self.root, set())
        self.assertEqual(result["projects"], 2)
        self.assertFalse((self.root / "antigo").exists())
        self.assertTrue((self.root / "unico" / "input" / "aula.mp4").exists())
        self.assertTrue((self.root / "recente").exists())
        self.assertTrue((self.root / "naBiblioteca").exists())  # está na Biblioteca

    def test_auto_clean_only_when_the_disk_is_low(self):
        self.assertIsNone(storage_tools.auto_clean(self.root, set(), min_free_gb=0))
        result = storage_tools.auto_clean(self.root, set(), min_free_gb=10 ** 9)
        self.assertIsNotNone(result)
        self.assertGreater(result["removed_bytes"], 0)
        # A limpeza automática nunca apaga cópias de entrada.
        self.assertTrue((self.root / "pode" / "input" / "aula.mp4").exists())


if __name__ == "__main__":
    unittest.main()
