"""Measure paired dark pupils and small catchlights in displayed asset coordinates."""
import re


def wants_eye(topic):
    return bool(re.search(r"眼睛|[左右]眼|瞳孔|眼部|\b(?:eyes?|pupil)\b", topic, re.I)
                and re.search(r"放大|特写|像素|微距|推近|zoom|close.up", topic, re.I))

from motion.eye_focus import locate, bind_eye

def pixel_cues(cues, words):
    """Separate the subject from the result at the spoken verb."""
    result = []
    for cue in cues:
        match = re.search(r"变成|变为|变得", cue["text"])
        aligned = [w for w in words if cue["start"] <= w["start"] < cue["end"]]
        if (match and match.start() >= 2 and len(aligned) > match.start()
                and "".join(w["word"] for w in aligned).startswith(cue["text"][:match.end()])):
            split = aligned[match.start()]["start"]
            if cue["start"]+.6 < split < cue["end"]-.6:
                result.append(dict(cue, text=cue["text"][:match.start()], end=split))
                cue = dict(cue, text=cue["text"][match.start():], start=split)
        result.append(cue)
    return result
