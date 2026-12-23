"""Server-side model credentials. Keep server keys out of HTTP responses."""
import os
import re

from . import ROOT
from motion.settings import render_env

MODEL_KEYS = (
    "QWEN_VL_DIR", "UNLIMITED_SVG_Q8_DIR",
    "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY",
    "MINIMAX_API_KEY", "QIANFAN_API_KEY", "MINIMAX_VOICES_JSON", "MINIMAX_REGION",
)


def redact_keys(text):
    """Remove current credentials from errors and rejected scripts."""
    for name in MODEL_KEYS:
        secret = os.getenv(name)
        if name.endswith("_KEY") and secret:
            text = text.replace(secret, "[redacted]")
    return re.sub(r'(?i)\bBearer\s+[^\s"\']+', "Bearer [redacted]", text)


class ModelKeys:
    """Read only allowlisted values. Do not log secrets."""

    def __init__(self):
        path = ROOT / ".env"
        values = {}
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            lines = []
        for number, line in enumerate(lines, 1):
            name, separator, raw = line.strip().removeprefix("export ").partition("=")
            name = name.strip()
            if name not in MODEL_KEYS or name in os.environ:
                continue
            # Single-line values only. No interpolation, command evaluation or escapes.
            if raw.startswith((" ", "\t")) and raw.lstrip().startswith("#"):
                raw = ""
            match = re.fullmatch(r"""(?:"([^"]*)"|'([^']*)'|([^\s"']*))(?:\s+#.*)?""", raw.strip())
            if not separator or not match:
                raise ValueError(f".env 第 {number} 行格式有误，请检查 {name} 的引号或空格")
            values[name] = next(value for value in match.groups() if value is not None)
        self._values = {name: os.environ.get(name, values.get(name, "")).strip()
                        for name in MODEL_KEYS}

    def get(self, name):
        return self._values.get(name) or None


def load_env():
    keys = ModelKeys()
    for name in MODEL_KEYS:
        value = keys.get(name)
        if value:
            if name in {"UNLIMITED_SVG_Q8_DIR", "QWEN_VL_DIR"}:
                from pathlib import Path
                value = str((ROOT / Path(value).expanduser()).resolve())
                os.environ[name] = value
            else:
                os.environ.setdefault(name, value)
