"""Require an application token before exposing the dubbing server on a Pod."""
import hmac
import html
import re
import time
from pathlib import Path

# A página da porta 5000 mostra o token só por um tempo depois que o Pod liga e
# até o app conectar pela primeira vez. Depois disso, ele só aparece nos Logs.
REVEAL_SECONDS = 3600
PAGE = Path(__file__).parent / "static" / "pod-connect.html"
PROXY_HOST = re.compile(r"^[a-z0-9]+-[1-9][0-9]{0,4}\.proxy\.runpod\.net$")


def connect_page(host: str, token: str, reveal: bool) -> str:
    url = "https://" + host if PROXY_HOST.match(host) else "https://SEU-POD-5000.proxy.runpod.net"
    if reveal:
        block = ('<div class="field"><span>TOKEN DE CONEXÃO DO LUMINADUB</span>'
                 '<div class="value"><code id="token" class="secret" tabindex="0" title="Clique para mostrar">'
                 + html.escape(token) + '</code><button class="copy" data-copy="token" type="button">Copiar</button></div>'
                 '<p class="hint">Clique no token para ver. Ele é diferente da chave da sua conta RunPod.</p></div>')
    else:
        block = ('<p class="notice">Por segurança, o token não aparece mais aqui porque o app já conectou '
                 'ou o Pod está ligado há mais de 1 hora. Veja a linha <b>CHAVE DO LUMINADUB</b> na aba '
                 '<b>Logs</b> do Pod, ou reinicie o Pod para mostrar de novo.</p>')
    page = PAGE.read_text(encoding="utf-8")
    return page.replace("{{URL}}", html.escape(url)).replace("{{TOKEN_BLOCK}}", block)


def configure_remote(app, environ, clock=time.monotonic):
    from flask import Response, jsonify, request
    remote = environ.get("DUB_REMOTE") == "1"
    token = environ.get("DUB_API_TOKEN", "")
    if remote and not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise RuntimeError("DUB_REMOTE requires a LuminaDub DUB_API_TOKEN of 32-256 URL-safe characters.")
    if not token:
        return
    state = {"started": clock(), "connected": False}

    @app.before_request
    def authenticate_remote():
        supplied = request.headers.get("Authorization", "")
        if hmac.compare_digest(supplied.encode("utf-8"), ("Bearer " + token).encode("utf-8")):
            if request.path == "/api/remote/health":
                state["connected"] = True
            return None
        if remote and request.method == "GET" and request.path == "/":
            host = (request.headers.get("X-Forwarded-Host") or request.host or "").split(",")[0].strip().lower()
            reveal = not state["connected"] and clock() - state["started"] < REVEAL_SECONDS
            response = Response(connect_page(host, token, reveal), mimetype="text/html")
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            return response
        return jsonify({"error": "Authentication required"}), 401

    @app.route("/api/remote/health")
    def remote_health():
        return jsonify({"service": "luminadub", "protocol": 1, "authenticated": True, "mode": "runpod"})
