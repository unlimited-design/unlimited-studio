"""Run the original Skill CLI with an immutable input directory per review version."""
import hashlib
import os
import shutil
import tempfile
from uuid import uuid4
from pathlib import Path

from unlimited_motion.io import read_json, write_json
from .engine import engine_run
from . import agent_director as director

FILES = {"action-check.mp4", "staging-review.jpg", "binding-report.json", "binding.html",
         "take.json", "rig.json"}


def _cli(command, folder, *args):
    engine_run([command, "--job", folder, *args])


def version_dir(folder, version):
    return folder / "versions" / f"v{version:04d}"


def preview(folder, cfg, topic, progress, *, version=1, feedback="", rig=None, take=None):
    source = folder/"actor.svg"
    previous = None
    if version == 1:
        rig = director.portrait_rig(source.read_bytes(), cfg["kind"])
    else:
        base = version_dir(folder, version-1)
        old_rig = read_json(base/"rig.json")
        if rig is not None:
            director.validate_rig(rig, old_rig)
        else:
            rig = old_rig
        previous = read_json(base/"take.json")
        # Older jobs used "mountain" to mean the director's original scene.
        if "background" not in previous and cfg.get("background") == "mountain":
            cfg = dict(cfg, background="skill")
    if version == 1 or feedback:
        request_id = uuid4().hex[:12]

        def rejected(attempt, reason, script, route):
            path = folder/"diagnostics"/f"v{version:04d}-{request_id}-attempt{attempt}.json"
            write_json(path, dict(attempt=attempt, provider=cfg["provider"], model=route.get("actual_model"),
                                  response_sha256=route.get("response_sha256"), error=reason, script=script))
            if attempt == 1:
                progress("Agent Skill · 原模型自动返修 1/1 · " + reason[:130])

        progress("Agent Skill · 编写镜头和动作脚本")
        spec, route = director.direct(cfg, topic, rig, previous, feedback, on_invalid=rejected)
    else:
        spec = director.validate_take(previous if take is None else take, cfg, rig)
        route = dict(backend="editor", direction="已按编辑文件重新生成动作检查片")
    target = version_dir(folder, version)
    target.parent.mkdir(exist_ok=True)
    auto = cfg["auto"] and version == 1
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        work = Path(tmp)/"job"
        progress("Unlimited Motion · " + ("直接导出" if auto else "绑定、动作检查与构图预览"))
        if version == 1:
            script = Path(tmp)/"take.json"
            write_json(script, spec)
            args = ["--kind", cfg["kind"], "--svg", source, "--take", script]
            if rig:
                write_json(Path(tmp)/"rig.json", rig)
                args += ["--rig", Path(tmp)/"rig.json"]
            _cli("make", work, *args, *(["--auto"] if auto else []))
        else:
            work.mkdir()
            for name in ("actor.svg", "binding-report.json"):
                shutil.copyfile(base/name, work/name)
            state = read_json(base/"state.json")
            write_json(work/"state.json", dict(version=1, stage="bound", actor=state["actor"]))
            write_json(work/"rig.json", rig)
            write_json(work/"take.json", spec)
            _cli("check", work)
        write_json(work/"director.json", route)
        os.rename(work, target)
    if auto:
        return publish(folder, cfg, topic, version)
    return None, dict(version=version, direction=route["direction"])


def publish(folder, cfg, topic, version, *, approve=False):
    from .svg_task import services
    job = version_dir(folder, version)
    if approve:
        _cli("finish", job, "--approve")
    state = read_json(job/"state.json")
    if state.get("stage") != "complete":
        raise ValueError("当前版本尚未完成导出")
    name = "film.webm" if cfg.get("background") == "transparent" else "film.mp4"
    movie = folder/name
    os.replace(job/name, movie)
    sha = hashlib.sha256(movie.read_bytes()).hexdigest()
    route = read_json(job/"director.json")
    ev = dict(mode="svg-motion", version=version, topic=topic, image_mode=cfg["engine"],
              settings=cfg, vector=read_json(folder/"vector.json"), agent=route,
              cli=state, cloud_services=[s["id"] for s in services(cfg)], direction=route["direction"],
              total_duration=state["film"]["duration"], total_frames=state["film"]["frames"],
              fps=state["film"]["fps"],
              video_sha256=sha)
    if movie.suffix == ".mp4":
        ev["mp4_sha256"] = sha
    write_json(folder/"evidence.json", ev)
    return movie, ev
