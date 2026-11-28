import hashlib
import importlib.util
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("runpod_prepare", Path(__file__).resolve().parents[1] / "runpod" / "prepare.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class BundleTests(unittest.TestCase):
    def archive(self, extra=None):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as bundle:
            bundle.writestr("server.py", "# server")
            bundle.writestr("remote_auth.py", "# auth")
            if extra:
                bundle.writestr(extra, "bad")
        return buffer.getvalue()

    def responses(self, data, digest=None):
        checksum = f"{digest or hashlib.sha256(data).hexdigest()}  LuminaDub-Server.zip\n".encode()
        def open_response(url, timeout):
            if url == prepare.BASE + "/SHA256SUMS.txt":
                return io.BytesIO(checksum)
            if url == prepare.BASE + "/LuminaDub-Server.zip":
                return io.BytesIO(data)
            raise AssertionError("Unexpected source")
        return open_response

    def test_verified_bundle_is_reused_without_redownloading_archive(self):
        data = self.archive()
        with tempfile.TemporaryDirectory() as folder, patch.object(prepare.urllib.request, "urlopen", side_effect=self.responses(data)) as network:
            server = prepare.prepare(folder)
            self.assertTrue((server / "server.py").is_file())
            self.assertEqual(prepare.prepare(folder), server)
            self.assertEqual(network.call_count, 3)

    def test_modified_download_is_not_extracted(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(prepare.urllib.request, "urlopen", side_effect=self.responses(self.archive(), "0"*64)):
            with self.assertRaises(RuntimeError):
                prepare.prepare(folder)
            self.assertFalse(list(Path(folder).glob("server-*")))

    def test_traversal_in_verified_zip_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(prepare.urllib.request, "urlopen", side_effect=self.responses(self.archive("../escape.txt"))):
            with self.assertRaises(ValueError):
                prepare.prepare(folder)
            self.assertFalse((Path(folder) / "escape.txt").exists())
