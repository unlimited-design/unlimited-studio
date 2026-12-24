"""Exercise files loaded on demand by the Studio renderers and source package."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

from studio_app import RUNNER_DIR, ENGINE
from studio_app.web import STATIC_DIR
from motion.look import _layers_for
from motion.rig import ensure_hair_spring_bone, preset, check_rig
from motion.score import asset_path

ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_animated_hair_and_mountain_plates(self):
        rig = preset("human")
        ensure_hair_spring_bone(rig)
        check_rig(rig)
        self.assertIn("hair_back", rig["springs"])
        layers = _layers_for("mountain", "full", None, None)
        self.assertEqual(len(layers), 6)
        for layer in layers:
            self.assertTrue(asset_path(layer["asset"], ROOT).is_file(), layer)

    def test_creative_solver(self):
        tracks = {key: [[0, 0], [12, 1]] for key in ("head", "body", "arm", "forearm", "hand")}
        proc = subprocess.run([sys.executable, "-m", "motion.sample", "sample"],
                              input=json.dumps(tracks), text=True, capture_output=True,
                              check=True, cwd=ENGINE, timeout=20)
        self.assertEqual(len(json.loads(proc.stdout)["poses"]), 360)
        self.assertIn("motion.sample", (RUNNER_DIR / "creative.mjs").read_text())

    def test_preflight_before_install(self):
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-B", "-S", ROOT / "scripts/package_studio.py", "--check"]
            env = dict(os.environ, UNLIMITED_MOTION_ROOT=str(ENGINE))
            check = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, check=True)
            self.assertIn("Motion v1", check.stdout)
            self.assertFalse(list(Path(folder).iterdir()))
            old = Path(folder) / "old"
            (old / "scripts").mkdir(parents=True)
            (old / "scripts/motion").touch(mode=0o755)
            check = subprocess.run(command, cwd=folder, env=dict(env, UNLIMITED_MOTION_ROOT=str(old)),
                                   capture_output=True, text=True)
            self.assertNotEqual(check.returncode, 0)
            self.assertIn("Motion 接口 v1", check.stderr)

    def test_source_package(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "studio_app.tar.gz"
            subprocess.run([sys.executable, ROOT / "scripts/package_studio.py", target],
                           cwd=folder, check=True, timeout=30)
            with tarfile.open(target) as archive:
                names = set(archive.getnames())
                for name in ("unlimited-motion/scripts/motion", "unlimited-studio/scripts/studio"):
                    self.assertEqual(archive.getmember(name).mode, 0o755)
                for name in ("requirements.txt", "scripts/infer_metal_q8.py", "README.md",
                             "SKILL.md", "docs/format.md", "assets/editor.html",
                             "unlimited_motion/actor.py", "unlimited_motion/autobind.py",
                             "unlimited_motion/rig.py", "unlimited_motion/workflow.py",
                             "motion/interface.json", "motion/__init__.py", "motion/sample.py",
                             "motion/metal.py", "motion/svg_drivers.py", "scripts/remove_background.swift",
                             "examples/last-light/take.json", "examples/mountain-greeting/rig.json",
                             "examples/sweet-dreams/dialogue/round-3.json"):
                    self.assertIn("unlimited-motion/" + name, names)
                for name in (".env.example", "studio.py", "studio_app/static/index.html",
                             "studio_app/static/theme.css", "studio_app/static/library.js", "studio_app/shot_revision.py"):
                    self.assertIn("unlimited-studio/" + name, names)
                self.assertFalse(any(name.startswith("unlimited-studio/web/") for name in names))
                self.assertNotIn("unlimited-studio/studio_app/bridge.py", names)
                for name in names:
                    self.assertFalse({".env", ".models", "runs", "project", "tests", ".verify"} & set(Path(name).parts))
                for base, prefix, paths in [
                    (ROOT, "unlimited-studio/", [STATIC_DIR / "index.html", *RUNNER_DIR.glob("*.mjs")]),
                    (ENGINE, "unlimited-motion/", [*ENGINE.glob("assets/world/*.svg"), *ENGINE.glob("runtime/js/*.mjs")]),
                ]:
                    for path in paths:
                        self.assertIn(prefix + path.relative_to(base).as_posix(), names)
