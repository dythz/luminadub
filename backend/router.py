"""Uma porta só para várias instâncias do servidor (uma por placa).

O app fala com este roteador. Cada aula vai sempre para a mesma instância
(pela id do projeto), então upload, progresso, eventos e download de uma aula
nunca se espalham entre servidores. /api/jobs responde a soma das filas e os
comandos de fila (pausar, descansar, cancelar) chegam a todas.

As instâncias compartilham a pasta de projetos, a Biblioteca e os modelos;
só a fila é separada (DUB_LANE). Rode com DUB_ROUTER_BACKENDS="http://127.0.0.1:5000,http://127.0.0.1:5001".
"""
import hashlib
import json
import os
import re

import requests
from flask import Flask, Response, request

BACKENDS = [b.strip().rstrip("/") for b in os.environ.get(
    "DUB_ROUTER_BACKENDS", "http://127.0.0.1:5000,http://127.0.0.1:5001").split(",") if b.strip()]
PORT = int(os.environ.get("DUB_PORT", "5002"))
PID = re.compile(r"[A-Za-z0-9_-]{1,80}")
RESERVED = {"zip", "all"}
METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
# Cabeçalhos que o requests/Flask já resolvem.
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}

app = Flask(__name__)


def backend_for(pid: str) -> int:
    return int(hashlib.sha1(pid.encode("utf-8")).hexdigest(), 16) % len(BACKENDS)


def _pid_from_path(path: str):
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] in (
            "file", "result", "downloads", "thumb", "original", "playback", "events"):
        value = parts[2]
        if parts[1] == "events":  # sessão começa com a id do projeto
            value = value.split("-")[0]
        if PID.fullmatch(value) and value not in RESERVED:
            return value
    return None


def _pid_from_request():
    pid = _pid_from_path(request.path)
    if pid:
        return pid
    if request.is_json:
        data = request.get_json(silent=True) or {}
        if isinstance(data.get("project_id"), str):
            return data["project_id"]
        if isinstance(data.get("session_id"), str):
            return data["session_id"].split("-")[0]
    if request.form.get("project_id"):
        return request.form["project_id"]
    return None


def _headers():
    return {k: v for k, v in request.headers.items() if k.lower() not in HOP}


def _url(base, path):
    query = request.query_string.decode()
    return base + path + ("?" + query if query else "")


def _upstream(base, path, body=None):
    return requests.request(request.method, _url(base, path), headers=_headers(),
                            data=body, stream=True, timeout=(10, 3600), allow_redirects=False)


def _stream(response):
    headers = [(k, v) for k, v in response.raw.headers.items()
               if k.lower() not in HOP and k.lower() != "content-encoding"]

    def generate():
        try:
            for chunk in response.iter_content(64 * 1024):
                yield chunk
        finally:
            response.close()

    return Response(generate(), status=response.status_code, headers=headers)


def _json(base, path, method="GET", payload=None):
    return requests.request(method, base + path, headers=_headers(), json=payload,
                            timeout=30, allow_redirects=False)


@app.route("/", defaults={"path": ""}, methods=METHODS)
@app.route("/<path:path>", methods=METHODS)
def route(path):
    # Lê o corpo uma vez: o multipart do upload precisa ser reenviado inteiro.
    body = request.get_data(cache=True)
    full = "/" + path

    if full in ("/api/queue/pause", "/api/gpu/rest") and request.method == "POST":
        # Vale para todas as instâncias; responde o mesmo estado em todas.
        first = None
        for base in BACKENDS:
            response = _upstream(base, full, body)
            if first is None:
                first = response
            else:
                response.close()
        payload = first.content
        headers = [(k, v) for k, v in first.raw.headers.items()
                   if k.lower() not in HOP and k.lower() != "content-encoding"]
        return Response(payload, status=first.status_code, headers=headers)

    if full == "/api/queue/cancel" and request.method == "POST":
        data = request.get_json(silent=True) or {}
        groups = {}
        for session_id in data.get("sessions") or []:
            pid = str(session_id).split("-")[0]
            groups.setdefault(backend_for(pid), []).append(session_id)
        results = []
        for index, sessions in groups.items():
            try:
                results.extend(_json(BACKENDS[index], full, "POST", {"sessions": sessions}).json() or [])
            except ValueError:
                pass
        return Response(json.dumps(results), mimetype="application/json")

    if full == "/api/jobs" and request.method == "GET":
        return _merged_jobs()

    pid = _pid_from_request()
    base = BACKENDS[backend_for(pid)] if pid else BACKENDS[0]
    return _stream(_upstream(base, full, body))


def _merged_jobs():
    merged, state = [], {"pause": {}, "rest": {}}
    for index, base in enumerate(BACKENDS):
        try:
            data = _json(base, "/api/jobs").json()
        except Exception:
            continue
        if index == 0:
            state = {"pause": data.get("pause", {}), "rest": data.get("rest", {})}
        for job in data.get("jobs", []):
            job = dict(job)
            try:  # ids únicos entre as instâncias
                job["id"] = index * 100000 + int(job.get("id") or 0)
            except (TypeError, ValueError):
                pass
            merged.append(job)
    return Response(json.dumps({"jobs": merged, **state}), mimetype="application/json")


if __name__ == "__main__":
    print(f"Roteador de GPUs na porta {PORT} -> {', '.join(BACKENDS)}")
    try:
        from waitress import serve
        serve(app, host=os.environ.get("DUB_HOST", "0.0.0.0"), port=PORT, threads=64,
              max_request_body_size=10 * 1024 * 1024 * 1024)
    except ImportError:
        app.run(host=os.environ.get("DUB_HOST", "0.0.0.0"), port=PORT, threaded=True)
