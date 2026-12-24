"""End-to-end integration. Only the external Agent inference is a fixture."""
import base64
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import studio
from studio_app import ENGINE, agent_director, local_model, web
from unlimited_motion.io import read_json


def direction(_prompt, *, provider):
    assert provider == "local"
    take = read_json(agent_director.TEMPLATE)
    take["score"] = [dict(t=t, x=480, camera=0, zoom=1, lift=0, gesture=t) for t in (0, 1)]
    take.pop("beacon")
    take["layers"] = take["layers"][:1]
    return {"take": take, "direction": "检查编排"}, {"backend": "fixture"}


class CombinedStudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        runs = self.home / "generation"
        for obj, name, value in [
            (web, "RUNS_ROOT", runs), (web, "_JOBS_FILE", runs / "studio_jobs/jobs.json"),
            (web, "_JOBS", {}), (local_model, "prerequisites", lambda **kw: []),
            (agent_director, "invoke", direction),
        ]:
            ctx = patch.object(obj, name, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        with patch("socket.getfqdn", side_effect=AssertionError("loopback startup must not need DNS")):
            server = studio.StudioServer(("127.0.0.1", 0), studio.HTTP)
        self.assertEqual(server.server_name, "127.0.0.1")
        server.allowed = {f"127.0.0.1:{server.server_port}"}
        self.base = "http://" + next(iter(server.allowed))
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, **headers):
        raw = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, raw, {"Content-Type": "application/json", "Origin": self.base, **headers})
        with urlopen(req, timeout=30) as response:
            return json.load(response) if response.headers.get_content_type() == "application/json" else response.read()

    def generate(self, skill, background="skill"):
        svg = (ENGINE / "assets/cast/compass.svg").read_bytes()
        payload = dict(planner="basic", preset="hop", kind="object", duration=1, aspect="9:16",
                       audio="none", image_name="compass.svg", image_b64=base64.b64encode(svg).decode())
        if skill:
            payload.pop("preset")
            payload.update(planner="agent", topic="旋转", driver="rig", recognizer="structure",
                           provider="local", background=background)
        key = self.request("/api/svg-motion", payload)["job"]["id"]
        deadline = time.monotonic() + 100
        reviews = 0
        while time.monotonic() < deadline:
            job = next(j for j in self.request("/api/jobs")["jobs"] if j["id"] == key)
            if job["status"] == "awaiting-review":
                self.assertFalse(job.get("error"), job)
                reviews += 1
                self.assertEqual(reviews, 1)
                check = self.request("/api/agent/" + key, dict(action="preflight", version=job["review_version"]))
                self.assertEqual(check, dict(services=[], errors=[]))
                self.request("/api/agent/" + key, dict(action="approve", version=job["review_version"]))
            elif job["status"] != "running":
                self.assertEqual(job["status"], "ok", job)
                self.assertEqual(reviews, int(skill))
                return next(r for r in self.request("/api/runs")["runs"] if r["mp4_url"] == job["mp4_url"])
            time.sleep(.08)
        self.fail("Generation timeout")

    def test_three_tabs_and_legacy_bookmarks(self):
        nav = ["/create", "/library", "/rig"]
        for path in ("/", "/index.html", *nav):
            with self.subTest(path=path):
                html = self.request(path).decode()
                self.assertIn('href="/theme.css"', html)
                links = html.split("<nav ", 1)[1].split("</nav>", 1)[0]
                self.assertEqual(re.findall(r'href="(/[^"]+)"', links), nav)
                self.assertEqual(re.findall(r'>([^<>]+)</a>', links), ["新建生成", "作品库", "自动骨骼"])
                self.assertNotIn("剪辑台", html)
                self.assertNotIn('href="/editor', html)
                self.assertIn('href="/library?run=', html)
        self.assertIn(b"color-scheme: dark", self.request("/theme.css"))
        self.assertIn(b"/theme.css", self.request("/?mode=svg"))
        for old in ("/", "/index.html", "/editor"):
            with urlopen(self.base + old + "?clip=studio_jobs%2Fsvg-demo", timeout=3) as response:
                self.assertEqual(response.url, self.base + "/library?run=studio_jobs%2Fsvg-demo")
                self.assertIn(b'id="view-library"', response.read())
        with urlopen(self.base + "/editor", timeout=3) as response:
            self.assertEqual(response.url, self.base + "/library")

    def test_transparent_skill_download_keeps_alpha(self):
        run = self.generate(True, "transparent")
        self.assertTrue(run["mp4_url"].endswith("/film.webm"))
        folder = web.RUNS_ROOT / run["id"]
        video = folder/"film.webm"
        before = video.read_bytes()
        self.assertEqual(self.request(run["mp4_url"],Range="bytes=0-31"), before[:32])
        self.assertNotIn("mp4_sha256", read_json(folder/"evidence.json"))
        # The default VP9 decoder can silently discard alpha. Decode with libvpx.
        mask = subprocess.check_output(["ffmpeg","-v","error","-c:v","libvpx-vp9","-i",str(video),
                                        "-vf","alphaextract","-frames:v","1","-f","rawvideo","-"])
        self.assertEqual((min(mask),max(mask)), (0,255))
        self.assertEqual(self.request(run["mp4_url"]), before)

    def test_end_to_end(self):
        for path in ("/", "/create", "/rig", "/library"):
            self.assertIn(b"<!doctype html", self.request(path).lower())
        for path, headers in [("/api/library", {"Host":"not-local.test"}), ("/api/jobs", {"Origin":"https://invalid.test"})]:
            with self.assertRaises(HTTPError) as error:
                self.request(path, **headers)
            self.assertEqual(error.exception.code, 403)
            error.exception.close()
        evidence = os.environ.get("STUDIO_TEST_OUTPUT")
        for skill in [False, True]:
            run = self.generate(skill)
            self.assertTrue(run["mp4_url"].startswith("/generated/"))
            self.assertIn(b"ftyp", self.request(run["mp4_url"], Range="bytes=0-31"))
            movie = web.RUNS_ROOT / run["id"] / "film.mp4"
            self.assertEqual(movie.read_bytes(), self.request(run["mp4_url"]))
            self.assertFalse(run["edit_modes"])
            if evidence:
                out = Path(evidence)
                out.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(movie, out / ("agent.mp4" if skill else "basic.mp4"))
            self.request("/api/video/delete", dict(url=run["mp4_url"]))
            self.assertEqual(self.request("/api/runs")["runs"], [])
            self.request("/api/video/restore", dict(url=run["mp4_url"]))
            self.assertEqual(self.request("/api/runs")["runs"][0]["id"], run["id"])
            self.request("/api/video/delete", dict(url=run["mp4_url"]))

    def test_project_commands_retired(self):
        for route, body in [("/api/library",None),("/api/task/"+"a"*32,None),
                            ("/api/command",{"op":"new-project","name":"ignored"})]:
            with self.assertRaises(HTTPError) as error:
                self.request(route,body)
            self.assertEqual(error.exception.code,404)
            error.exception.close()
        self.assertFalse((self.home/"studio.sqlite").exists())
