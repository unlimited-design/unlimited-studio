"""Read-only compatibility for exports from earlier Studio installations."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import studio


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = studio.web.RUNS_ROOT
        self.home = Path(self.tmp.name).resolve()
        studio.web.RUNS_ROOT = self.home / "generation"
        self.addCleanup(setattr, studio.web, "RUNS_ROOT", old)
        self.archive = self.home / "exports" / ("a"*32)
        self.archive.mkdir(parents=True)
        (self.archive / "film.mp4").write_bytes(b"sample" * 100)
        (self.archive / "project.json").write_text(json.dumps({"project": {"name": "旧作品", "revision": 3}}))
        (self.home / "studio.sqlite").write_bytes(b"do-not-touch")

    def test_browser_routes(self):
        class Connection:
            def __init__(self, message):
                self.input = io.BytesIO(message)
                self.output = io.BytesIO()

            def makefile(self, *_):
                return self.input

            def sendall(self, data):
                self.output.write(data)

        def get(route, headers=""):
            conn = Connection(f"GET {route} HTTP/1.0\r\nHost: localhost:7816\r\n{headers}\r\n".encode())
            studio.HTTP(conn, ("127.0.0.1", 1), SimpleNamespace(allowed={"localhost:7816"}))
            return conn.output.getvalue()

        for route in ["/", "/theme.css", "/library.js", "/library"]:
            self.assertTrue(get(route).startswith(b"HTTP/1.0 200"), route)
        url = "/media/" + self.archive.name + "/film.mp4"
        library = json.loads(get("/api/runs").split(b"\r\n\r\n", 1)[1])
        self.assertEqual(library["exports"][0]["url"], url)
        self.assertEqual(library["exports"][0]["name"], "旧作品")
        self.assertIn(b"302", get("/editor").splitlines()[0])
        for route in ["/app.js", "/style.css", "/media/../studio.sqlite", url + "/../studio.sqlite"]:
            self.assertIn(b"404", get(route).splitlines()[0])
        movie = get(url, "Range: bytes=0-31\r\n")
        head, body = movie.split(b"\r\n\r\n", 1)
        self.assertIn(b"206 Partial Content", head)
        self.assertEqual(len(body), 32)
        self.assertTrue(get(url, "Range: bytes=-6\r\n").endswith(b"sample"))
        self.assertIn(b"416", get(url, "Range: bytes=-0\r\n").splitlines()[0])
        (self.archive / "captions.srt").symlink_to(self.home / "studio.sqlite")
        self.assertIn(b"404", get(url.replace("film.mp4", "captions.srt")).splitlines()[0])
        self.assertEqual((self.home / "studio.sqlite").read_bytes(), b"do-not-touch")


if __name__ == "__main__":
    unittest.main()
