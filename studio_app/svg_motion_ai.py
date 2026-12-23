"""Studio-only service calls. Layout, curves and local rendering live in Motion."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from xml.etree import ElementTree as ET

from PIL import Image

from unlimited_motion.io import raster, write_json

from .astra_route import post_studio_json, MODEL, PROVIDER, KEY_ENV

from motion.svg_motion_ai import (
    ASPECT_SIZES, _digest, _parse_viewbox, _detect_object_tiles, summarize_svg_for_director,
    _eval_track, validate_motion_plan, stitch_tiles, classify_svg_parts, isolated_object_svg,
    _namespace_and_extract_tile_svg, render_svg_motion_video, _attach_animal_details,
)
from motion.sheet_masks import automatic_guides, split_sheet

def local_guides(path, report):
    folder = path.parent
    guide = folder / "seams.json"
    if (folder / "await-seams").exists():
        report("等待本任务的本地分隔线")
        for _ in range(900):
            if guide.exists():
                break
            time.sleep(1)
        else:
            raise ValueError("等待分隔线超时")
    if guide.exists():
        return json.loads(guide.read_text())
DEFAULT_MOTION_PROMPT = "自然眨眼两次，轻快地歪头微笑，头发微微随动，双手轻柔摆动并伴随细腻光点"

SYSTEM_PROMPT = """你是顶级 2D 原生 SVG 角色动效导演（Hierarchical Native SVG Motion Choreographer）。
底层引擎已经把 SVG 角色的各个图层自动装配成**严格父子联动的层级部件**（保证五官绝不脱离脸部、后发绝不穿帮、手绝不脱离衣袖、双腿稳稳踩地不僵硬摆动）。

你会收到：
1. 一个 SVG 角色的结构摘要：viewBox、主色调、以及当前角色实际可用的层级部件列表 `available_parts`（例如 `upper_body`、`head`、`eyes_blink`、`hair_back`、`arm_near`、`arm_far`、`arm_left`、`arm_right`）；
2. 用户的中文或英文动效要求。

请只输出一个合法 JSON 对象（不要 markdown 代码块，不要解释文字），结构如下：
{
  "title": "简短中文动效标题",
  "mood": "joyful | calm | energetic | dreamy | cool",
  "background": {
    "top": "#hex 顶部渐变色（bg_style=studio 用温暖奶油/柔光浅色，dark 用深邃夜色，transparent 可任意）",
    "bottom": "#hex 底部渐变色",
    "accent": "#hex 柔光光晕色"
  },
  "camera": {
    "zoom": [[0.0, 1.0], [0.5, 1.04], [1.0, 1.0]],
    "pan_x": [[0.0, 0.0], [1.0, 0.0]],
    "pan_y": [[0.0, 0.0], [1.0, 0.0]],
    "tilt_deg": [[0.0, 0.0], [1.0, 0.0]]
  },
  "actor": {
    "pivot": [0.5, 0.96],
    "translate_x": [[0.0, 0.0], [1.0, 0.0]],
    "translate_y": [[0.0, 0.0], [0.42, 0.0], [0.52, -0.07], [0.64, 0.0], [1.0, 0.0]],
    "scale_x": [[0.0, 1.0], [1.0, 1.0]],
    "scale_y": [[0.0, 1.0], [1.0, 1.0]],
    "rotate_deg": [[0.0, 0.0], [1.0, 0.0]],
    "breathe_amp": 0.0,
    "breathe_hz": 0.5,
    "sway_deg": 0.0,
    "sway_hz": 0.4
  },
  "part_motions": {
    "upper_body": {
      "rotate_deg": [[0.0, 0.0], [0.25, -2.5], [0.65, 2.5], [1.0, 0.0]],
      "translate_y": [[0.0, 0.0], [0.25, -3.0], [0.5, 0.0], [0.75, -3.0], [1.0, 0.0]]
    },
    "head": {
      "rotate_deg": [[0.0, 0.0], [0.22, -6.0], [0.52, 5.5], [0.80, -3.0], [1.0, 0.0]],
      "translate_y": [[0.0, 0.0], [0.5, -2.0], [1.0, 0.0]]
    },
    "eyes_blink": {
      "scale_y": [[0.0, 1.0], [0.24, 1.0], [0.27, 0.07], [0.30, 1.0], [0.72, 1.0], [0.75, 0.07], [0.78, 1.0], [1.0, 1.0]]
    },
    "hair_back": {
      "rotate_deg": [[0.0, 0.0], [0.28, 4.0], [0.58, -3.8], [0.85, 2.2], [1.0, 0.0]]
    }
  },
  "ground_shadow": {
    "enabled": true,
    "color": "#262320",
    "opacity": 0.18
  },
  "fx": [
    {
      "type": "sparkles | stars | hearts | confetti | rings | floating_dots | halo",
      "count": 8,
      "colors": ["#fbbf24", "#f472b6", "#38bdf8"],
      "start_frac": 0.05,
      "end_frac": 0.95,
      "speed": 1.0,
      "size": 1.0
    }
  ]
}

