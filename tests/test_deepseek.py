"""Direct DeepSeek isolation, wire format and per-job consent. No external calls."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from studio_app import llm, pipeline, settings, vision_audit, web


class DeepSeekTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.photo = self.root / "test.png"
        Image.new("RGB", (1024, 720), "#467a98").save(self.photo)
        self.body = dict(provider="deepseek", topic="观察照片", image_mode="original",
                         has_image=True, tts="edge")
        self.post = self.enterContext(patch.object(llm.requests, "post"))
        self.reply = self.post.return_value.__enter__.return_value
        self.reply.status_code = 200
        self.reply.headers = {"Content-Type": "application/json"}
        self.enterContext(patch.dict(os.environ, DEEPSEEK_API_KEY="direct-test", OPENROUTER_API_KEY=""))
        self.enterContext(patch.object(web, "RUNS_ROOT", self.root))
        self.enterContext(patch.object(web, "_JOBS", {}))
        self.enterContext(patch.object(web, "_save_jobs_unlocked"))

    def test_settings_preflight_and_redaction(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(settings, "ROOT", self.root):
            result = web._preflight(self.body)
            self.assertEqual(len(result["errors"]), 1)
            self.assertRegex(result["errors"][0], r"\.env.*DEEPSEEK_API_KEY.*重启")
            checked = dict(cloud_consent=True, approved_services=["deepseek-director","deepseek-vision","edge"])
            with self.assertRaisesRegex(ValueError, "DEEPSEEK_API_KEY"):
                web._start_generate_job(dict(self.body, image_b64="AA==", **checked))
            self.assertFalse((self.root/"studio_jobs").exists())
            (self.root/".env").write_text("DEEPSEEK_API_KEY=direct-test\n")
            settings.load_env()
            result = web._preflight(self.body)
            self.assertEqual(result["errors"], [])
            self.assertNotIn("direct-test", json.dumps(result))
            self.assertNotIn("DEEPSEEK_API_KEY", settings.render_env())
            self.assertEqual(web._safe_error("failure direct-test"), "failure [redacted]")
            self.assertIn("OPENROUTER_API_KEY", str(web._preflight(dict(self.body,provider="openrouter"))["errors"]))
        self.post.assert_not_called()

    def test_scope_and_resume_cannot_switch_providers(self):
        body = dict(self.body, cloud_consent=True, image_b64="AA==", image_name="test.jpg")
        approved = ["deepseek-director", "deepseek-vision","edge"]
        for ids in (["director","vision","edge"], approved[:1]):
            with self.assertRaisesRegex(ValueError, "逐项"):
                web._start_generate_job(dict(body, approved_services=ids))
        with patch.object(web.threading.Thread, "start", lambda t: t.run()), \
             patch.object(web, "run_pipeline", side_effect=RuntimeError("stop")) as run:
            job = web._start_generate_job(dict(body, approved_services=approved))
            retry = dict(id=job["id"], provider="openrouter", cloud_consent=True)
            with self.assertRaisesRegex(ValueError, "逐项"):
                web._resume_generate_job(dict(retry, approved_services=["director","vision","edge"]))
            report = web._preflight(dict(resume_id=job["id"]))
            self.assertEqual([s["id"] for s in report["services"]], approved)
            web._resume_generate_job(dict(retry, approved_services=approved))
            self.assertEqual([call.kwargs["provider"] for call in run.call_args_list], ["deepseek"]*2)
        self.post.assert_not_called()

    def test_only_explicit_additional_services_need_other_keys(self):
        report = web._preflight(dict(self.body, image_mode="auto", l3_audit=True))
        self.assertEqual(report["errors"], [])
        self.assertEqual([s["id"] for s in report["services"]],
                         ["deepseek-director","deepseek-vision","edge","deepseek-audit"])
        self.assertEqual([s["key"] for s in report["services"]], ["DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY", None, "DEEPSEEK_API_KEY"])
        for mode in ("illustrate","illustrate_svg","auto"):
            check = web._preflight(dict(self.body, image_mode=mode, topic="生成插画"))
            self.assertIn("OPENROUTER_API_KEY", str(check["errors"]))
        self.assertIn("OPENROUTER_API_KEY", str(web._preflight({"edit":True})["errors"]))
        self.post.assert_not_called()

    def test_incompatible_single_shot_stops_before_charge(self):
        body = dict(self.body, image_mode="auto", shots="1", topic="放大照片里的眼睛，用像素格拼出高光")
        with self.assertRaisesRegex(ValueError, "至少 2 个分镜"):
            web._preflight(body)
        self.assertFalse(web._preflight(dict(body, shots=4, image_mode="original"))["errors"])
        self.assertFalse(web._preflight(dict(body, shots=None))["errors"])
        self.assertFalse(web._preflight(dict(body, topic="放大照片里的眼睛"))["errors"])
        self.post.assert_not_called()

    def test_thumbnail_json_stream_and_receipt(self):
        content = json.dumps(dict(title="观察", shots=[dict(title="看原图",camera="photo",lines=["先看。"])]))
        actual = "deepseek-v4.1-flash-1214"
        self.reply.headers = {"Content-Type": "text/event-stream"}
        self.reply.iter_lines.return_value = ["data: " + json.dumps(dict(model=actual,
            choices=[dict(delta=dict(content=content),finish_reason="stop")])), "data: [DONE]"]
        with patch("studio_app.local_film._speak", side_effect=RuntimeError("stop before speech")):
            with self.assertRaisesRegex(RuntimeError, "stop before speech"):
                pipeline.run_pipeline(self.body["topic"], self.root/"movie.mp4", image_path=self.photo,
                                      image_mode="original", provider="deepseek", cloud_consent=True)
        self.post.assert_called_once()
        args, kw = self.post.call_args
        self.assertEqual(args, ("https://api.deepseek.com/chat/completions",))
        self.assertEqual(kw["headers"]["Authorization"], "Bearer direct-test")
        self.assertFalse(kw["allow_redirects"])
        payload = json.loads(kw["data"])
        self.assertNotIn("provider", payload)
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["thinking"], {"type":"disabled"})
        self.assertEqual(payload["response_format"], {"type":"json_object"})
        parts = payload["messages"][1]["content"]
        self.assertTrue(parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(parts[1]["text"], self.body["topic"])
        cache = (self.root/"local-plan.json").read_text()
        self.assertNotIn("direct-test", cache)
        self.assertEqual(json.loads(cache)["receipt"]["actual_model"], actual)
        self.assertEqual(llm.current_route().id, "openrouter")

    def test_error_or_wrong_model_never_falls_back(self):
        for status, message in [(401,"DEEPSEEK_API_KEY"),(402,"余额"),(403,"权限"),(200,"unexpected model")]:
            self.reply.status_code = status
            self.reply.json.return_value = dict(model=llm.MODEL_ID,
                choices=[dict(message=dict(content="{}"), finish_reason="stop")])
            with self.assertRaisesRegex(RuntimeError, message):
                pipeline.run_pipeline("测试", self.root/"movie.mp4", provider="deepseek")
            self.assertEqual(llm.current_route().id, "openrouter")
        self.assertEqual(self.post.call_count, 4)
        self.assertTrue(all(c.args[0] == llm.DEEPSEEK.endpoint for c in self.post.call_args_list))

    def test_direct_visual_audit(self):
        self.reply.json.return_value = dict(model="deepseek-flash", choices=[
            dict(message=dict(content='{"verdict":"pass","issues":[]}'), finish_reason="stop")])

        @llm.with_director
        def audit(*, provider):
            return vision_audit.audit_shot_strip(shot_id="one", narration="test", visual_brief="",
                                                 frame_meta=[], strip_png=self.photo)
        result, meta = audit(provider="deepseek")
        self.assertTrue(result["ok"])
        self.assertEqual(meta["provider"], "DeepSeek")
        self.assertEqual(self.post.call_args.args[0], llm.DEEPSEEK.endpoint)

    def test_concurrent_jobs_propagate_to_shared_base_and_shots(self):
        rendezvous = Barrier(2)
        def plan(topic, **kwargs):
            rendezvous.wait(timeout=5)
            self.assertEqual(llm.current_route().id, topic)
            shots = [dict(id=f"s{n}", narration="a", anchor_words=[], visual_brief="b") for n in (1,2)]
            return dict(title=topic, shots=shots, theme={}, shared_rig=dict(needed=True)), {}
        def code(**kwargs):
            route = llm.current_route()
            self.assertEqual(route.id, kwargs["plan"]["title"])
            return "example", dict(provider=route.name, requested_model=route.model, actual_model=route.model)
        def render(payload, *_):
            timeline = json.loads(Path(payload["timelinePath"]).read_text())
            Path(timeline["out_mp4"]).write_bytes(b"fixture")
            return dict(queueSec=0, processSec=0)
        audio = dict(duration=1, words=[], voice="test", cues=[])
        stubs = dict(plan_storyboard=plan, generate_shared_base_code=code, generate_shot_code=code,
                     synthesize_shot_audio=lambda *a,**kw: dict(audio), compute_speech_drive=lambda *a,**kw: [],
                     concat_wavs=lambda *a: 2, _validate_shared_base=lambda *a: {"ok":True},
                     _render_queued=render, check_shot_l1=lambda *a,**kw: {"ok":True})
        with patch.multiple(pipeline, **stubs), ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(pipeline.run_pipeline, name, self.root/name/"movie.mp4",
                                provider=name, tts_engine="edge", run_l2=False)
                    for name in ("openrouter","deepseek")]
            for job, model in zip(jobs, (llm.MODEL_ID, "deepseek-flash")):
                ev = job.result()
                self.assertEqual(ev["actual_model"], model)
                self.assertEqual([c.get("actual_model") for c in ev["llm_calls"][1:]], [model]*3)
        self.post.assert_not_called()
