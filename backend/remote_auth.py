"""Require an application token before exposing the dubbing server on a Pod."""
import hmac
import re


def configure_remote(app, environ):
    from flask import jsonify, request
    remote = environ.get("DUB_REMOTE") == "1"
    token = environ.get("DUB_API_TOKEN", "")
    if remote and not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise RuntimeError("DUB_REMOTE requires a LuminaDub DUB_API_TOKEN of 32-256 URL-safe characters.")
    if not token:
        return

    @app.before_request
    def authenticate_remote():
        supplied = request.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied.encode("utf-8"), ("Bearer " + token).encode("utf-8")):
            return jsonify({"error": "Authentication required"}), 401

    @app.route("/api/remote/health")
    def remote_health():
        return jsonify({"service": "luminadub", "protocol": 1, "authenticated": True, "mode": "runpod"})
