"""Check both Studio launch commands and the public browser routes."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from studio_app import web


class StudioNavigationTests(unittest.TestCase):
    def test_studio_entrypoint(self):
        with patch.object(web, "serve", return_value=0) as serve:
            self.assertEqual(web.main([]), 0)
            serve.assert_called_once_with("127.0.0.1", 7816)
            serve.reset_mock()
            self.assertEqual(web.main(["--port", "18765"]), 0)
            serve.assert_called_once_with("127.0.0.1", 18765)

    def test_launch_outside_repository(self):
        from studio_app import ROOT, ENGINE
        with tempfile.TemporaryDirectory() as folder:
            env = dict(PATH=os.environ["PATH"], HOME=folder, MOTION_PYTHON=sys.executable,
                       UNLIMITED_MOTION_ROOT=str(ENGINE), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([ROOT / "scripts/studio", "--help"], cwd=folder, env=env,
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertIn("Unlimited Studio", result.stdout)
            for flag in ("--host", "--port", "--open"):
                self.assertIn(flag, result.stdout)
            broken = Path(folder) / "old"
            (broken / "scripts").mkdir(parents=True)
            (broken / "scripts/motion").touch()
            env["UNLIMITED_MOTION_ROOT"] = str(broken)
            invalid = subprocess.run([ROOT / "scripts/studio", "--port", "0"], cwd=folder, env=env,
                                     capture_output=True, text=True, timeout=20)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("接口 v1", invalid.stderr)

    def test_studio_is_local_only(self):
        with self.assertRaisesRegex(ValueError, "本机"):
            web.serve("0.0.0.0", 0)

    def test_public_pages(self):
        with web.ThreadingHTTPServer(("127.0.0.1", 0), web.StudioHandler) as server:
            base = f"http://127.0.0.1:{server.server_port}"
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
            try:
                for path in ("/", "/index.html", "/create", "/library", "/rig"):
                    with self.subTest(path=path), urlopen(base + path, timeout=3) as response:
                        page = response.read().decode()
                        self.assertIn("<h1>Unlimited Studio</h1>", page)
                        for name in ("create", "library", "rig"):
                            self.assertIn(f'id="view-{name}"', page)
                        for removed in ("video40", "view-tech", "syncTechPlayer", "技术方案", "40 题测试集"):
                            self.assertNotIn(removed, page)
                for path in ("/video40", "/tech", "/assets/studio.html", "/batch", "/api/batch"):
                    with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                        urlopen(base + path, timeout=3)
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
            finally:
                server.shutdown()
