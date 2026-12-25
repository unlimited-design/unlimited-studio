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


def demonstration(topic: str) -> str | None:
    """Recognize linked observations that need the same state across views."""
    if "频谱" in topic and re.search(r"叠加|合成", topic) and re.search(r"分量|谐波|倍频", topic):
        return "synthesis"
    if ("音叉" in topic and re.search(r"振动|震动|发声", topic)
            and re.search(r"触.{0,4}水|碰.{0,4}水|入水|水纹", topic)
            and not re.search(r"(?:不要|不能|不许|禁止|不).{0,4}(?:触|碰|入)水", topic)):
        return "vibration"
    if ("虹吸" in topic and re.search(r"液面|水位|水面", topic)
            and re.search(r"等高|同高|相平|持平|齐平|高度差.{0,5}(?:消失|为零)", topic)):
        return "head"
    return None


def interaction_checks(topic: str) -> list[str]:
    """Physical events with a measurable edge that a generic track pair can miss."""
    checks = []
    if (re.search(r"两车|两辆|推车|行李车", topic) and re.search(r"交错|交会|交叉驶过", topic)
            and re.search(r"前方经过|前面经过|从.{1,10}前方穿过", topic)
            and re.search(r"各自停|分开|停稳", topic)
            and not re.search(r"不交错|不要交错|重叠停|停在一起|不分开|不滚动", topic)):
        checks.append("passing")
    if ("船" in topic and re.search(r"两艘|两条船|两船", topic)
            and re.search(r"先.{0,15}(向左|向右|往左|往右).{0,24}(跟上|跟随|跟着|再驶)", topic)
            and not re.search(r"不.{0,6}(水纹|波纹|尾波|涟漪|水花)|无尾波|水面静止|镜头跟", topic)):
        checks.append("departure")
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
