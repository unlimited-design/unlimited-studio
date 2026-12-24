"""Qianfan Unlimited-SVG (image -> clean self-contained SVG) integration for Unlimited Studio."""
from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import xml.etree.ElementTree as ET

from PIL import Image, ImageOps
import requests

from .llm import sha256_bytes

QIANFAN_ENDPOINT = "https://qianfan.baidubce.com/v2/chat/completions"
QIANFAN_MODEL = "unlimited-svg"
_QIANFAN_LOCK = threading.Lock()


def require_qianfan_key() -> str:
    key = os.environ.get("QIANFAN_API_KEY", "").strip()
    if not key:
        raise RuntimeError("QIANFAN_API_KEY is missing. Cannot call Qianfan unlimited-svg.")
    return key


def _extract_svg_string(raw_text: str) -> str:
    text = raw_text.strip()
    fenced = re.findall(r"```(?:svg|xml)?\s*(.*?)```", text, flags=re.I | re.S)
    for cand in fenced + [text]:
        m = re.search(r"<svg\b[\s\S]*?</svg>", cand, flags=re.I)
        if m:
            svg_str = m.group(0).strip()
            ET.fromstring(svg_str.encode("utf-8"))
            return svg_str
    raise RuntimeError(f"unlimited-svg did not return a valid <svg>...</svg> (len={len(text)}).")

from motion.svg_asset import _namespace_svg_ids, parse_svg_asset, _clip_to_subject

def trace_image_to_svg(
    image_path: Path,
    out_dir: Path,
    *,
    name: str = "subject",
    timeout: int = 300,
    preserve_alpha: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Call Baidu Qianfan `unlimited-svg` to convert an image into a clean vector SVG asset."""
    key = require_qianfan_key()
    src = Path(image_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Input image not found: {src}")

    out_dir.mkdir(parents=True, exist_ok=True)
    # Normalize to crisp PNG (max 1024px) for reliable Qianfan inference
    with Image.open(src) as source:
        img = ImageOps.exif_transpose(source).convert("RGBA")
    if preserve_alpha and img.width != img.height:
        # Pad onto a 1:1 transparent square so Qianfan unlimited-svg (which outputs
        # a 1024x1024 square viewBox) never stretches/squishes tall standing characters.
        side = max(img.width, img.height)
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        off_x = (side - img.width) // 2
        off_y = side - img.height  # bottom-align so feet sit at y = 1.0 (groundFeet)
        sq.paste(img, (off_x, off_y), img)
        img = sq
    max_dim = 1024
    if max(img.width, img.height) > max_dim:
        scale = max_dim / float(max(img.width, img.height))
        img = img.resize(
            (int(round(img.width * scale)), int(round(img.height * scale))),
            Image.Resampling.LANCZOS,
        )
    prep_png = out_dir / f"{name}.for_usvg.png"
    img.save(prep_png, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(prep_png.read_bytes()).decode("ascii")

    payload = {
        "model": QIANFAN_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_url}},
                    {"type": "text", "text": "<image> SVG:"},
                ],
            }
        ],
        "temperature": 0,
        "max_tokens": 30000,
        "stream": False,
    }
    resp = None
    with _QIANFAN_LOCK:
        for attempt in range(5):
            try:
                resp = requests.post(
                    QIANFAN_ENDPOINT,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                    },
                    timeout=(15, timeout),
                    allow_redirects=False,
                )
            except requests.RequestException as exc:
                raise RuntimeError(f"Qianfan unlimited-svg request failed: {exc}") from None

            if resp.status_code == 429 and attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            break

    if resp is None or resp.status_code != 200:
        code = resp.status_code if resp is not None else "none"
        raise RuntimeError(f"Qianfan unlimited-svg HTTP {code}")

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Qianfan unlimited-svg returned empty choices.")
    content = (choices[0].get("message") or {}).get("content") or ""
    if isinstance(content, list):
        content = "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))

    svg_str = _extract_svg_string(str(content))
    parsed = parse_svg_asset(svg_str)

    if preserve_alpha:
        parsed = _clip_to_subject(parsed, img)
    out_svg = out_dir / f"{name}.unlimited.svg"
    out_svg.write_text(parsed["raw_svg"], encoding="utf-8")
    parsed["name"] = name
    parsed["path"] = str(out_svg)
    parsed["prep_png"] = str(prep_png)

    meta = {
        "stage": "unlimited_svg",
        "provider": "Qianfan",
        "requested_model": QIANFAN_MODEL,
        "actual_model": data.get("model") or QIANFAN_MODEL,
        "svg_path": str(out_svg),
        "svg_sha256": sha256_bytes(parsed["raw_svg"].encode("utf-8")),
        "path_count": parsed["path_count"],
        "byte_size": parsed["byte_size"],
    }
    return parsed, meta
