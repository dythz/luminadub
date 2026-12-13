import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import watch_library as wl  # noqa: E402


def safe(raw):
    return (raw or "").replace("\\", "/").strip("/")


class WatchLibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.projects = root / "projects"
        self.course = root / "NK606" / "1. Intro"
        self.course.mkdir(parents=True)
        self.video = self.course / "1. Hello.mp4"
        self.video.write_bytes(b"video")
        (self.course / "1. Hello.srt").write_text("1\n00:00:01,000 --> 00:00:02,500\nHi\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self):
        return wl.add_local(self.projects, [{"path": str(self.video), "rel_path": "NK606/1. Intro/1. Hello.mp4"}], safe)

    def test_adds_by_path_without_copying_and_reuses_project(self):
        added, errors = self.add()
        self.assertEqual(errors, [])
        pid = added[0]["project_id"]
        self.assertFalse((self.projects / pid / "input").exists())
        self.assertEqual(wl.source_video(self.projects, pid), self.video)
        again, _ = self.add()
        self.assertEqual(again[0]["project_id"], pid)

    def test_rejects_missing_and_non_video_files(self):
        text = self.course / "notes.txt"
        text.write_text("x")
        added, errors = wl.add_local(self.projects, [{"path": str(text)}, {"path": "relative.mp4"}, {"path": 3}], safe)
        self.assertEqual(added, [])
        self.assertEqual(len(errors), 3)

    def test_originals_listed_until_dubbed_or_removed(self):
        pid = self.add()[0][0]["project_id"]
        dubbed = set()
        listed = wl.originals(self.projects, has_dub=lambda p: p in dubbed)
        self.assertEqual([v["project_id"] for v in listed], [pid])
        self.assertTrue(listed[0]["original"])
        dubbed.add(pid)
        self.assertEqual(wl.originals(self.projects, has_dub=lambda p: p in dubbed), [])
        dubbed.clear()
        wl.update_meta(self.projects, pid, library=False)
        self.assertEqual(wl.originals(self.projects, has_dub=lambda p: False), [])
        self.assertTrue(self.video.exists())

    def test_dubbing_later_puts_the_video_in_input(self):
        pid = self.add()[0][0]["project_id"]
        copies = []

        def link(src, dst):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
            copies.append(dst)

        self.assertTrue(wl.copy_source_to_input(self.projects, pid, link))
        self.assertEqual(copies[0].name, self.video.name)
        self.assertTrue(wl.copy_source_to_input(self.projects, pid, link))
        self.assertEqual(len(copies), 1)

    def test_course_subtitles_become_webvtt(self):
        srt = wl.source_subtitles(self.video)
        vtt = wl.srt_to_vtt(srt.read_text(encoding="utf-8"))
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertIn("00:00:01.000 --> 00:00:02.500", vtt)


if __name__ == "__main__":
    unittest.main()
