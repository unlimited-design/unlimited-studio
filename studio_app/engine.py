"""Only one CLI boundary for project shots and reviewed Skill versions."""
import os
import subprocess
import sys

from . import ENGINE, require_engine
from motion.settings import render_env


def engine_run(args):
    from .svg_task import _RENDER_LOCK
    require_engine()
    env = dict(render_env(), MOTION_PYTHON=sys.executable)
    if os.environ.get("UNLIMITED_MOTION_HOME"):
        env["UNLIMITED_MOTION_HOME"] = os.environ["UNLIMITED_MOTION_HOME"]
    with _RENDER_LOCK:
        proc = subprocess.run([str(ENGINE / "scripts/motion"), *map(str, args)],
                              cwd=ENGINE, env=env, capture_output=True, text=True, timeout=1200)
    if proc.returncode:
        detail = (proc.stderr.strip().splitlines() or ["请检查 FFmpeg 和渲染依赖"])[-1]
        raise ValueError(f"motion {args[0]} 失败。{detail[:200]}")
