"""Roteador que junta várias instâncias do servidor numa porta só."""
import io
import json
import os
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
try:
    import requests  # noqa: F401  (o roteador usa requests)
    from flask import Flask, request
    from werkzeug.serving import make_server
except ImportError as error:  # CI leve não instala requests
    raise unittest.SkipTest(f"sem dependências do roteador: {error}")

calls = []


def make_backend(name):
    app = Flask(name)

    @app.get("/api/jobs")
    def jobs():
        return {"jobs": [{"id": 1, "session_id": name + "-1", "status": "running"}],
                "pause": {"paused": name == "A"}, "rest": {"resting": False}}

    @app.post("/api/start")
    def start():
        return {"backend": name, "project": (request.get_json() or {}).get("project_id")}

    @app.post("/api/upload/chunk")
    def upload():
        return {"backend": name, "project": request.form.get("project_id")}

    @app.get("/api/file/<pid>/<path:rest>")
    def file(pid, rest):
        return {"backend": name, "pid": pid}

    @app.post("/api/queue/pause")
    def pause():
        calls.append(name)
        return {"backend": name}

    @app.post("/api/queue/cancel")
    def cancel():
        return [{"backend": name, "sessions": request.get_json()["sessions"]}]

    return app


def serve(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class RouterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servers = []
        urls = []
        for name in ("A", "B"):
            server, url = serve(make_backend(name))
            cls.servers.append(server)
            urls.append(url)
        os.environ["DUB_ROUTER_BACKENDS"] = ",".join(urls)
        import importlib
        import router
        cls.router = importlib.reload(router)
        cls.client = cls.router.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()

    def pid_for(self, index):
        for i in range(1000):
            pid = f"{i:012x}"
            if self.router.backend_for(pid) == index:
                return pid
        self.fail("nenhuma id mapeia para o backend")

    def test_jobs_from_both_instances_are_merged(self):
        data = self.client.get("/api/jobs").get_json()
        self.assertEqual(len(data["jobs"]), 2)
        self.assertEqual(len({job["id"] for job in data["jobs"]}), 2)  # ids únicos
        self.assertTrue(data["pause"]["paused"])  # estado da instância principal

    def test_each_lesson_goes_to_the_same_instance(self):
        for index, name in ((0, "A"), (1, "B")):
            pid = self.pid_for(index)
            self.assertEqual(self.client.get(f"/api/file/{pid}/output/a.mp4").get_json()["backend"], name)
            started = self.client.post("/api/start", json={"project_id": pid, "session_id": pid + "-1"}).get_json()
            self.assertEqual(started["backend"], name)

    def test_upload_form_routes_by_project(self):
        pid = self.pid_for(1)
        data = {"project_id": pid, "chunk_index": "0", "total_chunks": "1",
                "filename": "a.mp4", "chunk": (io.BytesIO(b"x"), "a.mp4")}
        result = self.client.post("/api/upload/chunk", data=data, content_type="multipart/form-data").get_json()
        self.assertEqual(result, {"backend": "B", "project": pid})

    def test_pause_reaches_every_instance(self):
        calls.clear()
        self.client.post("/api/queue/pause", json={"paused": True})
        self.assertEqual(sorted(calls), ["A", "B"])

    def test_cancel_is_split_by_session(self):
        pids = [self.pid_for(0), self.pid_for(1)]
        result = self.client.post("/api/queue/cancel",
                                  json={"sessions": [pids[0] + "-1", pids[1] + "-2"]}).get_json()
        by_backend = {item["backend"]: item["sessions"] for item in result}
        self.assertEqual(by_backend["A"], [pids[0] + "-1"])
        self.assertEqual(by_backend["B"], [pids[1] + "-2"])


if __name__ == "__main__":
    unittest.main()
