"""Pastas que agrupam cursos na Biblioteca (sem tocar nos vídeos)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import library_folders  # noqa: E402
from library_folders import FolderStore  # noqa: E402


class FolderStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "data" / "library_folders.json"
        self.store = FolderStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_assign_and_reload(self):
        folder = self.store.create("NK")
        self.store.assign("NK101", folder["id"])
        self.store.assign("NK202", folder["id"])
        self.assertEqual(self.store.assign("NK303", None), {"course": "NK303", "folder": None})
        state = FolderStore(self.path).state()
        self.assertEqual(state["folders"][0]["name"], "NK")
        self.assertEqual(state["courses"], {"NK101": folder["id"], "NK202": folder["id"]})

    def test_delete_folder_keeps_the_courses(self):
        folder = self.store.create("Módulos")
        self.store.assign("Curso A", folder["id"])
        self.assertEqual(self.store.delete(folder["id"]), 1)
        state = self.store.state()
        self.assertEqual(state["folders"], [])
        self.assertEqual(state["courses"], {})

    def test_assign_requires_an_existing_folder(self):
        with self.assertRaises(KeyError):
            self.store.assign("Curso A", "deadbeef")

    def test_names_are_validated(self):
        with self.assertRaises(ValueError):
            self.store.create("   ")
        with self.assertRaises(ValueError):
            self.store.create(None)
        long_name = self.store.create("x" * 200)["name"]
        self.assertEqual(len(long_name), 60)

    def test_color_is_validated_and_saved(self):
        folder = self.store.create("NK", "#7FB6FF")
        self.assertEqual(folder["color"], "#7fb6ff")
        self.assertEqual(self.store.update(folder["id"], color="#FFCF6B")["color"], "#ffcf6b")
        self.assertEqual(FolderStore(self.path).state()["folders"][0]["color"], "#ffcf6b")
        with self.assertRaises(ValueError):
            self.store.create("X", "azul")
        with self.assertRaises(ValueError):
            self.store.update(folder["id"], color="red")

    def test_rename(self):
        folder = self.store.create("Novo")
        renamed = self.store.rename(folder["id"], "NK")
        self.assertEqual(renamed["name"], "NK")
        with self.assertRaises(KeyError):
            self.store.rename("deadbeef", "Outro")

    def test_folder_limit(self):
        with mock.patch.object(library_folders, "MAX_FOLDERS", 2):
            self.store.create("A")
            self.store.create("B")
            with self.assertRaises(ValueError):
                self.store.create("C")

    def test_broken_file_starts_empty(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(FolderStore(self.path).state(), {"folders": [], "courses": {}})


if __name__ == "__main__":
    unittest.main()
