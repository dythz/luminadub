import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from studio import render_task, commit_replacement, recover_commits, validate_task, project_path
from storage_tools import candidates, clean
from queue_store import QueueStore


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "lesson"
        for folder in ["input", "work/pt_segments", "output"]:
            (self.project / folder).mkdir(parents=True)
        (self.project / "input/a.mp4").write_bytes(b"original")
        (self.project / "output/a_dublado_pt.mp4").write_bytes(b"old video")
        (self.project / "work/pt.srt").write_text(json.dumps([{"index": 1, "start": 0, "end": 2, "text": "one"}, {"index": 2, "start": 2, "end": 4, "text": "two"}]))
        for index in [1, 2]:
            (self.project / "work/pt_segments" / f"{index:03d}.wav").write_bytes(str(index).encode())
        self.task = {"id": "a" * 32, "kind": "replace", "cue": 2, "text": "corrected"}
        utils = ModuleType("utils")
        utils.read_srt = lambda path: [SimpleNamespace(**item) for item in json.loads(path.read_text())]
        utils.write_srt = lambda cues, path: path.write_text(json.dumps([vars(cue) for cue in cues]))
        utils.get_audio_duration = lambda path: 1 if path.exists() else 0
        synth = ModuleType("stages.synthesize")
        def generate(config, cues, segments, progress):
            self.assertEqual([c.index for c in cues], [2])
            (segments / "002.wav").write_bytes(cues[0].text.encode())
            return SimpleNamespace(success=True, error=None)
        synth._synthesize_edge = generate
        synth._synthesize_qwen = lambda *args: self.fail("Unexpected Qwen invocation")
        sync = ModuleType("stages.time_sync")
        def synchronize(stage, config, progress):
            self.assertEqual((stage / "work/pt_segments/001.wav").read_bytes(), b"1")
            return SimpleNamespace(success=True)
        sync.time_sync = synchronize
        merge = ModuleType("stages.merge")
        def assemble(stage, config, progress):
            (stage / "output").mkdir()
            (stage / "output/a_dublado_pt.mp4").write_bytes(b"new video")
            return SimpleNamespace(success=True)
        merge.merge = assemble
        self.modules = {"utils": utils, "stages.synthesize": synth, "stages.time_sync": sync, "stages.merge": merge}

    def tearDown(self):
        self.temp.cleanup()

    def test_only_selected_voice_is_generated_and_video_is_committed_after_render(self):
        with patch.dict(sys.modules, self.modules):
            data = render_task(self.project, SimpleNamespace(tts_engine="edge"), self.task, lambda *args: None)
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"old video")
        self.assertEqual((self.project / "work/pt_segments/002.wav").read_bytes(), b"2")
        commit_replacement(self.project, self.task, data)
        self.assertEqual((self.project / "work/pt_segments/002.wav").read_bytes(), b"corrected")
        self.assertEqual((self.project / "work/pt_segments/001.wav").read_bytes(), b"1")
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"new video")
        self.assertEqual((self.project / "input/a.mp4").read_bytes(), b"original")

    def test_preview_never_replaces_existing_lesson(self):
        self.task["kind"] = "preview"
        with patch.dict(sys.modules, self.modules):
            data = render_task(self.project, SimpleNamespace(tts_engine="edge"), self.task, lambda *args: None)
        self.assertEqual(data["studio_task"], "preview")
        self.assertEqual((self.project / "work/pt_segments/002.wav").read_bytes(), b"2")
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"old video")

    def test_failed_render_keeps_old_audio_and_video(self):
        self.modules["stages.synthesize"]._synthesize_edge = lambda *args: SimpleNamespace(success=False, error="failure")
        with patch.dict(sys.modules, self.modules), self.assertRaises(RuntimeError):
            render_task(self.project, SimpleNamespace(tts_engine="edge"), self.task, lambda *args: None)
        self.assertEqual((self.project / "work/pt_segments/002.wav").read_bytes(), b"2")

    def test_interrupted_commit_rolls_back_before_queue_recovery(self):
        stage = self.project / "work/studio" / self.task["id"]
        (stage / "backup").mkdir(parents=True)
        (stage / "backup/0").write_bytes(b"old video")
        (self.project / "output/a_dublado_pt.mp4").write_bytes(b"partial replacement")
        (stage / "commit.json").write_text(json.dumps({"state": "applying", "files": [{"dst": "output/a_dublado_pt.mp4", "backup": "backup/0", "existed": True}]}))
        recover_commits(self.root)
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"old video")
        recover_commits(self.root)

    def test_input_validation_rejects_paths_and_multiline_subtitle_injection(self):
        with self.assertRaises(ValueError):
            project_path(self.root, "../lesson")
        for text in [None, "", "one\n2\n00:00:00,000 --> 00:00:02,000", "x" * 601]:
            with self.assertRaises(ValueError):
                validate_task({**self.task, "text": text})

    def test_cleaning_keeps_models_inputs_final_video_and_editable_segments(self):
        (self.project / "state.json").write_text(json.dumps({"completed_stages": ["merge"]}))
        (self.project / "work/dubbed_vocals.wav").write_bytes(b"temporary")
        (self.project / "work/vocals.wav").write_bytes(b"reference")
        self.assertEqual(candidates(self.root, {"lesson"}), [])
        self.assertEqual(clean(self.root, set())["removed_bytes"], 9)
        self.assertTrue((self.project / "work/vocals.wav").exists())
        self.assertTrue((self.project / "work/pt_segments/002.wav").exists())
        self.assertTrue((self.project / "output/a_dublado_pt.mp4").exists())
        self.assertTrue((self.project / "input/a.mp4").exists())

    def test_queue_journal_keeps_order_and_does_not_restore_cancelled_or_finished_jobs(self):
        other = self.root / "next"
        other.mkdir()
        store = QueueStore(self.root)
        jobs = [{"project_id": p, "session_id": p, "config_overrides": {}} for p in ["lesson", "next"]]
        store.save(jobs)
        self.assertEqual([j["project_id"] for j in QueueStore(self.root).load()], ["lesson", "next"])
        (self.project / "cancelled.json").write_text("{}")
        self.assertEqual([j["project_id"] for j in store.load()], ["next"])
        (other / "state.json").write_text(json.dumps({"completed_stages": ["merge"]}))
        self.assertEqual(store.load(), [])

    def test_initial_preview_runs_only_preparation_stages_and_first_voice_cue(self):
        import queue
        import worker
        config_module = ModuleType("config")
        root = self.root
        class Config:
            PROJECTS_DIR = root
            STAGE_ORDER = ["extract", "separate", "transcribe", "translate", "synthesize", "sync", "merge"]
            enable_vocal_separation = True
            EVICT_IDLE_MODELS = False
            tts_engine = "edge"
            def ensure_dirs(self):
                pass
        config_module.Config = Config
        pipeline_module = ModuleType("pipeline")
        ran = []
        state = SimpleNamespace(completed_stages=[], mark_running=lambda name: None, mark_completed=lambda name, metadata: ran.append(name))
        pipeline_module.PipelineState = object
        pipeline_module.DubbingPipeline = lambda **kwargs: SimpleNamespace(state=state, setup_project=lambda path: None)
        pipeline_module.STAGE_FUNCTIONS = {name: (lambda *args, **kwargs: SimpleNamespace(success=True, metadata={})) for name in Config.STAGE_ORDER}
        (self.project / "work/en.srt").write_text("transcription exists")
        def generate(config, cues, segments, progress):
            self.assertEqual([c.index for c in cues], [1])
            (segments / "001.wav").write_bytes(b"first voice")
            return SimpleNamespace(success=True)
        self.modules["stages.synthesize"]._synthesize_edge = generate
        events = queue.Queue()
        with patch.dict(sys.modules, {**self.modules, "config": config_module, "pipeline": pipeline_module}):
            worker.run("lesson", "preview", {"_studio_task": {"kind": "preview_initial", "id": "b" * 32}}, events)
        records = []
        while not events.empty():
            records.append(events.get())
        self.assertEqual(ran, ["extract", "separate", "transcribe", "translate"])
        self.assertEqual(records[-1][1], "done", records)
        self.assertEqual(records[-1][2]["studio_task"], "preview_initial")
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"old video")

    def test_commit_failure_rolls_back_every_already_replaced_file(self):
        import os
        with patch.dict(sys.modules, self.modules):
            data = render_task(self.project, SimpleNamespace(tts_engine="edge"), self.task, lambda *args: None)
        original_replace = os.replace
        def fail_video(src, dst):
            if str(src).endswith(self.task["id"]) and str(dst).endswith(".mp4"):
                raise PermissionError("Video busy")
            return original_replace(src, dst)
        with patch("studio.os.replace", side_effect=fail_video), self.assertRaises(PermissionError):
            commit_replacement(self.project, self.task, data)
        self.assertEqual((self.project / "work/pt_segments/002.wav").read_bytes(), b"2")
        self.assertEqual((self.project / "output/a_dublado_pt.mp4").read_bytes(), b"old video")
        recover_commits(self.root)
