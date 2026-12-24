"""Confirmed, local vector presenters for regular multi-shot films."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from . import llm, paper_portrait


def settings(body):
    if not isinstance(body, dict):
        raise ValueError("讲解员设置无效")
    side = body.get("side", "left")
    size = body.get("size", 30)
    appear = body.get("appear", "all")
    if side not in ("left", "right") or type(size) is not int or not 20 <= size <= 38:
        raise ValueError("请设置讲解员的位置和大小（20–38%）")
    if appear not in ("all", "ends", "first"):
        raise ValueError("请选择讲解员出镜范围")
    flags = {k: body.get(k, True) for k in ("sync", "expressions")}
    if any(type(value) is not bool for value in flags.values()):
        raise ValueError("请检查口型和表情开关")
    return dict(side=side, size=size, appear=appear, **flags)


def checked(asset):
    if not isinstance(asset, dict):
        raise ValueError("讲解员画稿已丢失，请重新确认")
    profile = paper_portrait._validated(asset.get("profile"))
    sha = llm.sha256_text(paper_portrait.portrait_svg(profile))
    if sha != asset.get("sha"):
        raise ValueError("讲解员与已确认画稿不一致，请重新确认")
    return dict(profile=profile, sha=sha, **settings(asset))


def freeze(body):
    options = settings(body)
    return checked({**paper_portrait.confirmed_character(body), **options})


def load(folder: Path):
    try:
        asset = json.loads((folder / "presenter.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("讲解员画稿已丢失或损坏，请重新确认") from None
    return checked(asset)


def animate(character, timeline):
    from motion.speaker_rig import portrait_timeline_drive

    wav = Path(timeline["master_wav"])
    drive = portrait_timeline_drive(wav, timeline["shots"], timeline["total_duration"],
                                    fps=timeline["fps"]) if character["sync"] else []
    # Python rounds half frames to even, whereas the JS encoder rounds them up.
    if drive and len(drive) < int(timeline["total_duration"] * timeline["fps"] + .5):
        drive.append(dict(open=0, round=0, accent=0))
    timeline["presenter"] = dict(**character, drive=drive, audio_sha=llm.sha256_bytes(wav.read_bytes()),
                                 timing_sha=timing_key(timeline))


def timing_key(timeline):
    stamps = [(s["id"], s["narration"], s["start_s"], s["duration"], s["words"])
              for s in timeline["shots"]]
    return llm.sha256_text(json.dumps([timeline["fps"], stamps], sort_keys=True))


def retain_for_edit(src, dest, timeline, plan):
    """Bind a visual revision to the same master and recompute the rig locally."""
    character = load(src)
    host = timeline.get("presenter")
    if not host or checked(host) != character or host.get("timing_sha") != timing_key(timeline):
        raise ValueError("角色或口型时间轴不匹配，请重新生成")
    if ([(s["id"], s["narration"]) for s in timeline["shots"]] !=
            [(s["id"], s["narration"]) for s in plan["shots"]]):
        raise ValueError("旁白已变更，请重新生成配音")
    master = src / "audio" / "master.wav"
    if not master.is_file() or host["audio_sha"] != llm.sha256_bytes(master.read_bytes()):
        raise ValueError("原配音已变更或丢失，不能沿用旧口型")
    if src != dest:
        (dest / "audio").mkdir(exist_ok=True)
        shutil.copyfile(master, dest / "audio" / "master.wav")
        (dest / "presenter.json").write_text(json.dumps(character), encoding="utf-8")
    timeline["master_wav"] = str(dest / "audio" / "master.wav")
    animate(character, timeline)


def speech_cache(path, text, engine, voice, resume, synthesize):
    """Only reuse complete, byte-matched narration and its own word markers."""
    key = llm.sha256_text(json.dumps([text, engine, voice]))
    metadata = path.with_suffix(".speech.json")
    if resume and metadata.is_file() and path.is_file():
        try:
            saved = json.loads(metadata.read_text())
            info = saved["info"]
            if (saved["key"] == key and saved["wav"] == llm.sha256_bytes(path.read_bytes())
                    and saved["data"] == llm.sha256_text(json.dumps(info, sort_keys=True))):
                return info
        except (ValueError, KeyError, TypeError, OSError):
            pass
    info = synthesize(text, path, engine=engine, voice=voice)
    data = dict(key=key, wav=llm.sha256_bytes(path.read_bytes()), info=info,
                data=llm.sha256_text(json.dumps(info, sort_keys=True)))
    temp = metadata.with_suffix(".part")
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(metadata)
    return info