关键动画审美与硬约束（务必严格遵守）：
1. **舒展自然、禁止高频抽搐**：5 秒视频内只设计 **2~3 个清晰优雅的表演节拍**（每个动作起落间隔至少 `0.12~0.25` 归一化时间，即 0.6~1.2 秒），**严禁**每隔 0.04 就上下抖动或机械高频往复！
2. **禁止整体果冻变形**：`actor.scale_x`、`actor.scale_y` 保持 `1.0`，`actor.breathe_amp` 为 `0.0`。如需轻跳，用 `actor.translate_y` 做 1~2 次干净利落的抛物线起落（峰值 `-0.06` ~ `-0.11`），不要把角色推到画外。
3. **只编排 `available_parts` 中实际存在的部件**：
   - `upper_body`：驱动躯干+头部+手臂整体微幅呼吸与摇摆（`rotate_deg` 建议 ±2°~±4°，`translate_y` 建议 -4~+2 viewBox 像素）。
   - `head`：相对躯干的独立歪头/点头（`rotate_deg` 建议 ±4°~±8°），引擎会自动锁死脸/五官/耳/前发/后发绝不错位。
   - `eyes_blink`：仅填写 `scale_y`（`1.0 -> 0.07 -> 1.0`），5 秒内自然眨眼 2 次即可。
   - `hair_back`：相对头部的滞后飘动（比 `head` 晚 0.05~0.08，方向相反，幅度 ±2.5°~±5°），营造柔和二次运动。
   - `arm_near` / `arm_far` / `arm_left` / `arm_right`（若存在）：围绕肩关节轻柔摆臂或招手（`rotate_deg` 建议 ±6°~±14°）。
4. 所有关键帧时间 `0.0~1.0` 单调递增，首尾平滑归零形成自然循环。
5. `fx` 最多 2 组、数量克制（6~10 个），点缀氛围即可，绝不遮挡脸部。"""

def direct_svg_motion_with_gpt(
    svg_bytes: bytes,
    prompt: str,
    *,
    duration: float = 5.0,
    aspect: str = "9:16",
    bg_style: str = "studio",
    analysis: dict | None = None,
    kind: str = "human",
) -> tuple[dict, dict]:
    """Call openai/gpt-6.3-astra via the configured provider to choreograph native SVG Motion."""
    kind_norm = str(kind or "").strip().lower()
    if kind_norm == "object":
        return direct_object_motion_with_gpt(
            svg_bytes,
            prompt,
            duration=duration,
            aspect=aspect,
            bg_style=bg_style,
            analysis=analysis,
        )
    if kind_norm == "multi-object":
        return direct_multi_object_motion_with_gpt(
            svg_bytes,
            prompt,
            duration=duration,
            aspect=aspect,
            bg_style=bg_style,
            analysis=analysis,
        )

    token = os.environ.get(KEY_ENV, "").strip()
    if not token or not re.fullmatch(r"[!-~]+", token) or '"' in token or "\\" in token:
        raise RuntimeError(f"缺少有效的 {KEY_ENV}，无法调用 GPT-6.3 编排 SVG 动效。")

    summary = summarize_svg_for_director(svg_bytes, analysis=analysis)
    director_summary = {
        "viewBox": summary["viewBox"],
        "aspect": summary["aspect"],
        "path_count": summary["path_count"],
        "palette": summary["palette"],
        "available_parts": summary.get("available_parts") or [],
    }
    w, h = ASPECT_SIZES.get(aspect, (540, 960))
    user_payload = {
        "recognition": analysis,
        "motion_prompt": (prompt or "").strip() or DEFAULT_MOTION_PROMPT,
        "kind": kind,
        "duration_sec": round(float(duration), 2),
        "canvas": {"width": w, "height": h, "aspect": aspect},
        "bg_style": bg_style,
        "svg_summary": director_summary,
    }
    body_dict = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "stream": False,
        "max_tokens": 16000,
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    body_str = json.dumps(body_dict, ensure_ascii=False)
    t0 = time.perf_counter()
    payload = post_studio_json(body_str, token, 120)
    elapsed = round(time.perf_counter() - t0, 3)
    actual = payload.get("model")
    if not isinstance(actual, str) or not re.fullmatch(re.escape(MODEL) + r"(?:-\d{4,8})?", actual, re.I):
        raise RuntimeError(f"返回模型不符（期望 {MODEL}，实际 {actual}），已停止。")

    choice = payload["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise RuntimeError(f"GPT-6.3 输出未完整结束 ({choice.get('finish_reason')})")

    raw_text = (choice["message"].get("content") or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text)
    parsed = json.loads(cleaned)
    plan = validate_motion_plan(parsed, bg_style=bg_style, svg_summary=summary)
    plan["planner"] = actual
    plan["motion_prompt"] = user_payload["motion_prompt"]

    route = {
        "stage": "svg-motion-director",
        "provider": PROVIDER, "requested": MODEL,
        "actual": actual,
        "elapsed_seconds": elapsed,
        "request_sha256": _digest(body_str.encode("utf-8")),
        "response_sha256": _digest(raw_text.encode("utf-8")),
        "completion_tokens": (payload.get("usage") or {}).get("completion_tokens"),
    }
    return plan, route


DEFAULT_OBJECT_MOTION_PROMPT = "物品优雅悬浮并伴随轻柔呼吸微动与轻微左右摇摆，镜头缓慢推近，周围散发柔和光环与闪烁星光"

OBJECT_SVG_SYSTEM_PROMPT = """你是顶级矢量插画与图标设计师（SVG Craft Artist）。
根据用户的中文或英文物品描述，直接输出一个精致、干净、层次分明的原生 SVG 对象（透明背景，绝不画整画布底色矩形）。

