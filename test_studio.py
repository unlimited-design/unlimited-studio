"""Integration coverage for reusing an edited take and exporting it from another project."""
import copy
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
        old = studio.DATA
        studio.DATA = Path(self.tmp.name)
        self.addCleanup(setattr, studio, "DATA", old)
        studio.init()

    def test_collect_and_export(self):
        with studio.db() as con:
            source = studio.get(con, "project", "last-light")
            # Keep this reuse/export fixture silent and independent of soundtrack synthesis.
            key = source["shots"][0]["performance"]
            performance = studio.get(con, "performance", key)
            performance["take"]["audio"] = "none"
            studio.put(con, "performance", key, performance)
        first = dict(source["shots"][0], tempo=2, camera="locked")
        studio.perform_job("save-performance", {"name": "赶路", "shot": first}, "test")
        saved = studio.TASKS["test"]
        self.assertEqual(saved["status"], "done", saved)
        dest = studio.command({"op": "new-project", "name": "再过山口"})
        added = studio.shot(saved["result"]["id"], "再过山口")
        added["caption"] = "信到了。"
        command = dict(dest, op="save", shots=[added, copy.deepcopy(source["shots"][1])])
        dest = studio.command(command)
        with self.assertRaisesRegex(ValueError, "更新"):
            studio.command(command)
        with studio.db() as con:
            self.assertEqual(studio.get(con, "project", "last-light"), source)
            record = studio.export(con, dest)
        path = studio.DATA / "exports" / record["id"]
        info = studio.probe(path / "film.mp4")
        self.assertAlmostEqual(float(info["format"]["duration"]), 11.0, delta=.08)
        self.assertEqual({s["codec_name"] for s in info["streams"]}, {"h264", "aac", "mov_text"})
        manifest = json.loads((path / "project.json").read_text())
        self.assertEqual(manifest["shots"][0]["render"], saved["result"]["preview"])
        self.assertIn("00:00:06,000", (path / "captions.srt").read_text())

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

        for route in ["/", "/editor", "/theme.css", "/style.css", "/app.js", "/api/library", "/media/courier/poster.jpg"]:
            self.assertTrue(get(route).startswith(b"HTTP/1.0 200"), route)
        movie = get("/media/wayfinder/film.mp4", "Range: bytes=0-31\r\n")
        head, body = movie.split(b"\r\n\r\n", 1)
        self.assertIn(b"206 Partial Content", head)
        self.assertEqual(len(body), 32)
        self.assertIn(b"ftyp", body)
        self.assertIn(b"416", get("/media/courier/film.mp4", "Range: bytes=-0\r\n").splitlines()[0])


if __name__ == "__main__":
    unittest.main()
