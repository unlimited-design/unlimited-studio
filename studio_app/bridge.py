"""Freeze a completed generation into a standalone Studio project asset."""
import hashlib
import json
import shutil
import subprocess

from . import web
from .agent_workflow import version_dir
from motion.settings import render_env
from unlimited_motion.io import read_json
from unlimited_motion.score import Score
from unlimited_motion.workflow import fingerprint


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                   env=render_env(), check=True)


def probe(path):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        env=render_env()))


def _skill(folder, evidence, dest):
    version = evidence.get("version")
    if type(version) is not int or not 1 <= version <= 999999:
        raise ValueError("无效的 Skill 版本")
    job = version_dir(folder, version)
    for name in ("actor.svg", "rig.json", "take.json", "state.json", "matte.png"):
        source = job / name
        if source.resolve() != source:
            raise ValueError("版本目录不能使用链接")
        if name != "matte.png" or source.is_file():
            shutil.copyfile(source, dest / name)
    spec = read_json(dest / "take.json")
    state = read_json(dest / "state.json")
    if any(not layer["asset"].startswith("builtin:") for layer in spec["layers"]):
        raise ValueError("只接受内置场景图层")
    Score(spec)
    if (state.get("stage") != "complete" or state != evidence.get("cli")
            or fingerprint(dest) != state.get("film_inputs")):
        raise ValueError("动作文件和最终版本不一致，请重新检查并导出")
    return spec


def snapshot(run, dest):
    # Resolve IDs from completed outputs only. No client-supplied file paths.
    with web._MEDIA_LOCK:
        entry = next((r for r in web._scan_runs() if r["id"] == run), None)
        if not entry:
            raise ValueError("找不到已完成的成片")
        path = web.RUNS_ROOT / entry["mp4_url"].removeprefix("/generated/")
        evidence = path.parent / "evidence.json"
        if (path.resolve() != path or evidence.resolve() != evidence or not path.is_relative_to(web.RUNS_ROOT)
                or path.name not in {"film.mp4", "film.webm"}):
            raise ValueError("无效的成片路径")
        ev = read_json(evidence)
        raw = dest / path.name
        shutil.copyfile(path, raw)
        sha = digest(raw)
        cfg = ev.get("settings") or {}
        skill = cfg.get("planner") == "agent"
        expected = ev.get("video_sha256") if raw.suffix == ".webm" else ev.get("mp4_sha256")
        if (skill or expected) and sha != expected:
            raise ValueError("视频与导出记录不一致")
        take = _skill(path.parent, ev, dest) if skill else None
    movie = dest / "preview.mp4"
    if raw.suffix == ".webm":
        ffmpeg("-i", raw, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", movie)
        raw.unlink()
    else:
        raw.rename(movie)
    ffmpeg("-i", movie, "-frames:v", "1", "-vf", "scale=480:-2", dest / "poster.jpg")
    duration = float(probe(movie)["format"]["duration"])
    return dict(name=entry["title"][:80].strip() or "生成成片", take=take, duration=duration,
                media=not skill, kind=cfg["kind"] if skill else "video",
                source=dict(run=run, sha256=sha, version=ev.get("version")))


def retime(movie, stage, tempo):
    target = stage / "film.mp4"
    if tempo == 1:
        shutil.copyfile(movie, target)
        return
    args = ["-i", movie, "-vf", f"setpts=(PTS-STARTPTS)/{tempo}", "-r", "24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if any(s["codec_type"] == "audio" for s in probe(movie)["streams"]):
        args.extend(["-af", f"atempo={tempo}", "-c:a", "aac"])
    ffmpeg(*args, target)
