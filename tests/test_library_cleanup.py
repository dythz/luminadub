import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from library_cleanup import matches_folder, remove_outputs


class CleanupTests(unittest.TestCase):
    def test_removes_output_links_subtitles_and_empty_module_but_keeps_source_and_other_courses(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            projects, library, thumbs = root / "projects", root / "library", root / "thumbs"
            output = projects / "abc/output"
            output.mkdir(parents=True)
            (output / "lesson_dublado_pt.mp4").write_bytes(b"dub")
            source = projects / "abc/input/original.mp4"
            source.parent.mkdir()
            source.write_bytes(b"source")
            relative = "Course/Module/Submodule/Lesson.mp4"
            target = library / relative
            target.parent.mkdir(parents=True)
            target.hardlink_to(output / "lesson_dublado_pt.mp4")
            target.with_suffix(".pt.srt").write_text("subtitle")
            other = library / "Other/video.mp4"
            other.parent.mkdir()
            other.write_bytes(b"keep")
            remove_outputs(projects, library, thumbs, "abc", relative)
            self.assertFalse(output.exists())
            self.assertFalse((library / "Course").exists())
            self.assertEqual(source.read_bytes(), b"source")
            self.assertTrue(other.exists())

    def test_folder_boundary_and_traversal_are_checked_before_deletion(self):
        self.assertTrue(matches_folder("Course/Module/lesson.mp4", "Course/Module"))
        self.assertFalse(matches_folder("CourseTwo/lesson.mp4", "Course"))
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                remove_outputs(Path(root)/"p", Path(root)/"l", Path(root)/"t", "../bad", "Course/lesson.mp4")
            with self.assertRaises(ValueError):
                matches_folder("Course/lesson.mp4", "../Course")
