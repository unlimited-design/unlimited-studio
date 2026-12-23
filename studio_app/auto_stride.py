"""Local Studio locomotion binding. No network or external model selection."""
import json
from pathlib import Path
import re
import subprocess
import sys

from . import ENGINE
from motion.settings import render_env


def wants_pickup(topic):
    """Explicit hand transfers only. A person walking past a prop needs no grip."""
    action = r"(?:捡起|拾起|拿起|提起|拎起|抓起|捡起来|拾起来|\bpick(?:s|ing|ed)? up\b)"
    topic = re.sub(r"(?:不要|不许|不|别|禁止|无需|没有|do not |don't )" + action, "", topic, flags=re.I)
    return bool(re.search(action + r"(?!精神|兴趣|勇气|往事|话题|诉讼|脚|腿|手臂|膝)", topic, re.I))


def wants_stride(topic):
    topic = re.sub(r'(?:不要|别|禁止|不能|不许)(?:再)?(?:走路|走动|跑步|跑动|跑|走)|跑道|走廊|走马灯', '', topic)
    return bool(re.search(r'走路|走起来|走动|走来|走开|走出|走进|走向|走到|走过|向[左右前]走|往[左右前]走|走[一二两三四几]|行走|迈步|散步|跑|跨过|跃过|跳过|步行|\b(walk|runn?|trott?|jogg?)(s|ing)?\b', topic, re.I))


def prepare(path, folder, topic):
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / 'binding.json'
    root = Path(__file__).resolve().parents[1]
    python = root / '.venv-vision/bin/python'
    try:
        subprocess.run([str(python if python.exists() else sys.executable),
                        '-m', 'studio_app.auto_stride', str(Path(path).resolve()),
                        str(folder.resolve())], cwd=root, capture_output=True,
                       env=dict(render_env(), UNLIMITED_MOTION_ROOT=str(ENGINE)),
                       check=True, timeout=120)
        info = json.loads(report.read_text())
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        info = {'warnings': ['本地骨骼检测不可用 '+type(exc).__name__]}
        report.write_text(json.dumps(info, ensure_ascii=False))
    if info['warnings']:
        return None, info
    rig = json.loads((folder/'cycle.json').read_text())
    rig['run'] = bool(re.search(r'跑(?!道)|run|jog',topic,re.I))
    return rig, info

from motion.auto_stride import build, paw_skin

if __name__ == '__main__':
    folder = Path(sys.argv[2])
    try:
        result = build(sys.argv[1],folder)
    except ValueError as exc:
        result = {'warnings':[str(exc)]}
    (folder/'binding.json').write_text(json.dumps(result,ensure_ascii=False))
