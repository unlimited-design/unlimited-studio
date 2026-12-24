import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from studio_app import llm, paper_portrait as pp, pipeline, presenter, tts, web
from studio_app.generation_options import Choices


class PresenterTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        profile = {k: values[0] for k, values in pp.STYLE.items()}
        profile.update({key: '#996633' for key in pp.COLORS})
        self.asset = dict(profile=profile, sha=llm.sha256_text(pp.portrait_svg(profile)))
        self.spec = dict(token='private-test', sha=self.asset["sha"])
        self.body = dict(topic="实验", image_mode="q_presenter", presenter=self.spec)
        for mock in (
            patch.dict('os.environ', OPENROUTER_API_KEY='test-fixture'),
            patch.object(pp, '_DRAFTS', {'private-test': dict(**self.asset, status='confirmed',
                                                            expires=float('inf'), viewed=True)}),
            patch.object(web, 'RUNS_ROOT', self.folder), patch.object(web, '_JOBS', {}),
            patch.object(web, '_save_jobs_unlocked'), patch("requests.sessions.Session.request",
                                                          side_effect=AssertionError("network"))):
            mock.start()
            self.addCleanup(mock.stop)

    def test_drawing_and_film_consents_are_separate(self):
        report = web._preflight(self.body)
        self.assertFalse(report["errors"])
        self.assertEqual([s["id"] for s in report["services"]], ["director", "edge"])
        self.assertTrue(all(not s["image"] for s in report["services"]))
        direct = Choices.parse(dict(self.body, provider="deepseek", tts="minimax"), False)
        self.assertEqual([s["id"] for s in direct.services()], ["deepseek-director", "minimax"])
        with self.assertRaises(ValueError):
            web._start_generate_job(dict(self.body, image_b64="raw"))
        with self.assertRaises(ValueError):
            web._start_generate_job(dict(self.body, cloud_consent=True, approved_services=['creative']))
        with self.assertRaises(ValueError):
            pp.start(dict(presenter=True, cloud_consent=True, approved_services=['director']))
        for invalid in [None, {}, dict(self.spec, sha="old"), dict(self.spec, size=50),
                        dict(self.spec, expressions="no"), dict(self.spec, side="bad")]:
            with self.assertRaises(ValueError):
                web._preflight(dict(self.body, presenter=invalid))
        pp._DRAFTS["private-test"]["status"] = "ready"
        with self.assertRaisesRegex(ValueError, "先确认"):
            web._preflight(self.body)

    def test_confirmed_design_only_on_disk(self):
        with patch('threading.Thread.start'):
            job = web._start_generate_job(dict(self.body, cloud_consent=True,
                                               approved_services=['director','edge']))
        self.assertNotIn("private-test", json.dumps(job))
        folder = self.folder / "studio_jobs" / job["id"]
        self.assertEqual([p.name for p in folder.iterdir()], ["presenter.json"])
        self.assertEqual(presenter.load(folder), dict(**self.asset, **presenter.settings({})))
        self.assertNotIn("private-test", (folder/"presenter.json").read_text())
        self.assertNotIn("profile", json.dumps(web._public_job(job)))
        pp._DRAFTS.clear()
        report = web._preflight(dict(resume_id=job["id"]))
        self.assertEqual([s["id"] for s in report["services"]], ["director", "edge"])
        job["status"] = "failed"
        with self.assertRaisesRegex(ValueError,"逐项"):
            web._resume_generate_job(dict(id=job["id"]))
        with patch("threading.Thread.start"):
            retry = web._resume_generate_job(dict(id=job["id"],cloud_consent=True,
                                                   approved_services=["director","edge"]))
        self.assertEqual(retry["image_mode"], "q_presenter")
        (folder/"presenter.json").unlink()
        with self.assertRaisesRegex(ValueError,"丢失"):
            web._preflight(dict(resume_id=job["id"]))

    def test_reuse_has_no_upload_and_requires_fresh_preview(self):
        saved = pp.draft_action("save", self.spec)
        self.assertEqual(saved, self.asset)
        with patch.object(pp, "design", side_effect=AssertionError("repeat image upload")):
            key = pp.draft_action("restore", dict(saved,svg="untrusted"))
            self.addCleanup(pp._forget, key["token"])
            current = dict(self.spec, token=key["token"])
            with self.assertRaisesRegex(ValueError, "预览"):
                presenter.freeze(current)
            result = pp.draft_action("preview", current)
            self.assertNotIn("untrusted",result["svg"])
            with self.assertRaisesRegex(ValueError, "确认"):
                presenter.freeze(current)
            pp.draft_action("confirm", dict(current,confirmed=True))
            self.assertEqual(presenter.freeze(current)["profile"],saved["profile"])
            with self.assertRaises(ValueError):
                pp.draft_action("restore",dict(saved,sha="tampered"))

    def test_resume_rejects_mismatched_speech(self):
        path = self.folder / "speech.wav"
        calls = []
        def synth(text, output, **kwargs):
            calls.append(text)
            output.write_bytes(text.encode())
            return dict(words=[text])
        for text, voice in [("一","a"), ("一","a"), ("二","a"), ("二","b")]:
            presenter.speech_cache(path,text,"edge",voice,True,synth)
        self.assertEqual(calls,["一","二","二"])
        path.write_bytes(b"wrong")
        presenter.speech_cache(path,"二","edge","b",True,synth)
        self.assertEqual(len(calls),4)

    def test_half_frame_matches_renderer(self):
        wav = self.folder / "audio.wav"
        tts._write_wav(wav, np.sin(np.arange(28500)*.12)*.35)
        shot = dict(id="shot_01", narration="A", start_s=0, duration=1.1875,
                    words=[dict(start=.1, end=.9)])
        tl = dict(master_wav=str(wav), shots=[shot], total_duration=1.1875, fps=24)
        presenter.animate(presenter.checked(self.asset),tl)
        self.assertEqual(len(tl["presenter"]["drive"]),29)
        self.assertEqual(tl["presenter"]["drive"][-1]["open"],0)

    def test_revision_keeps_character_and_validates_master(self):
        (self.folder/"audio").mkdir()
        master = self.folder/"audio/master.wav"
        tts._write_wav(master,np.sin(np.arange(24000)*.12)*.35)
        (self.folder/"presenter.json").write_text(json.dumps(self.asset))
        shot = dict(id="shot_01",narration="讲解",start_s=0,duration=1,words=[dict(start=.1,end=.9)])
        tl = dict(master_wav=str(master),total_duration=1,fps=24,shots=[shot])
        presenter.animate(presenter.checked(self.asset),tl)
        dest = self.folder/"derived"
        dest.mkdir()
        plan = dict(shots=[dict(shot)])
        before = tl["presenter"]
        presenter.retain_for_edit(self.folder,dest,tl,plan)
        self.assertEqual(tl["presenter"],before)
        self.assertEqual(Path(tl["master_wav"]).read_bytes(),master.read_bytes())
        self.assertEqual(presenter.load(dest)["sha"], self.asset["sha"])
        with self.assertRaisesRegex(ValueError,"旁白"):
            presenter.retain_for_edit(self.folder,dest,tl,dict(shots=[dict(shot,narration="另一条")]))
        master.write_bytes(b"stale audio")
        with self.assertRaisesRegex(ValueError,"原配音"):
            presenter.retain_for_edit(self.folder,dest,tl,plan)

    def test_real_multishot_audio_clock_with_isolated_cloud_and_encoder(self):
        shots = [dict(id=f"shot_0{i}", narration="讲解", anchor_words=[], visual_brief="行星") for i in (1,2)]
        plan = dict(title="实验", theme={}, shots=shots, shared_rig={"needed":False})
        def synth(text, path, **kw):
            tts._write_wav(path, np.sin(np.arange(24000*7)*.12)*.35)
            return dict(duration=7, words=[dict(word=text, start=.1, end=.8)], cues=[], voice="test")

        def render(payload, *args):
            tl = json.loads(Path(payload["timelinePath"]).read_text())
            self.assertEqual(tl["assets"], {})
            self.assertEqual(tl["presenter"]["sha"], self.asset["sha"])
            drive = tl["presenter"]["drive"]
            fps = tl["fps"]
            self.assertEqual(len(drive), 14*fps)
            self.assertGreater(drive[round(.4*fps)]["open"], .6)
            self.assertGreater(drive[round(7.4*fps)]["open"], .6)
            self.assertEqual(drive[7*fps]["open"], 0)
            Path(tl["out_mp4"]).write_bytes(b"fixture")
            return dict(totalFrames=len(drive), queueSec=0, processSec=0)

        result = dict(code_path='scene.js', llm_calls=[], qa_passed=True, repairs_used=0, qa_history=[])
        (self.folder/'presenter.json').write_text(json.dumps(self.asset))
        with (patch.object(pipeline,"plan_storyboard",return_value=(plan,{})) as planner,
              patch.object(pipeline,"synthesize_shot_audio",side_effect=synth) as speech,
              patch.object(pipeline,"_generate_and_heal_shot",
                           side_effect=lambda **kw: dict(result, shot_id=kw["shot"]["id"])) as shots_job,
              patch.object(pipeline,"_render_queued",side_effect=render)):
            for fps in (24,30):
                ev = pipeline.run_pipeline("实验", self.folder/'film.mp4', image_mode='q_presenter', fps=fps)
                self.assertEqual(ev["image_mode"], "q_presenter")
                self.assertFalse(planner.call_args.kwargs["has_image"])
                self.assertNotIn("hairColor", str(shots_job.call_args))
                self.assertNotIn("hairColor", str(planner.call_args))
            self.assertEqual(speech.call_count,4)
            for rate,expect_compatible in [(30,True), (24,False)]:
                pipeline.run_pipeline("实验", self.folder/'film.mp4', image_mode='q_presenter',
                                      resume=True, fps=rate)
                self.assertEqual(speech.call_count,4)
                self.assertEqual(planner.call_count,2)
                self.assertEqual(shots_job.call_args.kwargs["resume"],expect_compatible)

    def test_compositor_isolates_diagram_and_animated_face(self):
        # A synthetic single-frequency WAV and a solid panel, no personal inputs.
        audio = self.folder / "test.wav"
        movie = self.folder / "test.mp4"
        tts._write_wav(audio, np.sin(np.arange(24000)*.12)*.35)
        code = self.folder / "panel.js"
        code.write_text('function renderShot(){return \u0060<svg viewBox="0 0 1280 720">'
                        '<rect width="1280" height="720" fill="#00ff00"/></svg>\u0060}')
        shot = dict(id="shot_01", narration="ABC", start_s=0, duration=1, code_path=str(code), anchors={},
                    words=[dict(start=.3, end=.7)], cues=[dict(text="ABC", start=0, end=1)])
        tl = dict(master_wav=str(audio), out_mp4=str(movie), total_duration=1, fps=24,
                  shots=[shot], theme=dict(bg="#121725"))
        presenter.animate(dict(presenter.checked(self.asset), expressions=False), tl)
        path = self.folder / "timeline.json"
        path.write_text(json.dumps(tl))
        result = pipeline._run_node_json("render_film.mjs", dict(timelinePath=str(path)))
        self.assertEqual(result["totalFrames"], 24)
        pixels = subprocess.check_output(["ffmpeg","-v","error","-i",str(movie),"-vf",
            "select='eq(n,2)+eq(n,12)'","-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","-"])
        frames = np.frombuffer(pixels, dtype=np.uint8).reshape(2,720,1280,3)
        self.assertGreater(frames[0,300,900,1], 235)
        self.assertGreater(frames[0,350,220,0], 75)
        self.assertGreater(frames[0,600:,500:780].max(), 200)
        mouth = frames[:,390:420,195:245].astype(float)
        self.assertGreater(np.abs(mouth[0]-mouth[1]).mean(), 4)