硬性要求：
1. 只输出纯 JSON 对象：{"title": "简短中文物品名", "svg": "<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 512 512\\" width=\\"512\\" height=\\"512\\">...</svg>"}。
2. SVG 必须使用 viewBox="0 0 512 512"，主体居中、四周留白约 12%，背景完全透明（禁止全画布 <rect> 背景）。
3. 必须使用丰富的 <defs> 线性/径向渐变、柔和阴影和高光细节（15 到 45 个干净矢量图形：path / circle / ellipse / rect / polygon），轮廓圆润高级，有真实立体质感与视觉焦点。
4. 严禁外部链接、严禁 <image>、严禁 <script>、严禁 <foreignObject>、严禁中文 <text>（纯视觉物体图形）。
5. 确保 XML 语法 100% 合法，所有属性引号闭合，所有 url(#id) 均在 <defs> 中定义。"""

OBJECT_MOTION_SYSTEM_PROMPT = """你是顶级产品与物品 2D 矢量动效导演（Object SVG Motion Choreographer）。
你会收到一个透明底 SVG 物品的结构摘要（viewBox、主色调、画布尺寸、时长、背景风格）和用户的动效要求。
请围绕「物品/产品展示」的审美（而非人物走路），只输出一个合法 JSON 对象（不要 markdown 代码块），结构与标准 SVG Motion 协议完全一致：
{
  "title": "简短中文动效标题",
  "mood": "calm | joyful | energetic | dreamy | cool",
  "background": {"top": "#hex", "bottom": "#hex", "accent": "#hex"},
  "camera": {
    "zoom": [[0.0, 0.96], [0.5, 1.06], [1.0, 0.96]],
    "pan_x": [[0.0, 0.0], [1.0, 0.0]],
    "pan_y": [[0.0, 0.0], [1.0, 0.0]],
    "tilt_deg": [[0.0, 0.0], [1.0, 0.0]]
  },
  "actor": {
    "pivot": [0.5, 0.55],
    "translate_x": [[0.0, 0.0], [1.0, 0.0]],
    "translate_y": [[0.0, 0.0], [0.25, -0.08], [0.5, 0.0], [0.75, -0.08], [1.0, 0.0]],
    "scale_x": [[0.0, 1.0], [0.25, 1.03], [0.5, 0.98], [0.75, 1.03], [1.0, 1.0]],
    "scale_y": [[0.0, 1.0], [0.25, 0.98], [0.5, 1.03], [0.75, 0.98], [1.0, 1.0]],
    "rotate_deg": [[0.0, 0.0], [0.25, -5.0], [0.75, 5.0], [1.0, 0.0]],
    "breathe_amp": 0.014,
    "breathe_hz": 0.5,
    "sway_deg": 2.2,
    "sway_hz": 0.4
  },
  "ground_shadow": {"enabled": true, "color": "#1e2230", "opacity": 0.22},
  "fx": [
    {"type": "halo | rings | sparkles | stars | floating_dots | confetti | hearts", "count": 10, "colors": ["#fbbf24", "#38bdf8"], "start_frac": 0.0, "end_frac": 1.0, "speed": 0.9, "size": 1.0}
  ]
}
关键约束：
- 物品悬浮/摇摆时 pivot 放在 [0.5, 0.55]~[0.5, 0.85]；落地弹跳时 pivot 放在 [0.5, 0.95]。
- 所有关键帧时间 0.0~1.0 单调递增，首尾平滑循环。
- bg_style=dark 时用高级深色渐变（如 #0f172a -> #1e1b4b），studio 用干净奶油/浅灰棚拍光（如 #f8f6f2 -> #eae5dd）。
- fx 最多 3 组，突出物品高级感与主体氛围。"""


IMAGE_TO_SVG_SYSTEM_PROMPT = """你是顶级 2D 矢量插画师与角色动画分件专家（Image-to-SVG Vectorizer）。
你会收到一张输入图片（人物、动物或器物），请高保真地将画面主体重绘为一个精致、干净、层次分明的原生 SVG 矢量图（透明背景，绝不画整画布底色矩形）。

硬性要求：
1. 只输出纯 JSON 对象：{"title": "简短中文名称", "svg": "<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 512 512\\" width=\\"512\\" height=\\"512\\">...</svg>"}。
2. 高度还原输入图片的主体轮廓、姿态朝向、比例、配色、光影渐变、发型、五官表情与服装/纹理细节；背景完全透明（禁止全画布 <rect> 背景）。
3. 必须按动画友好语义将图形分组到顶层 `<g id="...">`（按从后到前的正确遮挡顺序排列）：
   - 人物（kind=human）优先使用标准分件 ID：`back-hair`、`legs`、`shoes`、`torso`、`left-arm`、`right-arm`、`face`、`ears`、`eyebrows`、`eyes`、`mouth`、`front-hair`（若为侧面则用 `far-arm`/`near-arm` 替代左右臂；确保 `eyes` 独立成组且不被 `front-hair` 遮住）。
   - 动物（kind=animal）使用语义 ID：`tail`、`legs`、`body`、`head`、`ears`、`eyes`、`mouth`。
   - 器物（kind=object）使用语义 ID：如 `body`、`handle`、`rim`、`details`、`highlight`。
   - 多物品场景（kind=multi-object）：**务必把画面中的每一个独立物品/元素分别放进各自的顶层 `<g id="obj-...">`**（如 `obj-cup`、`obj-lamp`、`obj-plant`、`obj-book`、`obj-cloud`、`obj-sun`），按从后到前的正确遮挡顺序排列；若有桌面/底座/地面元素请单独放进 `<g id="bg-surface">`。被前方物体轻微遮挡的后方物体请补全完整轮廓，避免移动时出现缺口。
4. 禁止任何 `<g>` 或 `<path>` 的 `id` 与 `<defs>` 里的 gradient/clipPath `id` 同名（`<defs>` 的 gradient ID 请统一加 `grad-` 前缀）。
5. 使用 25~90 个干净平滑的矢量图形（path / circle / ellipse / rect / polygon），善用 `<defs>` 线性/径向渐变和柔和描边提升精致度。
6. 严禁外部链接、严禁 `<image>`、严禁 `<script>`、严禁 `<foreignObject>`，确保 XML 语法 100% 合法。"""


def image_to_svg_with_gpt(
    image_path: Path,
    *,
    kind: str = "human",
) -> tuple[bytes, dict, dict]:
    """Convert an uploaded image into a cleanly layered native SVG using openai/gpt-6.3-astra."""
    import base64
    import io

    token = os.environ.get(KEY_ENV, "").strip()
    if not token or not re.fullmatch(r"[!-~]+", token) or '"' in token or "\\" in token:
        raise RuntimeError(f"缺少有效的 {KEY_ENV}，无法调用 GPT-6.3 看图转 SVG。")

    with Image.open(image_path) as im:
        img = im.convert("RGBA")
        max_side = 768
        if max(img.size) > max_side:
            scale = max_side / max(img.size)
            img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.LANCZOS)
        # Composite onto white for clean vision reading if transparent
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        rgb = bg.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    kind_norm = str(kind or "human").strip().lower()
    user_text = (
        f"请将这张图片中的主体（类型：{kind_norm}）高保真转换为干净分层的 512×512 透明底 SVG 矢量图。"
        "保留原图的比例、配色、姿态和五官/外观特征，按系统提示的语义 `<g id=...>` 分好图层，仅返回 JSON。"
    )
    if kind_norm == "multi-object":
        user_text += "使用统一画布，保留全部物品及相对位置。每件物品的配饰与主体放在同一个完整组内，不得横切。复杂场景可突破90个图形上限，用 defs 与 use 复用局部细节，确保完整闭合。"
    timeout = 900 if kind_norm == "multi-object" else 240
    body_dict = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": IMAGE_TO_SVG_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ],
            },
        ],
        "stream": False,
        "max_tokens": 40000 if kind_norm == "multi-object" else 16000,
        "response_format": {"type": "json_object"},
        "temperature": 0.25,
    }
    body_str = json.dumps(body_dict, ensure_ascii=False)
    t0 = time.perf_counter()
    payload = post_studio_json(body_str, token, timeout)
    elapsed = round(time.perf_counter() - t0, 3)
    actual = payload.get("model")
    if not isinstance(actual, str) or not re.fullmatch(re.escape(MODEL) + r"(?:-\d{4,8})?", actual, re.I):
        raise RuntimeError(f"返回模型不符（期望 {MODEL}，实际 {actual}），已停止。")
    choice = payload["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise RuntimeError(f"GPT-6.3 看图转 SVG 输出未完整结束 ({choice.get('finish_reason')})")

    raw_text = (choice["message"].get("content") or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text)
    parsed = json.loads(cleaned)
    svg_str = str(parsed.get("svg") or "").strip()
    if "<svg" not in svg_str.lower() or "</svg>" not in svg_str.lower():
        raise ValueError("GPT-6.3 未返回有效的 <svg> 文档")
    if re.search(r"<(?:script|foreignObject|image)\b", svg_str, re.I):
        raise ValueError("生成的 SVG 包含不允许的标签")
    non_ns_svg = re.sub(r'xmlns(?::\w+)?="https?://www\.w3\.org/[^"]*"', "", svg_str, flags=re.I)
    if re.search(r"https?://", non_ns_svg, re.I):
        raise ValueError("生成的 SVG 包含不允许的外链")

    svg_bytes = svg_str.encode("utf-8")
    ET.fromstring(svg_bytes)
    try:
        from motion.svg_cleanup import _deduplicate_svg_paint_ids, _strip_backdrop_and_tighten_viewbox
        svg_bytes = _deduplicate_svg_paint_ids(svg_bytes)
        svg_bytes, strip_info = _strip_backdrop_and_tighten_viewbox(svg_bytes)
    except Exception:
        strip_info = {"removed_backdrop_elements": 0}
    probe = raster(svg_bytes, 256, 256)
    if probe.getchannel("A").getbbox() is None:
        raise ValueError("GPT-6.3 看图生成的 SVG 渲染为空白")

    meta = {
        "backend": PROVIDER.lower(),
        "model": actual,
        "source": "gpt-6.3-image-to-svg",
        "title": str(parsed.get("title") or "").strip(),
        "inference_seconds": elapsed,
        "svg_sha256": _digest(svg_bytes),
        "removed_backdrop_elements": strip_info.get("removed_backdrop_elements", 0),
    }
    route = {
        "stage": "image-to-svg",
        "provider": PROVIDER, "requested": MODEL,
        "actual": actual,
        "elapsed_seconds": elapsed,
        "request_sha256": _digest(body_str.encode("utf-8")),
        "response_sha256": _digest(raw_text.encode("utf-8")),
        "completion_tokens": (payload.get("usage") or {}).get("completion_tokens"),
    }
    return svg_bytes, meta, route

_tile_lock = threading.Lock()
_next_tile_start = 0.0


def _trace_qianfan_tile(trace, path, cfg):
    """Space starts across Studio jobs and share one cooldown after RPM errors."""
    global _next_tile_start
    interval = 60 / max(1, int(os.getenv("UM_QIANFAN_TILE_RPM", "4")))
    for attempt in range(3):
        while True:
            with _tile_lock:
                now = time.monotonic()
                delay = _next_tile_start - now
                if delay <= 0:
                    _next_tile_start = now + interval
                    break
            time.sleep(delay)
        try:
            return trace(path, cfg)
        except RuntimeError as exc:
            if "HTTP 429" not in str(exc) or "rpm_rate_limit_exceeded" not in str(exc):
                raise
            with _tile_lock:
                _next_tile_start = max(_next_tile_start, time.monotonic() + 60)
            if attempt == 2:
                raise


def image_to_svg_tiled(
    image_path: Path,
    *,
    engine: str = "qianfan",
    kind: str = "multi-object",
    max_tiles: int = 4,
    per_object: bool = False,
    progress=None,
) -> tuple[bytes, dict]:
    """Vectorize crops and stitch them in source coordinates. Studio requires isolated objects."""
    from . import api as um_api
    if engine not in ("qianfan", "mlx-q8", "gpt-6.3"):
        raise ValueError("未知 SVG 转换引擎")

    t0 = time.perf_counter()
    (W, H), tiles = _detect_object_tiles(image_path, max_tiles=max_tiles, isolated=per_object)
    report = progress or (lambda _: None)
    labels = None
    guides = None
    segmentation = "components"
    if per_object and len(tiles) < 2:

        guides = local_guides(image_path, report)
        segmentation = "guided-seams" if guides else "automatic-seams"

    with Image.open(image_path) as im:
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        rgb = bg.convert("RGB")

        if segmentation == "automatic-seams":
            report("自动识别粘连物品的行列与轮廓")
            guides = automatic_guides(rgb, max_tiles)
            if guides is None:
                raise ValueError("未能可靠分离多个物品，已停止整图转换。请将物品分开或导入分层 SVG。")
            write_json(image_path.parent / "automatic-seams.json", guides)
        if guides is not None:
            tiles, labels = split_sheet(rgb, guides, max_tiles)
            labels.save(image_path.parent / "regions.png")
        if per_object:
            report(f"已分离 {len(tiles)} 个物品，开始逐个转换 SVG")
        with tempfile.TemporaryDirectory() as scratch:
            tile_paths: list[tuple[int, tuple[int, int, int, int, str], Path]] = []
            for idx, box in enumerate(tiles):
                x0, y0, x1, y1, label = box
                crop = rgb.crop((x0, y0, x1, y1))
                if labels is not None:
                    outside = labels.crop(box[:4]).point(lambda v: 0 if v == idx+1 else 255)
                    crop.paste("white", mask=outside)
                tp = Path(scratch) / f"tile-{idx}.png"
                crop.save(tp, "PNG")
                tile_paths.append((idx, box, tp))

            local_receipts = []

            def _trace_one(item):
                idx, box, tp = item
                if per_object:
                    report(f"转换 SVG · 物品 {idx + 1}/{len(tiles)}")
                if engine == "mlx-q8":
                    from .backend import trace
                    raw_svg, receipt = trace(tp, engine)
                    local_receipts.append(dict(tile=idx, **receipt))
                elif engine == "gpt-6.3":
                    raw_svg, _, _ = image_to_svg_with_gpt(tp, kind="object" if per_object else kind)
                else:
                    cfg = um_api.Config.for_qianfan()
                    try:
                        raw_svg = _trace_qianfan_tile(um_api.trace, tp, cfg)
                    except ValueError as exc:
                        if not per_object or "complete self-contained SVG" not in str(exc):
                            raise
                        report(f"物品 {idx + 1}/{len(tiles)} 返回不完整，仅重试该物品")
                        with Image.open(tp) as image:
                            side = max(1, min(768, max(image.size) // 2))
                            image.thumbnail((side, side), Image.Resampling.LANCZOS)
                            retry = tp.with_suffix(".retry.png")
                            image.save(retry)
                        try:
                            raw_svg = _trace_qianfan_tile(um_api.trace, retry, cfg)
                        except ValueError as err:
                            raise ValueError(f"物品 {idx + 1}/{len(tiles)} 重试失败：{err}") from err
                if labels is not None:
                    (image_path.parent / f"item-{idx+1:02}.svg").write_bytes(raw_svg)
                return idx, box, raw_svg

            if per_object:
                results = [_trace_one(item) for item in tile_paths]
            else:
                with ThreadPoolExecutor(max_workers=min(4, len(tile_paths))) as pool:
                    results = list(pool.map(_trace_one, tile_paths))

    composite = stitch_tiles(results, W, H, per_object)
    elapsed = round(time.perf_counter() - t0, 3)
    meta = {
        "backend": PROVIDER.lower() if engine == "gpt-6.3" else engine,
        "model": MODEL if engine == "gpt-6.3" else um_api.QIANFAN_MODEL,
        "source": f"tiled-{engine}-svg",
        "tiles": len(tiles),
        "segmentation": segmentation,
        "boxes": tiles,
        "inference_seconds": elapsed,
        "svg_sha256": _digest(composite),
    }
    if engine == "mlx-q8":
        from motion.metal import REPO
        meta.update(model=REPO, receipts=sorted(local_receipts, key=lambda r: r["tile"]))
    return composite, meta

DEFAULT_MULTI_OBJECT_MOTION_PROMPT = "画面中的每个物品按错落节奏依次灵动起来：站立物品轻快弹跳或摇摆，悬浮元素柔和漂浮旋转，镜头微幅推近并伴随细腻星光。确保浅肤色与背景有明显对比，避免脸部和背景融为一体。需要在小屏幕也能辨认各个玩偶各自的动作，避免整组平移。"

MULTI_OBJECT_MOTION_SYSTEM_PROMPT = """你是顶级 2D 多物品原生 SVG 场景动效导演（Multi-Object SVG Scene Choreographer）。
你会收到一个包含多个独立物品 `<g id="...">` 图层的 SVG 场景摘要（viewBox、主色调、以及每个物品的 `id`、包围盒 `bbox: [x0, y0, x1, y1]` 和中心 `center: [cx, cy]`）和用户的动效要求。

请只输出一个合法 JSON 对象（不要 markdown 代码块，不要解释文字），结构如下：
{
  "title": "简短中文动效标题",
  "mood": "joyful | calm | energetic | dreamy | cool",
  "background": {"top": "#hex", "bottom": "#hex", "accent": "#hex"},
  "camera": {
    "zoom": [[0.0, 1.0], [0.5, 1.04], [1.0, 1.0]],
    "pan_x": [[0.0, 0.0], [1.0, 0.0]],
    "pan_y": [[0.0, 0.0], [1.0, 0.0]],
    "tilt_deg": [[0.0, 0.0], [1.0, 0.0]]
  },
  "actor": {
    "pivot": [0.5, 0.92],
    "translate_x": [[0.0, 0.0], [1.0, 0.0]],
    "translate_y": [[0.0, 0.0], [1.0, 0.0]],
    "scale_x": [[0.0, 1.0], [1.0, 1.0]],
    "scale_y": [[0.0, 1.0], [1.0, 1.0]],
    "rotate_deg": [[0.0, 0.0], [1.0, 0.0]],
    "breathe_amp": 0.0,
    "breathe_hz": 0.5,
    "sway_deg": 0.0,
    "sway_hz": 0.4
  },
  "layer_motions": [
    {
      "id": "obj-cup",
      "pivot": [180.0, 360.0],
      "translate_y": [[0.0, 0.0], [0.18, 0.0], [0.28, -22.0], [0.40, 0.0], [1.0, 0.0]],
      "rotate_deg": [[0.0, 0.0], [0.24, -6.0], [0.36, 4.0], [0.46, 0.0], [1.0, 0.0]],
      "scale_x": [[0.0, 1.0], [0.18, 1.06], [0.28, 0.96], [0.40, 1.05], [0.48, 1.0], [1.0, 1.0]],
      "scale_y": [[0.0, 1.0], [0.18, 0.94], [0.28, 1.05], [0.40, 0.95], [0.48, 1.0], [1.0, 1.0]]
    }
  ],
  "ground_shadow": {"enabled": true, "color": "#262320", "opacity": 0.14},
  "fx": [
    {"type": "sparkles | stars | floating_dots | halo | rings | hearts | confetti", "count": 8, "colors": ["#fbbf24", "#38bdf8"], "start_frac": 0.05, "end_frac": 0.95, "speed": 0.9, "size": 0.9}
  ]
}

关键编排原则（务必严格遵守）：
1. **保持整图 `actor` 静止**（`translate=0, scale=1, rotate=0`），把全部表演放在 `layer_motions` 里，让每个物品拥有自己独立的生命力！
2. **错落节奏（Staggered Timing）**：不要让所有物品同时做完全一样的动作！给不同物品安排错开的起跳/摇摆/悬浮节拍（例如物品 A 在 0.15~0.45 弹跳，物品 B 在 0.35~0.70 摇摆，物品 C 全程轻柔漂浮）。
3. **枢轴 `pivot` 必须符合物理重心**：
   - 摆放在桌面/地面的物体（杯子、台灯、盆栽、书本等）用底边中心 `[cx, y1]` 作为 `pivot`，这样弹跳和左右摇摆稳稳踩在支撑面上；
   - 空中/悬浮元素（云朵、太阳、热气、星星、图标等）用中心 `[cx, cy]` 作为 `pivot`。
   - 桌面/地面支撑层（如 `bg-surface`、`table`、`desk`、`floor`）保持静止，不要放进 `layer_motions`。
4. **动作克制自然、首尾平滑循环**：每个 `id` 必须严格来自输入 `layers` 列表；`translate_x/y` 单位为 viewBox 像素，幅度自然不飞出画外；所有关键帧时间 0.0~1.0 单调递增，首尾平滑归零。
5. `fx` 最多 2 组，点缀氛围即可。"""


def direct_multi_object_motion_with_gpt(
    svg_bytes: bytes,
    prompt: str,
    *,
    duration: float = 5.0,
    aspect: str = "9:16",
    bg_style: str = "studio",
    analysis: dict | None = None,
) -> tuple[dict, dict]:
    """Call openai/gpt-6.3-astra to choreograph independent per-object SVG layer motion."""
    token = os.environ.get(KEY_ENV, "").strip()
    if not token or not re.fullmatch(r"[!-~]+", token) or '"' in token or "\\" in token:
        raise RuntimeError(f"缺少有效的 {KEY_ENV}，无法调用 GPT-6.3 编排多物品动效。")

    summary = summarize_svg_for_director(svg_bytes, analysis=analysis)
    w, h = ASPECT_SIZES.get(aspect, (540, 960))
    director_summary = {
        "viewBox": summary["viewBox"],
        "aspect": summary["aspect"],
        "path_count": summary["path_count"],
        "palette": summary["palette"],
        "layers": summary.get("layers") or [],
    }
    user_payload = {
        "recognition": analysis,
        "motion_prompt": (prompt or "").strip() or DEFAULT_MULTI_OBJECT_MOTION_PROMPT,
        "kind": "multi-object",
        "duration_sec": round(float(duration), 2),
        "canvas": {"width": w, "height": h, "aspect": aspect},
        "bg_style": bg_style,
        "svg_summary": director_summary,
    }
    if len(director_summary["layers"]) > 8:
        user_payload["output_constraints"] = (
            "本镜图层密集。对每个可动物品分别输出且只输出一次 id 及必要的轨道。"
            "静止属性省略，使用默认值。每条轨道最多六个关键点，动作错开，"
            "位移须受相邻物品间距约束，避免遮挡。确保所有物品参与。")
    body_dict = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": MULTI_OBJECT_MOTION_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "stream": False,
        "max_tokens": 16000,
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    body_str = json.dumps(body_dict, ensure_ascii=False)
    t0 = time.perf_counter()
    payload = post_studio_json(body_str, token, 300)
    elapsed = round(time.perf_counter() - t0, 3)
    actual = payload.get("model")
    if not isinstance(actual, str) or not re.fullmatch(re.escape(MODEL) + r"(?:-\d{4,8})?", actual, re.I):
        raise RuntimeError(f"返回模型不符（期望 {MODEL}，实际 {actual}），已停止。")
    choice = payload["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise RuntimeError(f"GPT-6.3 输出未完整结束 ({choice.get('finish_reason')})")

    raw_text = (choice["message"].get("content") or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text)
    parsed = json.loads(cleaned)
    # Strip part_motions if any so validate_motion_plan keeps per-object layer_motions active
    if isinstance(parsed, dict):
        parsed.pop("part_motions", None)
    plan = validate_motion_plan(parsed, bg_style=bg_style, svg_summary=summary, allow_object_dynamics=False)
    plan["planner"] = actual
    plan["motion_prompt"] = user_payload["motion_prompt"]

    route = {
        "stage": "multi-object-motion-director",
        "provider": PROVIDER, "requested": MODEL,
        "actual": actual,
        "elapsed_seconds": elapsed,
        "request_sha256": _digest(body_str.encode("utf-8")),
        "response_sha256": _digest(raw_text.encode("utf-8")),
        "completion_tokens": (payload.get("usage") or {}).get("completion_tokens"),
    }
    return plan, route


def direct_object_motion_with_gpt(
    svg_bytes: bytes,
    prompt: str,
    *,
    duration: float = 5.0,
    aspect: str = "1:1",
    bg_style: str = "studio",
    analysis: dict | None = None,
) -> tuple[dict, dict]:
    """Call openai/gpt-6.3-astra to choreograph object/product SVG Motion."""
    token = os.environ.get(KEY_ENV, "").strip()
    if not token or not re.fullmatch(r"[!-~]+", token) or '"' in token or "\\" in token:
        raise RuntimeError(f"缺少有效的 {KEY_ENV}，无法调用 GPT-6.3 编排物品动效。")

    summary = summarize_svg_for_director(svg_bytes, analysis=analysis)
    w, h = ASPECT_SIZES.get(aspect, (720, 720))
    user_payload = {
        "recognition": analysis,
        "motion_prompt": (prompt or "").strip() or DEFAULT_OBJECT_MOTION_PROMPT,
        "kind": "object",
        "duration_sec": round(float(duration), 2),
        "canvas": {"width": w, "height": h, "aspect": aspect},
        "bg_style": bg_style,
        "svg_summary": summary,
    }
    body_dict = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": OBJECT_MOTION_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "stream": False,
        "max_tokens": 12000,
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    body_str = json.dumps(body_dict, ensure_ascii=False)
    t0 = time.perf_counter()
    payload = post_studio_json(body_str, token, 120)
    elapsed = round(time.perf_counter() - t0, 3)
    actual = payload.get("model")
    if not isinstance(actual, str) or not re.fullmatch(re.escape(MODEL) + r"(?:-\d{4,8})?", actual, re.I):
        raise RuntimeError(f"返回模型不符（期望 {MODEL}，实际 {actual}），已停止。")
    choice = payload["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise RuntimeError(f"GPT-6.3 输出未完整结束 ({choice.get('finish_reason')})")

    raw_text = (choice["message"].get("content") or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text)
    parsed = json.loads(cleaned)
    plan = validate_motion_plan(parsed, bg_style=bg_style, svg_summary=summary, allow_object_dynamics=True)
    plan["planner"] = actual
    plan["motion_prompt"] = user_payload["motion_prompt"]

    route = {
        "stage": "object-motion-director",
        "provider": PROVIDER, "requested": MODEL,
        "actual": actual,
        "elapsed_seconds": elapsed,
        "request_sha256": _digest(body_str.encode("utf-8")),
        "response_sha256": _digest(raw_text.encode("utf-8")),
        "completion_tokens": (payload.get("usage") or {}).get("completion_tokens"),
    }
    return plan, route
