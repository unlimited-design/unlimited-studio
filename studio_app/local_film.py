"""Local rendering of cloud-planned photo and gait films. Generated strings stay data, never executable code."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
from motion.settings import render_env
import time

from PIL import Image, ImageOps

from . import llm, photo_storyboard, shot_revision
from .film_inputs import prepare_input
from .eye_focus import locate, wants_eye
from .tts import DEFAULT_TTS, TTS_ENGINES, synthesize_shot_audio, resolve_minimax_voice, concat_wavs


def _write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def _asset(path, topic):
    with Image.open(path) as src:
        oriented = ImageOps.exif_transpose(src)
        im = oriented.convert("RGB")
    w, h = im.size
    if min(w, h) < 33 or w*h > 48_000_000:
        raise ValueError("本地图片短边需至少 33 像素，总像素不超过 4800 万")
    focus = {"x": w/2, "y": h/2, "hx": w/2, "hy": h/2, "radius": min(w, h)/22, "method": "center"}
    if wants_eye(topic):
        focus = locate(im, topic)
        if not focus:
            raise ValueError("无法可靠定位眼睛和高光，已停止本地特写")
    grid = 31
    x = min(max(0, int(focus["hx"]) - grid//2), w-grid)
    y = min(max(0, int(focus["hy"]) - grid//2), h-grid)
    patch = im.crop((x, y, x+grid, y+grid))
    pixels = ["#%02x%02x%02x" % rgb for rgb in (patch.get_flattened_data() if hasattr(patch, "get_flattened_data") else patch.getdata())]
    # Source and CSS pixel coordinates must agree even for EXIF-rotated phone images.
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=97, subsampling=0)
    return {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
            "width": w, "height": h, "focus": focus, "patch": {"x": x, "y": y, "size": grid},
            "pixels": pixels}


def _speak(work, board, fps, voice, report, engine=DEFAULT_TTS):
    audio = work / "audio"
    audio.mkdir(exist_ok=True)
    tracks, shots = [], []
    clock = 0
    for index, scene in enumerate(board["shots"]):
        name = {"edge":"Edge-TTS", "minimax":"MiniMax"}[engine]
        report(34 + int(20*index/len(board["shots"])), f"{name}配音 · 第 {index+1} 镜")
        sid = f"s{index+1:02}"
        wav = audio / f"{sid}.wav"
        info = synthesize_shot_audio("".join(scene["lines"]), wav, engine=engine, voice=voice)
        tracks.append(wav)
        shots.append({"id": sid, "camera": scene["camera"], "title": scene["title"],
                      "narration": "".join(scene["lines"]), "start_s": round(clock, 4),
                      "duration": info["duration"], "cues": info["cues"], "voice": info["voice"], "tts": engine})
        clock += info["duration"]
    total = concat_wavs(tracks, audio / "master.wav")
    return {"title": board["title"], "shots": shots, "fps": fps, "total_duration": total,
            "total_frames": math.ceil(total * fps)}


def _check_film(path, timeline):
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], env=render_env(),
                           capture_output=True, check=True, timeout=30)
    streams = {s["codec_type"]: s for s in json.loads(probe.stdout)["streams"]}
    video, sound = streams["video"], streams["audio"]
    if (int(video["nb_frames"]) != timeline["total_frames"]
            or abs(float(video["duration"]) - float(sound["duration"])) > 1/timeline["fps"] + .05):
        raise RuntimeError("本地导出视频帧数或音视频时长异常")
    return {k: v["codec_name"] for k, v in streams.items()}


def generate(topic, out_mp4, *, image_path, fps, shot_count, voice, report, resume=False,
             image_mode="original", tts_engine=DEFAULT_TTS):
    if tts_engine not in TTS_ENGINES:
        raise ValueError("未知配音引擎")
    if not image_path or image_mode not in ("original", "auto_stride"):
        raise ValueError("原图运镜和自动步态需要参考图片")
    if not 12 <= fps <= 30 or (shot_count is not None and not 1 <= shot_count <= 6):
        raise ValueError("原图运镜和自动步态支持 12 至 30 fps、1 至 6 镜")
    out_mp4 = Path(out_mp4).resolve()
    work = out_mp4.parent
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    source = hashlib.sha256(image_path.read_bytes()).hexdigest()
    route = llm.current_route()
    spec = {"topic": topic, "input_sha256": source, "shot_count": shot_count, "model": route.model,
            "image_mode": image_mode, "tts": tts_engine}
    cache = work / "local-plan.json"
    saved = json.loads(cache.read_text(encoding="utf8")) if resume and cache.is_file() else {}
    reuse = saved.get("request") == spec
    if reuse:
        report(30, "恢复已完成的分镜和素材")
        board, receipt = saved["storyboard"], saved["receipt"]
        llm.check_model("photo_storyboard", receipt["actual_model"])
        tracks = saved["tracks"]
    else:
        tracks = prepare_input(image_path, topic, image_mode, work / "assets", report)
        report(8, f"{route.name} · 规划分镜")
        board, receipt = photo_storyboard.plan(topic, image_path, shot_count, stride=image_mode == "auto_stride")
        _write(cache, {"request": spec, "storyboard": board, "receipt": receipt,
                       "strategy": image_mode, "tracks": tracks})
    t1 = time.monotonic()
    asset = None if tracks.get("rig") else _asset(image_path, topic)
    if tts_engine == "minimax":
        voice = resolve_minimax_voice(topic, voice)
    timeline = _speak(work, board, fps, voice, report, tts_engine)
    _write(work / "timeline.json", timeline)
    t2 = time.monotonic()
    temp, codecs = _render(out_mp4, timeline, asset, tracks, report)
    t3 = time.monotonic()
    evidence = {"topic": topic, "mode": "photo",
                **receipt, "provider": route.id, "resumed_plan": reuse, "asset_calls": tracks.get("sources", []),
                "auto_stride": tracks.get("binding"), "input_sha256": source,
                "asset": {k: v for k, v in asset.items() if k != "src"} if asset else None,
                "image_mode": image_mode, "requested_image_mode": image_mode,
                "cloud_consent": True,
                "tts": tts_engine, "tts_engine": tts_engine, "voice": timeline["shots"][0]["voice"],
                "timing": "word",
                "fps": fps, "total_duration": timeline["total_duration"], "codecs": codecs,
                "total_frames": timeline["total_frames"], "mp4_sha256": hashlib.sha256(temp.read_bytes()).hexdigest(),
                "stage_seconds": {"plan": round(t1-t0, 2), "audio_assets": round(t2-t1, 2),
                                  "render": round(t3-t2, 2)}}
    temp.replace(out_mp4)
    _write(work / "evidence.json", evidence)
    report(100, "本地合成完成")
    return evidence


def _render(output, timeline, asset, tracks, report):
    from .pipeline import _run_node_json
    report(55, "本地合成 · 准备镜头")
    temp = output.with_suffix(".rendering.mp4")

    def on_progress(evt):
        report(55 + round(42*evt["frame"]/timeline["total_frames"]),
               f"本地合成 · {evt['frame']} / {timeline['total_frames']} 帧")

    _run_node_json("local_film.mjs", {"asset": asset, "timeline": timeline, "output": str(temp),
                   "motion": tracks if tracks.get("rig") else None,
                   "audio": str(output.parent / "audio/master.wav")}, timeout=600, on_progress=on_progress)
    return temp, _check_film(temp, timeline)


def revise(src, change, output, report):
    """Reuse the local camera plan, without another image upload or duplicate photo."""
    dest = output.parent
    saved = json.loads((src / "local-plan.json").read_text(encoding="utf-8"))
    timeline = json.loads((src / "timeline.json").read_text(encoding="utf-8"))
    ev = json.loads((src / "evidence.json").read_text(encoding="utf-8"))
    sid = change["shot_id"]
    shot_revision.check_shots(timeline, [sid])
    tracks = saved["tracks"]
    asset = None
    if not tracks.get("rig"):
        root = src.parent / saved.get("image_job", src.name)
        if root.resolve() != root or root.parent != src.parent or root.name in ("", ".", ".."):
            raise ValueError("无效的原图来源")
        image = next((f for f in root.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                      and f.is_file() and not f.is_symlink()
                      and hashlib.sha256(f.read_bytes()).hexdigest() == saved["request"]["input_sha256"]), None)
        if not image:
            raise ValueError("原图已变更或丢失，无法重新合成")
        saved["image_job"] = root.name
        asset = _asset(image, ev["topic"])
    shot_revision.copy_master(src, dest, timeline)
    report(22, "更新本镜台词和字幕")
    shot_revision.revise(timeline, None, change, dest)
    if change["edit_kind"] == "speech":
        index = next(i for i, s in enumerate(timeline["shots"]) if s["id"] == sid)
        saved["storyboard"]["shots"][index]["lines"] = [timeline["shots"][index]["narration"]]
    _write(dest / "local-plan.json", saved)
    _write(dest / "timeline.json", timeline)
    temp, codecs = _render(output, timeline, asset, tracks, report)
    ev.pop("stage_seconds", None)
    ev.update(edited_shots={sid: change["edit_kind"]}, total_duration=timeline["total_duration"],
              total_frames=timeline["total_frames"], codecs=codecs, source_dir=str(src),
              mp4_sha256=hashlib.sha256(temp.read_bytes()).hexdigest())
    temp.replace(output)
    _write(dest / "evidence.json", ev)
    return ev
