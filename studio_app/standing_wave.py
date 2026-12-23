"""Bind a freely hanging arm from a front-view transparent Studio cutout."""
from __future__ import annotations

import re


def wave_request(topic):
    if (not re.search(r"挥手|招手|摆手|[左右]手.{0,4}挥", topic)
            or not re.search(r"原地|站定|脚别挪|脚不动|站在|站着", topic)
            or re.search(r"边走|走向|走到|跑|背对|背面|侧面|双手|两只手|不挥|别挥|不要挥|不许挥|不招手", topic)):
        return None
    times = re.search(r"(?:挥|招|摆)(?:手)?(?:了)?([一二两三四五\d]+)(?:次|下|遍)", topic)
    word = times[1] if times else "两"
    count = int(word) if word.isdigit() else {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5}.get(word)
    if count and 1 <= count <= 5:
        return dict(count=count, left="左手" in topic)
    return None

from motion.standing_wave import bind_wave
