"""Library revisions exercise the production editor, timeline, rig and encoder offline."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from studio_app import llm, paper_portrait, pipeline, presenter, tts, web


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sample(src):
    (src / "audio").mkdir(parents=True)
    (src / "shots").mkdir()
    profile = {k: values[0] for k, values in paper_portrait.STYLE.items()}
    profile.update({key: "#996633" for key in paper_portrait.COLORS})
    asset = dict(profile=profile, sha=llm.sha256_text(paper_portrait.portrait_svg(profile)))
    write(src / "presenter.json", asset)
    master = src / "audio/master.wav"
    tts._write_wav(master, np.sin(np.arange(48000)*.12)*.35)
    shots = []
    for i in range(2):
        sid, text = f"s{i+1}", f"原句{i+1}"
        code = src / "shots" / (sid + ".js")
        code.write_text('function renderShot(){return `<svg viewBox="0 0 1280 720">'
                        '<rect width="1280" height="720" fill="#123456"/></svg>`}')
        shots.append(dict(id=sid, title=text, narration=text, start_s=i, duration=1, code_path=str(code),
                          words=[dict(word=text, start=.1, end=.8)], anchors={},
                          cues=[dict(text=text, start=.1, end=.9)]))
    tl = dict(shots=shots, master_wav=str(master), fps=24, total_duration=2,
              title="星球演示", theme=dict(bg="#121725"))
    presenter.animate(presenter.checked(asset), tl)
    write(src / "timeline.json", tl)
    write(src / "storyboard.json", dict(shots=[dict(id=s["id"], narration=s["narration"]) for s in shots]))
    write(src / "evidence.json", dict(tts_engine="edge", voice=tts.EDGE_DEFAULT_VOICE, image_mode="q_presenter"))
    (src / "film.mp4").write_bytes(b"source")
    return tl


class RevisionTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "studio_jobs/job-test"
        self.tl = sample(self.src)
        self.payload = dict(shot_id="s1", run_dir="studio_jobs/job-test", edit_kind="speech",
                            text="星球转动", tts="edge", voice=tts.EDGE_DEFAULT_VOICE, edit=True)
        for ctx in (patch.object(web, "RUNS_ROOT", self.root), patch.object(web, "_JOBS", {}),
                    patch.object(web, "_JOBS_FILE", self.root / "jobs.json"),
                    patch.dict(os.environ, OPENROUTER_API_KEY="", MINIMAX_API_KEY=""),
                    patch("requests.sessions.Session.request", side_effect=AssertionError("network"))):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_scope_and_validation(self):
        report = web._preflight(self.payload)
        self.assertEqual(report["errors"], [])
        self.assertEqual([s["id"] for s in report["services"]], ["edge"])
        self.assertEqual(web._preflight(dict(self.payload, edit_kind="caption")), dict(services=[], errors=[]))
        mini = dict(self.payload, tts="minimax", voice=tts.MINIMAX_DEFAULT_VOICE)
        self.assertIn("MINIMAX_API_KEY", str(web._preflight(mini)["errors"]))
        for extra in ({}, dict(cloud_consent=True, approved_services=["edit"]), dict(shot_id="missing"),
                      dict(run_dir="../../outside"), dict(voice="other"), dict(text=" "),
                      dict(edit_kind="caption", note="edit"), dict(edit_kind="speech", l3_audit=True)):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                web._start_edit_job(dict(self.payload, **extra))
        self.assertFalse(web._JOBS)

    def submit(self, body):
        # Run only the job launcher synchronously. Rendering uses real worker threads.
        with patch.object(web.threading, "Thread") as thread:
            job = web._start_edit_job(body)
            thread.return_value.start.assert_called_once()
        thread.call_args.kwargs["target"]()
        self.assertEqual(job["status"], "ok", job.get("error"))
        return self.root / "studio_jobs" / job["id"]

    def test_new_speech_then_local_captions(self):
        def synth(text, path, **kw):
            self.assertEqual((text, kw), ("星球转动", dict(engine="edge", voice=tts.EDGE_DEFAULT_VOICE)))
            tts._write_wav(path, np.sin(np.arange(36000)*.17)*.35)
            words = [dict(word=text, start=.2, end=1.25)]
            return dict(duration=1.5, words=words, cues=tts.build_subtitle_cues(text, words, 1.5),
                        voice=kw["voice"])

        with (patch.object(tts, "synthesize_shot_audio", side_effect=synth) as call,
              patch.object(pipeline, "edit_shot_code", side_effect=AssertionError("visual request"))):
            new = self.submit(dict(self.payload, cloud_consent=True, approved_services=["edge"]))
            tl = read(new / "timeline.json")
            self.assertEqual(tl["shots"][1]["start_s"], 1.5)
            self.assertEqual(tl["shots"][0]["narration"], "星球转动")
            self.assertEqual(tl["shots"][0]["cues"][0]["text"], "星球转动")
            self.assertEqual(read(new / "storyboard.json")["shots"][0]["narration"], "星球转动")
            self.assertEqual(len(tl["presenter"]["drive"]), 60)
            self.assertEqual(tl["presenter"]["sha"], self.tl["presenter"]["sha"])
            self.assertEqual(tl["presenter"]["drive"][0]["open"], 0)
            self.assertGreater(tl["presenter"]["drive"][17]["open"], .5)
            master = (new / "audio/master.wav").read_bytes()
            self.assertEqual(master[-48000:], (self.src / "audio/master.wav").read_bytes()[-48000:])
            fixed = self.submit(dict(run_dir=web._safe_rel_path(new), shot_id="s2", edit_kind="caption",
                                     text="修改后的字幕"))
            tl2 = read(fixed / "timeline.json")
            self.assertEqual(tl2["shots"][1]["narration"], "原句2")
            self.assertEqual(tl2["shots"][1]["cues"][0]["text"], "修改后的字幕")
            self.assertEqual(tl["presenter"], tl2["presenter"])
            self.assertEqual((fixed / "audio/master.wav").read_bytes(), master)
            self.assertEqual(call.call_count, 1)
        self.assertEqual(self.tl, read(self.src / "timeline.json"))
        self.assertEqual(len(web._scan_runs()), 3)
        frames = []
        for folder in (new, fixed):
            movie = str(folder / "film.mp4")
            streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",movie]))["streams"]
            self.assertEqual({s["codec_type"] for s in streams}, {"video","audio"})
            self.assertEqual(next(s["nb_frames"] for s in streams if s["codec_type"] == "video"), "60")
            raw = subprocess.check_output(["ffmpeg","-v","error","-ss","1.9","-i",movie,
                                           "-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            frames.append(np.frombuffer(raw, dtype=np.uint8).reshape(720,1280).astype(float))
        self.assertGreater(np.abs(frames[0][600:] - frames[1][600:]).mean(), .5)

    def test_visual_edit_reuses_original_dialogue(self):
        original = (self.src / "shots/s2.js").read_text()
        code = original.replace("#123456", "#0077aa")

        def compose(payload, *_):
            tl = read(Path(payload["timelinePath"]))
            self.assertEqual(tl["presenter"], self.tl["presenter"])
            Path(tl["out_mp4"]).write_bytes(b"composed")
            return {"totalFrames": 48}

        with (patch.dict(os.environ, OPENROUTER_API_KEY="example-fixture"),
              patch.object(pipeline, "edit_shot_code", return_value=(code, {})) as edit,
              patch.object(pipeline, "_heal_existing_code", return_value=dict(
                  shot_id="s2", llm_calls=[], qa_passed=True, repairs_used=0, qa_history=[])) as heal,
              patch.object(pipeline, "_render_queued", side_effect=compose),
              patch.object(tts, "synthesize_shot_audio", side_effect=AssertionError("TTS"))):
            dest = self.submit(dict(run_dir="studio_jobs/job-test", shot_id="s2", edit_kind="visual",
                                    note="换颜色", cloud_consent=True, approved_services=["edit"]))
        self.assertEqual(edit.call_count, 1)
        self.assertEqual(edit.call_args.kwargs["narration"], "原句2")
        self.assertEqual(heal.call_args.kwargs["initial_code"], code)
        self.assertEqual((dest / "audio/master.wav").read_bytes(), (self.src / "audio/master.wav").read_bytes())
        self.assertEqual((dest / "shots/s1.js").read_text(), (self.src / "shots/s1.js").read_text())

    def test_structured_photo_correction(self):
        image = self.src / "input.png"
        Image.new("RGB",(80,80),"olive").save(image)
        write(self.src / "local-plan.json", dict(request=dict(input_sha256=llm.sha256_bytes(image.read_bytes())),
                                               tracks={}, storyboard=dict(shots=[{},{}])))
        write(self.src / "evidence.json", dict(mode="photo", topic="实验"))
        for s in self.tl["shots"]:
            s["camera"] = "photo"
        self.tl.pop("presenter")
        self.tl["total_frames"] = 48
        write(self.src / "timeline.json", self.tl)
        with patch.object(tts, "synthesize_shot_audio", side_effect=AssertionError("TTS")):
            fixed = self.submit(dict(self.payload, edit_kind="caption", text=""))
        self.assertEqual(read(fixed / "timeline.json")["shots"][0]["cues"], [])
        self.assertEqual(read(fixed / "evidence.json")["total_frames"],48)
        self.assertFalse((fixed / "input.png").exists())
