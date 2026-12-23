"""Local layout hints for flat diagrams. No pixels or file paths go to the planner."""
from __future__ import annotations

import re


from .assets import subject_hint


def diagram_candidate(topic: str) -> bool:
    """Only probe auto inputs with multiple objects or an explanatory diagram."""
    if subject_hint(topic) in ("human", "animal") or re.search(
        r"照片|原照|原貌|原图像素|真人|原样|实拍|不重绘|不要重画|贴纸|图标|头像|标志|logo", topic, re.I
    ):
        return False
    return bool(re.search(
        r"示意|原理|解释|图解|对比|实验|演示|光线|电路|接法|焦点|坐标|刻度|光路|光源|"
        r"分别|各自|交错|同时|依次|先后|保持原位|不要动|不动|反方向|撞|碰倒|分拣|[两二三四五六七八九多\d]+[个辆块只颗盏艘]",
        topic,
    ))


def interaction_checks(topic: str) -> list[str]:
    """Physical events with a measurable edge that a generic track pair can miss."""
    checks = []
    if "球" in topic and re.search(r"弹地|触地.{0,6}弹|落地.{0,6}弹|地面.{0,6}弹起", topic):
        if not re.search(r"不(?:要|许|能)?(?:落地|弹地|触地|反弹)|禁止反弹", topic):
            checks.append("bounce")
    if (
        re.search(r"左钩.+右钩|右钩.+左钩|两(?:只|个)?吊钩|双钩", topic)
        and "箱" in topic and re.search(r"落在|放到|放回|放稳|脱钩|卸下", topic)
        and not re.search(r"(?:禁止|别|不|不要|不许|不能)脱钩|保持挂|一直挂", topic)
    ):
        checks.append("unhook")
    return checks

from motion.diagram import diagram_layout, validate_tracks
