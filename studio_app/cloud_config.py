"""Check only the credentials used by a task. Never return a credential to the browser."""
import os
import re

from studio_app.astra_route import KEY_ENV

CLOUD_FIELDS = (KEY_ENV, "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "MINIMAX_API_KEY", "QIANFAN_API_KEY")


def minimax_endpoint():
    region = os.getenv("MINIMAX_REGION", "").strip().lower() or "cn"
    if region == "cn":
        return "https://api.minimax.cn/v1/t2a_v2"
    if region == "intl":
        return "https://api.minimax.io/v1/t2a_v2"
    raise ValueError("请在 .env 中将 MINIMAX_REGION 设为 cn 或 intl，然后重启工作台。")


def configured(name):
    value = os.getenv(name, "").strip()
    return bool(re.fullmatch(r'[!-~]+', value) and '"' not in value and "\\" not in value
                and not value.lower().startswith(("your_", "your-", "replace_me", "sk-...")))


def configuration_errors(keys):
    names = dict.fromkeys(name for name in keys if name)
    errors = [f"请在项目根目录的 .env 中配置有效的 {name}，然后重启工作台。"
              for name in names if not configured(name)]
    if "MINIMAX_API_KEY" in names:
        try:
            minimax_endpoint()
        except ValueError as exc:
            errors.append(str(exc))
    return errors
