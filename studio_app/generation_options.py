"""One service inventory for the form, job creation and retry. No outbound requests."""
from __future__ import annotations

from dataclasses import dataclass

from studio_app.astra_route import KEY_ENV
from .llm import DEEPSEEK, route_for
from .cloud_config import configuration_errors
from .tts import DEFAULT_TTS, TTS_ENGINES

STRATEGIES = {"auto", "original", "auto_stride", "diagram", "cutout", "stylized_rig", "q_presenter",
              "illustrate", "illustrate_svg", "unlimited_svg", "photo_multi_object",
              "storybook_layered", "layered_rig"}


def voice_service(engine, *, content="旁白文本"):
    if engine == "edge":
        return dict(id=engine, name="Microsoft Edge-TTS · 在线配音", key=None, image=False,
                    data=f"仅发送{content}及语音参数，无需 API Key")
    if engine == "minimax":
        return dict(id=engine, name="MiniMax · 语音合成", key="MINIMAX_API_KEY", image=False,
                    data=f"仅发送{content}及语音参数")
    raise ValueError("未知配音引擎，请选择 Edge-TTS 或 MiniMax")


@dataclass(frozen=True)
class Choices:
    provider: str
    image_mode: str
    tts: str
    has_image: bool
    audit: bool
    topic: str

    @classmethod
    def parse(cls, data, has_image):
        provider = data.get("provider", "openrouter")
        mode = data.get("image_mode") or "auto"
        route_for(provider)
        tts = data.get("tts") or DEFAULT_TTS
        if tts not in TTS_ENGINES:
            raise ValueError("未知配音引擎，请选择 Edge-TTS 或 MiniMax")
        if not isinstance(mode, str) or mode not in STRATEGIES:
            raise ValueError("未知带图策略")
        if mode == "q_presenter" and (has_image or data.get("image_b64")):
            raise ValueError("讲解员任务只使用已确认的 SVG 角色，请勿再次上传图片")
        if not has_image and mode not in ("auto", "original", "q_presenter"):
            raise ValueError("示意图分层需要一张平面示意图" if mode == "diagram" else "所选带图策略需要参考图片")
        topic = str(data.get("topic") or "")
        if has_image and mode in ("auto", "cutout") and str(data.get("shots")).strip() == "1" and "像素格" in topic:
            from .eye_focus import wants_eye
            from .pipeline import resolve_image_mode
            from .diagram import diagram_candidate
            if (wants_eye(topic) and resolve_image_mode(topic, mode) == "cutout"
                    and not (mode == "auto" and diagram_candidate(topic))):
                raise ValueError("眼部特写和像素格需要至少 2 个分镜。请将分镜数留空，或选「保留原图 · 本地运镜」并设为 4 镜。")
        audit = bool(data.get("l3_audit"))
        if audit and has_image and mode in ("original", "auto_stride"):
            raise ValueError("此渲染路径不支持 L3 代码返修，请取消勾选")
        return cls(provider, mode, tts, has_image, audit, topic)

    @classmethod
    def for_resume(cls, job, has_image):
        # Show the replacement in preflight; update the saved job only after explicit Edge consent.
        if job.get("tts") == "system":
            job = dict(job, tts=DEFAULT_TTS)
        return cls.parse(job, has_image)

    @classmethod
    def for_edit(cls, body):
        from .shot_revision import validate
        kind = validate(body)
        if kind != "visual":
            return cls("openrouter", kind, body["tts"] if kind == "speech" else "", False, False, "")
        return cls("openrouter", "edit", "", False, bool(body.get("l3_audit")), "")

    def services(self):
        entries = []

        def add(scope, name, data, key=KEY_ENV, image=False):
            entries.append(dict(id=scope, name=name, data=data, key=key, image=image))

        route = route_for(self.provider)
        prefix = "deepseek-" if route == DEEPSEEK else ""
        mode = self.image_mode
        if mode == "caption":
            return []
        if mode == "speech":
            return [voice_service(self.tts, content="本镜台词")]
        if mode == "edit":
            add("edit", "OpenRouter · 单镜精修", "原有分镜、镜头代码和精修意见")
        else:
            desc = "主题、分镜和镜头描述"
            if mode == "q_presenter":
                desc += "，不发送原图和讲解员画稿"
            if self.has_image:
                desc += "、色块和布局摘要" if mode == "diagram" else "、素材特征或矢量信息"
            name = "DeepSeek 官方 · Flash 编导" if route == DEEPSEEK else "OpenRouter · GPT 编导"
            add(prefix + "director", name, desc, route.key)
            if self.has_image and mode in ("auto", "original", "auto_stride", "layered_rig",
                                           "photo_multi_object", "storybook_layered"):
                add(prefix + "vision", f"{route.name} · 看图", "参考图缩略图和主题，供识图、场景或角色分析",
                    route.key, image=True)
        if self.has_image:
            from .pipeline import _ILLUSTRATE_STYLE_RE
            may_draw = mode == "auto" and _ILLUSTRATE_STYLE_RE.search(self.topic)
            if mode in ("illustrate", "illustrate_svg") or may_draw:
                add("illustration", "OpenRouter · Seedream 插画",
                    "参考图片和主题，用于生成插画，再在本机去背", image=True)
            if mode in ("illustrate_svg", "unlimited_svg"):
                add("vector", "千帆 · Unlimited-SVG", "去背后的插画" if mode == "illustrate_svg" else "参考图片",
                    "QIANFAN_API_KEY", True)
        if self.tts:
            entries.append(voice_service(self.tts))
        if self.audit:
            name = "DeepSeek 官方 · 视觉审片" if route == DEEPSEEK else "OpenRouter · DeepSeek 视觉审片"
            add(prefix + "audit", name, "符合审片条件的渲染抽帧和镜头说明", route.key, image=True)
        return entries

    def preflight(self):
        services = self.services()
        errors = configuration_errors(s["key"] for s in services)
        if self.image_mode == "q_presenter":
            from motion import speaker_rig
            if not hasattr(speaker_rig, "portrait_timeline_drive"):
                errors.append("请更新配套的 Motion 引擎并重启工作台，再使用 Q 版讲解员。")
        return {"services": services, "errors": errors}

    def authorize(self, body):
        result = self.preflight()
        scopes = result["services"]
        required = [s["id"] for s in scopes]
        approved = body.get("approved_services", [])
        if required and (not isinstance(approved, list) or not all(s in approved for s in required)
                         or body.get("cloud_consent") is not True):
            raise ValueError("请逐项确认云端服务 (cloud_consent=true / approved_services)：" +
                             "、".join(s["name"] for s in scopes))
        if result["errors"]:
            raise ValueError("；".join(result["errors"]))
        image_consent = self.has_image and self.image_mode != "diagram"
        return required, image_consent
