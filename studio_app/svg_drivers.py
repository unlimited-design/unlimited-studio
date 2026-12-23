"""Studio SVG layer and bone drivers, with explicit model routing."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from motion.settings import render_env
from .astra_route import post_studio_json, MODEL as TEXT, ENDPOINT as TEXT_ENDPOINT, KEY_ENV, PROVIDER
from .astra_route import VISION_MODEL as VISION, VISION_PROVIDER, VISION_KEY_ENV, VISION_ENDPOINT as ENDPOINT


def digest(data):
    return hashlib.sha256(data).hexdigest()


def request(stage, messages, *, max_tokens=None):
    model = {'vision': VISION, 'audit': VISION, 'director': TEXT}[stage]
    is_director = stage == 'director'
    endpoint = TEXT_ENDPOINT if is_director else ENDPOINT
    env_name = KEY_ENV if is_director else VISION_KEY_ENV
    provider = PROVIDER if is_director else VISION_PROVIDER
    token = os.environ.get(env_name, '')
    if not token or not re.fullmatch(r'[!-~]+', token) or '"' in token or chr(92) in token:
        raise RuntimeError(f'{provider} authentication unavailable. Stop the job.')
    if is_director:
        payload_dict = dict(
            model=model,
            messages=messages,
            stream=False,
            max_tokens=max_tokens or 21000,
            response_format={'type': 'json_object'},
            temperature=0.25,
        )
    else:
        payload_dict = dict(
            model=model,
            messages=messages,
            stream=False,
            enable_thinking=False,
            max_tokens=max_tokens or 2400,
        )
    body = json.dumps(payload_dict, ensure_ascii=False)
    # Keep credentials, prompts and media off the command line and disable redirects.
    payload = post_studio_json(body, token, 150)
    actual = payload.get('model')
    if not isinstance(actual, str) or not re.fullmatch(re.escape(model)+r'(?:-\d{4,8})?',actual,re.I):
        raise RuntimeError(f'{stage} did not return the requested model. No fallback.')
    choice = payload['choices'][0]
    if choice.get('finish_reason')!='stop':
        raise RuntimeError(f"{stage} response incomplete ({choice.get('finish_reason')}) model={actual} output_chars={len(choice['message'].get('content') or '')}")
    text = choice['message']['content'].strip()
    parsed = json.loads(re.sub(r'^' + chr(96)*3 + r'(?:json)?\s*|\s*' + chr(96)*3 + '$', '', text))
    if not isinstance(parsed,dict):
        raise ValueError('Expected one JSON object')
    return parsed, dict(stage=stage,provider=provider,requested=model,actual=actual,
                        request_sha256=digest(body.encode()),response_sha256=digest(text.encode()),
                        completion_tokens=(payload.get('usage') or {}).get('completion_tokens'))

from motion.svg_drivers import run_basic, bind_rig, render_bones, render_layers

def run_svg_layers(svg: bytes, dest: Path, *, prompt, kind, aspect, duration, background, audio,
                   director=None, analysis=None):
    """Direct existing vector layers with the pinned text model, then export locally."""
    from . import svg_motion_ai as motion
    from unlimited_motion.io import write_json

    if director is None and motion.MODEL != TEXT:
        raise ValueError("Unexpected SVG director")
    dispatch = motion.direct_svg_motion_with_gpt if director is None else director.direct_layers
    plan, route = dispatch(svg, prompt=prompt, duration=duration, aspect=aspect, bg_style=background,
                           kind=kind, analysis=analysis)
    expected = TEXT if director is None else director.MODEL
    pattern = re.escape(expected) + (r"(?:-\d{4,8})?" if director is None else "")
    if (not re.fullmatch(pattern, route["actual"])
            or route["requested"] != expected or not route["response_sha256"] or not route["request_sha256"]):
        raise ValueError("Missing SVG director evidence")
    return render_layers(svg, dest, plan, route, prompt=prompt, kind=kind, aspect=aspect,
                         duration=duration, background=background, audio=audio, analysis=analysis)


def run_svg_rig(svg, dest, *, prompt, kind, aspect, duration, background, audio,
                   director=None, analysis=None):
    """Local joint fitting and skinning, with model-directed bone tracks."""
    dest = Path(dest).resolve()
    rig, report = bind_rig(svg, dest, kind=kind, prompt=prompt)
    system = (
        "你是二维骨骼动画导演。根据用户的动作描述编排骨骼与镜头，仅返回 JSON 对象。"
        "score 是关键帧对象数组，每帧须有 t（秒）、x（逻辑舞台中心480）、camera（水平偏移）、"
        "zoom（倍率0.94到1.06）、lift（向上像素）、gesture（固定为0，该通道会额外触发整套抬臂预设，所有动作仅用显式骨骼轨道）。舞台960x540，角色高度270。"
        "bone_tracks 是骨名到 [[秒数,相对静止姿势旋转角度],...] 的映射，骨骼继承父级旋转，正值顺时针。"
        "至少一个关节有实际动作。所有轨道时间从0开始，严格递增，到指定秒数结束。"
        "避免穿模和大幅扭曲，包含准备、击点、停留与收回。人物脚底保持稳定。"
    )
    context = dict(prompt=prompt, duration=duration, aspect=aspect, kind=kind,
                   bones={k: {f: b[f] for f in ("parent", "start", "end")} for k, b in rig["bones"].items()})
    if analysis:
        context["recognition"] = analysis
    if director is None:
        data, route = request("director", [dict(role="system", content=system),
                                           dict(role="user", content=json.dumps(context, ensure_ascii=False))])
    else:
        data, route = director.direct_bones(context)
        if (route.get("requested") != director.MODEL or route.get("actual") != director.MODEL
                or not route.get("request_sha256") or not route.get("response_sha256")):
            raise ValueError("Missing bone director evidence")
    return render_bones(dest, data, route, report, rig, duration=duration, kind=kind, prompt=prompt,
                        aspect=aspect, background=background, audio=audio)


def run_svg_drivers(svg, dest, driver, progress, **options):
    action = options.pop("preset", None)
    if action is not None:
        if driver != "rig" or options.get("director") or options.get("analysis") is not None:
            raise ValueError("基础模式仅支持预设骨骼动作")
        progress("Unlimited Motion · 轮廓绑定与预设动作渲染")
        return run_basic(svg, dest, action=action,
                         **{k: options[k] for k in ("kind", "duration", "aspect", "background", "audio")})
    label = "本地 Qwen3-VL" if options.get("director") else "GPT-6.3"
    if driver == "gpt":
        progress(label + " 图层编排与渲染")
        return run_svg_layers(svg, dest, **options)
    if driver not in ("rig", "both") or options["kind"] == "multi-object":
        raise ValueError("不支持该动效驱动")
    progress("检查人物朝向、双脚定位并编排关节动作" if options["kind"] == "human" else "绑定骨骼点与编排关节动作")
    if driver == "rig":
        return run_svg_rig(svg, dest, **options)
    for name in ("rig", "layers"):
        (dest / name).mkdir()
    (dest / "rig" / "actor.svg").write_bytes(svg)
    right, rig_meta = run_svg_rig(svg, dest / "rig", **options)
    progress(f"生成 {label} 图层版")
    left, meta = run_svg_layers(svg, dest / "layers", **options)
    progress("合成双路对比")
    film = dest / left.name
    alpha = film.suffix == ".webm"
    decoder = ["-c:v", "libvpx-vp9"] if alpha else []
    encoder = (["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-crf", "24", "-b:v", "0"]
               if alpha else ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart"])
    subprocess.run(["ffmpeg", "-v", "error", *decoder, "-i", str(left), *decoder, "-i", str(right),
                    "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]", "-map", "[v]", "-map", "0:a?",
                    "-c:a", "copy", *encoder, str(film)], env=render_env(), check=True)
    return film, dict(layers=meta, rig=rig_meta, total_duration=meta["total_duration"],
                      total_frames=meta["total_frames"], fps=30, video_sha256=digest(film.read_bytes()))
