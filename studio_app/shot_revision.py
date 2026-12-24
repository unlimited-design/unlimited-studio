"""Replace dialogue or subtitles in one shot, keeping the source film immutable."""
from __future__ import annotations

import math
from pathlib import Path
import re
import shutil
import wave

from motion.speaker_rig import compute_speech_drive
from . import presenter, tts

VOICES = {
    "edge": {tts.EDGE_DEFAULT_VOICE: "晓伊", "zh-CN-XiaoxiaoNeural": "晓晓", "zh-CN-YunxiNeural": "云希"},
    "minimax": {tts.MINIMAX_DEFAULT_VOICE: "青涩青年", tts.MINIMAX_FEMALE_SWEET_VOICE: "甜美女声",
                tts.MINIMAX_FEMALE_MATURE_VOICE: "成熟女声"},
}


def validate(body):
    kind = body.get("edit_kind", "visual")
    if kind not in ("visual", "speech", "caption"):
        raise ValueError("请选择画面、台词配音或字幕")
    if kind == "visual":
        return kind
    if body.get("note") or body.get("l3_audit"):
        raise ValueError("画面精修和文字修改请分开提交")
    text = body.get("text")
    if not isinstance(text, str) or len(text) > 300:
        raise ValueError("本镜文本最多 300 字")
    if kind == "speech":
        if not text.strip():
            raise ValueError("请填写本镜台词")
        engine = body.get("tts")
        voice = body.get("voice")
        if engine not in tts.TTS_ENGINES or not isinstance(voice, str) or voice not in VOICES[engine]:
            raise ValueError("请重新选择配音引擎和音色")
    return kind


def check_shots(timeline, shot_ids):
    ids = [s.get("id") for s in timeline["shots"]]
    if (any(not isinstance(k, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", k) for k in ids)
            or len(set(ids)) != len(ids) or not set(shot_ids).issubset(ids)):
        raise ValueError("分镜编号无效或重复，请刷新作品库")


def _captions(shot, text):
    # A manual correction has no new word timestamps. Keep the original speech
    # window and distribute new clauses by length, even after a previous mute.
    if not text:
        return []
    words = shot.get("words") or shot.get("cues")
    start = words[0]["start"] if words else 0
    end = min(shot["duration"], words[-1]["end"] + .15) if words else shot["duration"]
    clauses = [v.strip() for v in re.split(r"(?<=[，。！？；,.!?;])|\n", text) if v.strip()]
    parts = [v[i:i+20] for v in clauses for i in range(0, len(v), 20)]
    unit = (end-start) / sum(map(len, parts))
    cues = []
    for part in parts:
        stop = start + unit * len(part)
        cues.append(dict(text=part, start=round(start, 4), end=round(stop, 4)))
        start = stop
    return cues


def _read_audio(path):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, tts.SAMPLE_RATE):
            raise ValueError("配音格式与时间轴不符")
        return source.readframes(source.getnframes())


def revise(timeline, plan, change, dest: Path):
    """Keep neighboring PCM samples byte-for-byte, including edits of prior edits."""
    kind = validate(change)
    shots = timeline["shots"]
    index = next(i for i, shot in enumerate(shots) if shot["id"] == change["shot_id"])
    shot = shots[index]
    text = change["text"].strip()
    if kind == "caption":
        shot["cues"] = _captions(shot, text)
        shot["caption"] = text
        return
    if kind != "speech":
        raise ValueError("无效的文字修改")
    rate = tts.SAMPLE_RATE
    master = dest / "audio/master.wav"
    old = _read_audio(master)
    left = round(rate * shot["start_s"])
    right = round(rate * shots[index+1]["start_s"]) if index+1 < len(shots) else len(old)//2
    if (abs(len(old)/2/rate - timeline["total_duration"]) > .001
            or not 0 <= left < right <= len(old)//2 or abs((right-left)/rate - shot["duration"]) > .001):
        raise ValueError("原配音与分镜时间不匹配")
    wav = master.parent / (shot["id"] + ".replacement.wav")
    info = tts.synthesize_shot_audio(text, wav, engine=change["tts"], voice=change["voice"])
    pcm = _read_audio(wav)
    length = len(pcm)//2
    if not length or not info["words"] or abs(length/rate-info["duration"]) > .001:
        raise ValueError("新配音时长或词时间戳无效")
    with wave.open(str(master), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(old[:left*2] + pcm + old[right*2:])
    delta = length - (right-left)
    shot.update(narration=text, words=info["words"], cues=info["cues"], duration=round(length/rate, 6),
                tts=change["tts"], voice=info["voice"])
    shot.pop("caption", None)
    for later in shots[index+1:]:
        later["start_s"] = round(later["start_s"] + delta/rate, 6)
    timeline["total_duration"] = round((len(old)//2 + delta)/rate, 6)
    if plan is None:
        timeline["total_frames"] = math.ceil(timeline["total_duration"] * timeline["fps"])
        return
    scene = next(s for s in plan["shots"] if s["id"] == shot["id"])
    scene["narration"] = text
    shot["anchors"] = tts.resolve_word_anchors(scene.get("anchor_words", []), shot["words"], shot["duration"])
    if shot.get("eye_view") == "pixels":
        from .eye_focus import pixel_cues
        shot["cues"] = pixel_cues(shot["cues"], shot["words"])
    if "presenter" in timeline:
        presenter.animate(presenter.load(dest), timeline)
    else:
        shot["speech_drive"] = compute_speech_drive(wav, shot["words"], shot["duration"], fps=timeline["fps"])
        if shot.get("actor_frames"):
            from motion.character_anim import ArticulatedSpeaker
            subject = timeline["assets"]["subject"]
            actor = ArticulatedSpeaker(Path(subject["path"]), face_rig=subject["face_rig"],
                                       theme=timeline["theme"], target_height=460)
            shot["actor_frames"] = actor.render_shot_frames(
                dest / "actor_frames" / shot["id"], duration=shot["duration"], fps=timeline["fps"],
                speech_drive=shot["speech_drive"], anchors=shot["anchors"], shot_index=index)


def copy_master(src, dest, timeline):
    source = src / "audio/master.wav"
    if not source.is_file():
        # Older visual edits referenced the original master from a sibling job.
        source = Path(timeline.get("master_wav", "")).resolve()
        if source.name != "master.wav" or source.parent.name != "audio" or source.parent.parent.parent != src.parent:
            raise ValueError("原配音缺失，请检查作品素材")
    if source.resolve() != source or not source.is_file():
        raise ValueError("找不到原配音文件")
    target = dest / "audio/master.wav"
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(source, target)
    timeline["master_wav"] = str(target)
