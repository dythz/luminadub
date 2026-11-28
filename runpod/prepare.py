"""Download a verified server bundle. Run on the Pod, not on the desktop."""
import hashlib
import os
import re
import stat
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

TAG = "v0.3.0-beta.3"
BASE = f"https://github.com/dythz/luminadub/releases/download/{TAG}"
ARCHIVE = "LuminaDub-Server.zip"


def safe_member(name):
    path = PurePosixPath(name)
    if not name or "\\" in name or ":" in name or path.is_absolute() or ".." in path.parts:
        raise ValueError("Invalid archive path")
    return path


def prepare(root):
    root = Path(root).resolve()
    downloads = root / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(BASE + "/SHA256SUMS.txt", timeout=60) as response:
        checksums = response.read(65536).decode("utf-8-sig")
    expected = next((line.split()[0].lower() for line in checksums.splitlines() if len(line.split()) == 2 and line.split()[1] == ARCHIVE), "")
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise RuntimeError("Server checksum unavailable; wait for the GitHub build to finish.")
    archive = downloads / ARCHIVE
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        part = archive.with_suffix(".part")
        size = 0
        with urllib.request.urlopen(BASE + "/" + ARCHIVE, timeout=90) as response, part.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > 150 * 1024 * 1024:
                    raise RuntimeError("Unexpected server archive size")
                output.write(chunk)
        if hashlib.sha256(part.read_bytes()).hexdigest() != expected:
            raise RuntimeError("Server checksum mismatch. Try again.")
        os.replace(part, archive)
    server = root / ("server-" + expected[:12])
    marker = server / ".bundle-ready"
    if not marker.exists():
        with zipfile.ZipFile(archive) as bundle:
            if sum(info.file_size for info in bundle.infolist()) > 500 * 1024 * 1024:
                raise RuntimeError("Unexpected extracted size")
            for info in bundle.infolist():
                safe_member(info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError("Links are not allowed in the server bundle")
            bundle.extractall(server)
        if not (server / "server.py").is_file() or not (server / "remote_auth.py").is_file():
            raise RuntimeError("Invalid server bundle")
        marker.write_text(expected, encoding="utf-8")
    return server


if __name__ == "__main__":
    print(prepare(sys.argv[1]))
