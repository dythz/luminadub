"""Rotas do servidor exercitadas num processo isolado.

Importar server.py no processo do unittest mexeria no ambiente real
(APP_BASE_DIR já foi lido por outro teste), então o teste roda um filho com um
APP_BASE_DIR temporário e confere o resultado.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"

SCRIPT = r'''
import io, json, os
from pathlib import Path
import server

client = server.app.test_client()
out = {}

# Arquivo válido dentro da pasta do projeto.
project = Path(os.environ["APP_BASE_DIR"]) / "data" / "projects" / "abc123"
(project / "output").mkdir(parents=True, exist_ok=True)
(project / "output" / "aula.mp4").write_bytes(b"video")
out["valid_file"] = client.get("/api/file/abc123/output/aula.mp4").status_code
# Nome de projeto fora do formato permitido é recusado.
out["bad_project"] = client.get("/api/file/abc.def/output/aula.mp4").status_code
out["missing_file"] = client.get("/api/file/abc123/output/nao-existe.mp4").status_code

def upload(**fields):
    data = dict(fields)
    data["chunk"] = (io.BytesIO(b"x" * 8), "a.mp4")
    return client.post("/api/upload/chunk", data=data, content_type="multipart/form-data").status_code

out["upload_ok"] = upload(project_id="abc123", chunk_index="0", total_chunks="1", filename="a.mp4")
out["upload_bad_project"] = upload(project_id="..", chunk_index="0", total_chunks="1", filename="a.mp4")
out["upload_name_ok"] = upload(project_id="abc124", chunk_index="0", total_chunks="1", filename="../a.mp4")
projects = Path(os.environ["APP_BASE_DIR"]) / "data" / "projects"
out["upload_name_saved"] = (projects / "abc124" / "input" / "a.mp4").exists()
out["upload_name_escaped"] = (projects / "abc124" / "a.mp4").exists() or (projects / "a.mp4").exists()
out["upload_bad_index"] = upload(project_id="abc125", chunk_index="5", total_chunks="2", filename="a.mp4")

# Pastas da Biblioteca.
out["folders_empty"] = client.get("/api/library/folders").get_json()
created = client.post("/api/library/folders", json={"name": "NK", "color": "#7FB6FF"})
out["folder_create"] = created.status_code
folder = created.get_json()
out["folder_color"] = folder.get("color")
out["folder_assign"] = client.post("/api/library/folders/assign", json={"course": "NK101", "folder": folder["id"]}).status_code
out["folder_state"] = client.get("/api/library/folders").get_json()
out["folder_delete"] = client.delete("/api/library/folders/" + folder["id"]).status_code

# Dicionário de pronúncia.
out["pron_create"] = client.post("/api/pronunciations", json={"from": "Nuke", "to": "nuke"}).status_code
out["pron_list"] = client.get("/api/pronunciations").get_json()
out["pron_delete"] = client.delete("/api/pronunciations", json={"from": "Nuke"}).status_code

# Fila e armazenamento.
out["queue_move_invalid"] = client.post("/api/queue/move", json={"session_id": "x", "action": "top"}).status_code
storage = client.get("/api/storage")
out["storage"] = [storage.status_code, sorted(storage.get_json())]

print("RESULT" + json.dumps(out))
'''


class ServerRoutes(unittest.TestCase):
    def test_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, APP_BASE_DIR=tmp, PYTHONPATH=str(BACKEND), DUB_PROFILE="cpu")
            proc = subprocess.run([sys.executable, "-c", SCRIPT], cwd=str(BACKEND), env=env,
                                  capture_output=True, text=True, timeout=600)
            self.assertEqual(proc.returncode, 0, proc.stderr[-4000:])
            line = next(l for l in proc.stdout.splitlines() if l.startswith("RESULT"))
            data = json.loads(line[len("RESULT"):])

        self.assertEqual(data["valid_file"], 200)
        self.assertEqual(data["bad_project"], 400)
        self.assertEqual(data["missing_file"], 404)
        self.assertEqual(data["upload_ok"], 200)
        self.assertEqual(data["upload_bad_project"], 400)
        self.assertEqual(data["upload_name_ok"], 200)  # o nome é limpo, não recusado
        self.assertTrue(data["upload_name_saved"])
        self.assertFalse(data["upload_name_escaped"])
        self.assertEqual(data["upload_bad_index"], 400)
        self.assertEqual(data["folders_empty"], {"folders": [], "courses": {}})
        self.assertEqual(data["folder_create"], 200)
        self.assertEqual(data["folder_color"], "#7fb6ff")
        self.assertEqual(data["folder_assign"], 200)
        self.assertEqual(data["folder_state"]["courses"], {"NK101": data["folder_state"]["folders"][0]["id"]})
        self.assertEqual(data["folder_delete"], 200)
        self.assertEqual(data["pron_create"], 200)
        self.assertEqual(data["pron_list"], {"entries": [{"from": "Nuke", "to": "nuke"}]})
        self.assertEqual(data["pron_delete"], 200)
        self.assertEqual(data["queue_move_invalid"], 400)
        self.assertEqual(data["storage"][0], 200)
        for key in ("reclaimable_bytes", "input_reclaimable_bytes", "archive_projects", "busy_projects"):
            self.assertIn(key, data["storage"][1])


if __name__ == "__main__":
    unittest.main()
