"""Shared, versioned discovery of the separately installed Motion engine."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNNER_DIR = ROOT / "runtime" / "js"


def find_motion():
    explicit = os.environ.get("UNLIMITED_MOTION_ROOT")
    candidates = [Path(explicit).expanduser()] if explicit else [
        ROOT.parent / "unlimited-motion-core", ROOT.parent / "unlimited-motion",
    ]
    for item in candidates:
        if (item / "scripts/motion").is_file():
            return item.resolve()
    raise RuntimeError("找不到 Motion，请设置 UNLIMITED_MOTION_ROOT 指向引擎目录。")


ENGINE = find_motion()


def require_engine():
    try:
        manifest = json.loads((ENGINE / "motion/interface.json").read_text(encoding="utf-8"))
        required = ("scripts/motion", "SKILL.md", "docs/format.md", "unlimited_motion/workflow.py",
                    "motion/svg_drivers.py", "motion/auto_rig.py", "runtime/js/walk.mjs",
                    "runtime/js/eye_lens.mjs", "runtime/js/subject_svg.mjs", "runtime/js/track_audit.mjs")
        if (type(manifest["version"]) is int and manifest["version"] == 1
                and {"make", "check", "finish"}.issubset(manifest["commands"])
                and {"rig.json", "take.json", "state.json"}.issubset(manifest["formats"])
                and manifest.get("runtime") == "runtime/js" and all((ENGINE / f).is_file() for f in required)
                and os.access(ENGINE / "scripts/motion", os.X_OK)):
            return
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise RuntimeError("生成工作台需要完整的 Motion 接口 v1，请检查 UNLIMITED_MOTION_ROOT 和引擎版本。")


require_engine()
sys.path.insert(0, str(ENGINE))
