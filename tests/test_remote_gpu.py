import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import remote_gpu  # noqa: E402

ORIGIN = "https://abc123-5000.proxy.runpod.net"
TOKEN = "test_only_012345678901234567890123456789"


class FakeResponse:
    def __init__(self, status=200, data=None, body=b""):
        self.status_code, self._data, self._body = status, data, body

    def json(self):
        return self._data

    def iter_content(self, size):
        for i in range(0, len(self._body), size):
            yield self._body[i:i + size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakePod:
    """Imita o servidor do Pod: recebe partes, dubla depois de algumas
    consultas e entrega o vídeo e as legendas."""

    def __init__(self, polls_until_done=2, fail_uploads=0, result="ok"):
        self.headers = {}
        self.chunks = {}
        self.started = []
        self.polls = 0
        self.polls_until_done = polls_until_done
        self.fail_uploads = fail_uploads
        self.result = result
        self.deleted = []
        self.cancelled = []
        self.paused = []

    def request(self, method, url, timeout=None, **kwargs):
        assert self.headers["Authorization"] == "Bearer " + TOKEN
        path = url[len(ORIGIN):]
        if path == "/api/upload/chunk":
            if self.fail_uploads:
                self.fail_uploads -= 1
                raise OSError("rede caiu")
            form = kwargs["data"]
            self.chunks[(form["project_id"], form["chunk_index"])] = kwargs["files"]["chunk"][1]
            return FakeResponse(data={"complete": False})
        if path == "/api/start":
            self.started.append(kwargs["json"])
            return FakeResponse(data={"status": "started"})
        if path == "/api/queue/pause":
            self.paused.append(kwargs["json"]["paused"])
            return FakeResponse(data={})
        if path == "/api/jobs":
            self.polls += 1
            if not self.started:
                return FakeResponse(data={"jobs": []})
            job = self.started[-1]
            done = self.polls >= self.polls_until_done
            return FakeResponse(data={"jobs": [{
                "session_id": job["session_id"], "status": "done" if done else "running",
                "result": self.result if done else None, "progress": 0.5, "stage": "Gerando voz",
                "error": "GPU travou" if self.result == "error" else None}]})
        if path.startswith("/api/result/"):
            pid = path.rsplit("/", 1)[1]
            if pid not in {s["project_id"] for s in self.started}:
                return FakeResponse(data={"files": {}, "state": {}})
            return FakeResponse(data={"files": {
                "video": f"/api/file/{pid}/output/Aula%201_dublado_pt.mp4",
                "pt_vtt": f"/api/file/{pid}/output/pt.vtt", "en_vtt": f"/api/file/{pid}/output/en.vtt",
                "en_srt": f"/api/file/{pid}/work/en.srt", "pt_srt": f"/api/file/{pid}/work/pt.srt"},
                "state": {"completed_stages": remote_gpu.STAGES}})
        if path.startswith("/api/file/"):
            return FakeResponse(body=("conteudo " + path.rsplit("/", 1)[1]).encode())
        if method == "DELETE" and path.startswith("/api/downloads/"):
            self.deleted.append(path.rsplit("/", 1)[1])
            return FakeResponse(data={})
        if path == "/api/queue/cancel":
            self.cancelled.extend(kwargs["json"]["sessions"])
            return FakeResponse(data={})
        return FakeResponse(404, {})


def make_project(root: Path, size=10) -> Path:
    project = root / "aula1"
    (project / "input").mkdir(parents=True)
    (project / "input" / "Aula 1.mp4").write_bytes(b"v" * size)
    return project


def job():
    return {"session_id": "local-1", "filename": "Aula 1.mp4", "rel_path": "Curso/Aula 1.mp4",
            "config_overrides": {"tts_engine": "qwen", "WORDS_PER_CUE": 12, "_ignored": 1}}


class RemoteGpuTests(unittest.TestCase):
    def remote(self, pod, **kwargs):
        return remote_gpu.RemoteGPU(ORIGIN, TOKEN, session=pod, sleep=lambda s: None, poll_seconds=0, **kwargs)

    def test_lesson_goes_to_pod_and_result_lands_in_local_project(self):
        pod = FakePod()
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            progress = []
            video = self.remote(pod).run(project, job(), lambda f, d="": progress.append((f, d)),
                                         lambda: False, lambda: False)
            self.assertEqual(video, project / "output" / "Aula 1_dublado_pt.mp4")
            self.assertTrue(video.read_bytes().startswith(b"conteudo"))
            for name in ("output/pt.vtt", "output/en.vtt", "work/en.srt", "work/pt.srt", "output/pt.srt"):
                self.assertTrue((project / name).exists(), name)
            state = json.loads((project / "state.json").read_text(encoding="utf-8"))
            self.assertIn("merge", state["completed_stages"])
            self.assertEqual(state["stage_details"]["merge"]["output_video"], str(video))
            self.assertFalse((project / "remote.json").exists())
            start = pod.started[0]
            self.assertEqual(start["rel_path"], "Curso/Aula 1.mp4")
            self.assertEqual(start["words_per_cue"], 12)
            self.assertNotIn("_ignored", start)
            self.assertEqual(pod.deleted, [start["project_id"]])
            self.assertTrue(any("RunPod" in d for _, d in progress))

    def test_upload_resumes_after_network_failure(self):
        pod = FakePod(fail_uploads=2)
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            self.remote(pod).run(project, job(), lambda *a: None, lambda: False, lambda: False)
            self.assertEqual(len(pod.started), 1)

    def test_already_submitted_lesson_is_not_uploaded_again(self):
        pod = FakePod()
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            remote = self.remote(pod)
            remote.submit(project, "s", "Aula 1.mp4", "", {}, lambda *a: None, lambda: False)
            uploads = len(pod.chunks)
            remote.run(project, job(), lambda *a: None, lambda: False, lambda: False)
            self.assertEqual(len(pod.chunks), uploads)
            self.assertEqual(len(pod.started), 1)

    def test_lesson_sent_ahead_is_sent_again_after_pod_restart(self):
        old_pod, new_pod = FakePod(), FakePod()
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            self.remote(old_pod).submit(project, "s", "Aula 1.mp4", "", {}, lambda *a: None, lambda: False)
            video = self.remote(new_pod).run(project, job(), lambda *a: None, lambda: False, lambda: False)
            self.assertTrue(video.exists())
            self.assertEqual(len(new_pod.started), 1)
            self.assertTrue(new_pod.chunks)
            self.assertNotEqual(new_pod.started[0]["project_id"], old_pod.started[0]["project_id"])

    def test_pod_error_is_reported_and_cancel_cleans_up_pod(self):
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            with self.assertRaises(remote_gpu.RemoteError):
                self.remote(FakePod(result="error")).run(project, job(), lambda *a: None, lambda: False, lambda: False)
        pod = FakePod(polls_until_done=99)
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            calls = {"n": 0}

            def stop():
                calls["n"] += 1
                return calls["n"] > 3
            with self.assertRaises(remote_gpu.Cancelled):
                self.remote(pod).run(project, job(), lambda *a: None, stop, lambda: False)
            self.assertEqual(len(pod.cancelled), 1)
            self.assertFalse((project / "remote.json").exists())

    def test_pause_on_pc_pauses_the_pod(self):
        pod = FakePod(polls_until_done=3)
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder))
            states = iter([True, True, False, False, False])
            self.remote(pod).run(project, job(), lambda *a: None, lambda: False, lambda: next(states, False))
            self.assertEqual(pod.paused, [True, False])

    def test_invalid_settings_fall_back_to_local(self):
        self.assertIsNone(remote_gpu.from_env({}))
        self.assertIsNone(remote_gpu.from_env({"DUB_REMOTE_GPU_URL": "http://evil.example", "DUB_REMOTE_GPU_TOKEN": TOKEN}))
        self.assertIsNone(remote_gpu.from_env({"DUB_REMOTE_GPU_URL": "https://127.0.0.1", "DUB_REMOTE_GPU_TOKEN": TOKEN}))
        self.assertIsNone(remote_gpu.from_env({"DUB_REMOTE_GPU_URL": "https://abc-5000.proxy.runpod.net.evil.test", "DUB_REMOTE_GPU_TOKEN": TOKEN}))
        self.assertIsNone(remote_gpu.from_env({"DUB_REMOTE_GPU_URL": ORIGIN, "DUB_REMOTE_GPU_TOKEN": "curto"}))

    def test_other_providers_are_accepted(self):
        # Sem montar o RemoteGPU: o CI leve não instala a biblioteca requests.
        self.assertTrue(remote_gpu.valid_origin("https://gpu.example.com"))
        self.assertTrue(remote_gpu.valid_origin(ORIGIN))
        for url in ("http://gpu.example.com", "https://127.0.0.1", "https://gpu.local", "https://abc-5000.proxy.runpod.net.evil.test"):
            self.assertFalse(remote_gpu.valid_origin(url), url)

    def test_chunk_upload_goes_in_parallel_and_resumes(self):
        pod = FakePod()
        with tempfile.TemporaryDirectory() as folder:
            project = make_project(Path(folder), size=10)
            (project / "remote.json").write_text(json.dumps({
                "origin": ORIGIN, "remote_pid": "abc123", "session": "pc-abc123", "chunks": [0],
            }), encoding="utf-8")
            with mock.patch.object(remote_gpu, "CHUNK_BYTES", 4):
                self.remote(pod).submit(project, "s", "Aula 1.mp4", "", {}, lambda *a: None, lambda: False)
            sent = {index for (pid, index) in pod.chunks if pid == "abc123"}
            self.assertEqual(sent, {1, 2})  # a parte 0 já estava enviada


if __name__ == "__main__":
    unittest.main()
