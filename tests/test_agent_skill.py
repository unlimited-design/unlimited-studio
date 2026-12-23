"""Exercise the real Skill CLI with an offline test director."""
import base64
import copy
import os
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from unlimited_motion.io import ROOT, read_json
from studio_app import agent_director as director, agent_workflow as flow, svg_task, web, llm, local_model


def brief(**overrides):
    options = dict(image_name="private-name.svg", kind="object", planner="agent", duration=1,
                   topic="旋转", driver="rig", background="mountain", recognizer="structure",
                   audio="none", aspect="9:16", provider="openrouter", cloud_consent=True, approved_services=["agent-director-openrouter"],
                   image_b64=base64.b64encode((ROOT/"assets/cast/compass.svg").read_bytes()).decode())
    return {**options, **overrides}


def sample():
    obj = read_json(director.TEMPLATE)
    obj["score"] = [dict(t=t, x=480, camera=0, zoom=1, lift=0, gesture=t) for t in (0, 1)]
    obj.pop("beacon")
    obj["layers"] = obj["layers"][:1]
    return {"take": obj, "direction": "测试动作"}, {"backend":"fixture"}


class SkillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for ctx in (patch.dict(os.environ, OPENROUTER_API_KEY="test-router", DEEPSEEK_API_KEY="test-direct"),
                    patch.object(local_model, "prerequisites", return_value=[]),
                    patch.object(web, "RUNS_ROOT", self.root), patch.object(web, "_JOBS", {}),
                    patch.object(web, "_JOBS_FILE", self.root/"studio_jobs/jobs.json")):
            ctx.start()
            self.addCleanup(ctx.stop)

    def wait(self, key, status):
        deadline = time.monotonic()+50
        while time.monotonic() < deadline:
            with web._JOBS_LOCK:
                job = web._JOBS[key].copy()
            if job["status"] != "running":
                break
            time.sleep(.05)
        self.assertEqual(job["status"], status, job.get("error"))
        return job

    def test_service_boundary(self):
        self.assertFalse(svg_task.preflight(brief())["services"][0]["image"])
        with self.assertRaisesRegex(ValueError, "授权"):
            svg_task.validate(brief(approved_services=[]))
        with patch.dict(os.environ, OPENROUTER_API_KEY="", DEEPSEEK_API_KEY=""):
            for provider, field in [("openrouter", "OPENROUTER_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY")]:
                check = svg_task.preflight(brief(provider=provider))
                self.assertEqual(check["services"][0]["id"], "agent-director-"+provider)
                self.assertIn(field, check["errors"][0])
                self.assertIn(".env", check["errors"][0])
            self.assertFalse(svg_task.preflight(brief(provider="local"))["services"])
            svg_task.validate(brief(provider="local", cloud_consent=False, approved_services=[]))
        with patch.object(local_model, "prerequisites", return_value=["missing weights"]):
            with self.assertRaisesRegex(ValueError, "missing weights"):
                svg_task.validate(brief(provider="local"))
        with self.assertRaisesRegex(ValueError, "授权"):
            svg_task.validate(brief(provider="deepseek"))
        for provider in ("unknown", None):
            with self.assertRaisesRegex(ValueError, "选择"):
                svg_task.validate(brief(provider=provider))
        for bad in [dict(driver="gpt"),dict(kind="multi-object"),dict(recognizer="local"),
                    dict(background="unknown"), dict(background="transparent",audio="score"), dict(audio="foley")]:
            with self.assertRaises(ValueError):
                svg_task.validate(brief(**bad))

    @staticmethod
    def reply(model, reason="stop"):
        return dict(model=model, choices=[dict(finish_reason=reason,
                    message=dict(content=json.dumps(sample()[0], ensure_ascii=False)))])

    def test_model_routes_request_and_receipts(self):
        local = self.enterContext(patch.object(local_model, "_request"))
        post = self.enterContext(patch.object(llm.requests, "post"))
        response = post.return_value.__enter__.return_value
        response.status_code = 200
        response.headers = {"Content-Type":"application/json"}
        for provider in ("local", "deepseek", "openrouter"):
            cfg = svg_task.validate(brief(provider=provider, approved_services=["agent-director-"+provider]))
            if provider == "local":
                model = local_model.MODEL
                local.return_value = self.reply(model)
                take, meta = director.direct(cfg, "旋转")
                post.assert_not_called()
                self.assertTrue(local.call_args.kwargs["text_only"])
                payload = local.call_args.args[0]
                self.assertEqual(payload["response_format"]["type"], "json_schema")
                schema = payload["response_format"]["json_schema"]["schema"]
                self.assertEqual(schema["required"], ["direction", "take"])
                take_schema = schema["properties"]["take"]
                self.assertIn("score", take_schema["required"])
                self.assertIn("bone_tracks", take_schema["properties"])
                self.assertEqual(take_schema["properties"]["score"]["items"]["required"],
                                 ["t", "x", "camera", "zoom", "lift", "gesture"])
            else:
                route = llm.route_for(provider)
                model = route.model
                response.json.return_value = self.reply(model)
                take, meta = director.direct(cfg, "旋转")
                self.assertEqual(post.call_args.args[0], route.endpoint)
                self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer "+os.environ[route.key])
                payload = json.loads(post.call_args.kwargs["data"])
            self.assertEqual((meta["backend"], meta["actual_model"], payload["model"]), (provider, model, model))
            self.assertEqual(take["score"][-1]["t"], 1)
            prompt = payload["messages"][-1]["content"]
            for text in ("SKILL.md", "LAST-LIGHT", "旋转", "FORMAT"):
                self.assertIn(text, prompt)
            for forbidden in ("image_b64", "private-name", "<svg", "test-direct", "test-router"):
                self.assertNotIn(forbidden, prompt)
            self.assertEqual(llm.current_route().id,"openrouter")
        self.assertEqual(local.call_count, 1)
        self.assertEqual(post.call_count, 2)

    def test_wrong_model_incomplete_output_and_no_fallback(self):
        with patch.object(local_model, "_request") as local, patch.object(llm.requests, "post") as post:
            for model, reason in [("unexpected","stop"),(local_model.MODEL,"length")]:
                local.return_value = self.reply(model, reason)
                with self.assertRaisesRegex(ValueError, "回执"):
                    director.invoke("test", provider="local")
            local.return_value = self.reply(local_model.MODEL)
            local.return_value["choices"][0]["message"]["content"] = "{"
            with self.assertRaisesRegex(ValueError, "JSON"):
                director.invoke("test", provider="local")
            with self.assertRaisesRegex(ValueError, "选择"):
                director.invoke("test", provider=None)
            post.assert_not_called()
            response = post.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"Content-Type":"application/json"}
            response.json.return_value = self.reply(llm.MODEL_ID)
            with self.assertRaisesRegex(RuntimeError, "unexpected model"):
                director.invoke("test", provider="deepseek")
            self.assertEqual(post.call_count, 1)
            self.assertEqual(local.call_count, 3)

    def test_reject_malformed_direction(self):
        cfg = svg_task.validate(brief(provider="local"))
        for invalid in (" ", None, {"message":"bad"}):
            obj, route = sample()
            obj["direction"] = invalid
            with patch.object(director, "invoke", return_value=(obj, route)):
                with self.assertRaisesRegex(ValueError, "动作说明"):
                    director.direct(cfg, "旋转")

    def test_reject_repeated_bone_times_before_render(self):
        cfg = svg_task.validate(brief(provider="local"))
        obj, route = sample()
        obj["take"]["bone_tracks"] = {"body": [[0, 0], [1, 5], [1, 0]]}
        with patch.object(director, "invoke", return_value=(obj, route)):
            with self.assertRaises(ValueError):
                director.direct(cfg, "旋转")

    def test_flat_lift_is_rejected_only_for_requested_airborne_actions(self):
        obj, route = sample()
        with patch.object(director, "invoke", return_value=(obj, route)):
            for provider in director.PROVIDERS:
                cfg = svg_task.validate(brief(provider=provider, approved_services=["agent-director-" + provider]))
                with self.assertRaisesRegex(ValueError, "没有升降"):
                    director.direct(cfg, "向上悬浮，再回落")
                director.direct(cfg, "旋转，不要起跳")
                director.direct(cfg, "小跳", feedback="取消小跳，只旋转")
            obj["take"]["score"].insert(1, dict(obj["take"]["score"][0], t=.5, lift=60))
            director.direct(cfg, "向上悬浮，再回落")

    def test_deepseek_revision_uses_original_route_and_separate_consent(self):
        post = self.enterContext(patch.object(llm.requests, "post"))
        response = post.return_value.__enter__.return_value
        response.status_code = 200
        response.headers = {"Content-Type": "application/json"}
        response.json.return_value = self.reply(llm.DEEPSEEK.model)
        key = web._start_svg_job(brief(provider="deepseek", approved_services=["agent-director-deepseek"]))["id"]
        self.wait(key, "awaiting-review")
        change = dict(action="check", version=1, feedback="最后停稳", cloud_consent=True)
        with self.assertRaisesRegex(ValueError, "授权"):
            web._agent_continue(key, dict(change, approved_services=["agent-director-deepseek"]))
        self.assertEqual(post.call_count, 1)
        web._agent_continue(key, dict(change, approved_services=["agent-revise-deepseek"]))
        self.assertEqual(self.wait(key, "awaiting-review")["review_version"], 2)
        web._agent_continue(key, dict(action="approve", version=2))
        ev = read_json(Path(self.wait(key, "ok")["out_mp4"]).parent / "evidence.json")
        self.assertEqual(ev["agent"]["backend"], "deepseek")
        self.assertEqual(ev["agent"]["actual_model"], llm.DEEPSEEK.model)
        self.assertEqual([call.args[0] for call in post.call_args_list], [llm.DEEPSEEK.endpoint] * 2)
        content = json.loads(post.call_args.kwargs["data"])["messages"][-1]["content"]
        self.assertIn("最后停稳", content)
        self.assertIn('"previous_take":{', content)

    @patch.object(director, "invoke", side_effect=lambda _, **kw: sample())
    def test_legacy_review_can_still_edit_and_approve_without_a_model(self, invoke):
        key = web._start_svg_job(brief())["id"]
        self.wait(key, "awaiting-review")
        web._JOBS[key]["settings"].pop("provider")
        with self.assertRaisesRegex(ValueError, "旧版"):
            web._agent_continue(key, dict(action="check", version=1, feedback="微调"))
        take = read_json(web._agent_asset(key, 1, "take.json"))
        take["score"][1]["gesture"] = .25
        web._agent_continue(key, dict(action="check", version=1, take=take))
        self.assertEqual(self.wait(key, "awaiting-review")["review_version"], 2)
        web._agent_continue(key, dict(action="approve", version=2))
        self.wait(key, "ok")
        invoke.assert_called_once()

    def test_revision_preflight_bound_to_original_provider(self):
        for provider in ("local","deepseek","openrouter",None):
            cfg = {"planner":"agent", "provider":provider}
            job = web._JOBS["key"] = dict(settings=cfg, status="awaiting-review", review_version=1)
            if not provider:
                with self.assertRaisesRegex(ValueError, "旧版"):
                    web._agent_continue("key",dict(action="preflight",version=1))
                continue
            check = web._agent_continue("key",dict(action="preflight",version=1))
            self.assertEqual([s["id"] for s in check["services"]],
                             [] if provider=="local" else ["agent-revise-"+provider])
            self.assertEqual(job["status"],"awaiting-review")
            if provider!="local":
                with patch.dict(os.environ, {llm.route_for(provider).key:""}):
                    with self.assertRaisesRegex(ValueError, r"\.env"):
                        web._agent_continue("key",dict(action="check",version=1,feedback="快一点",
                          cloud_consent=True,approved_services=["agent-revise-"+provider]))

    def test_local_feedback_and_file_approval_never_use_cloud(self):
        with patch.object(local_model, "_request", return_value=self.reply(local_model.MODEL)) as local, \
                patch.object(llm.requests, "post") as post:
            key = web._start_svg_job(brief(provider="local",cloud_consent=False,approved_services=[]))["id"]
            self.wait(key,"awaiting-review")
            web._agent_continue(key,dict(action="check",version=1,feedback="再转一点"))
            self.assertEqual(self.wait(key,"awaiting-review")["review_version"],2)
            self.assertIn("再转一点",local.call_args.args[0]["messages"][-1]["content"])
            web._agent_continue(key,dict(action="approve",version=2))
            done = self.wait(key,"ok")
            ev = read_json(Path(done["out_mp4"]).parent/"evidence.json")
            self.assertEqual(ev["agent"]["actual_model"],local_model.MODEL)
            self.assertEqual(ev["cloud_services"],[])
            post.assert_not_called()
            self.assertEqual(local.call_count,2)

    def test_no_untrusted_assets_or_unbounded_zoom(self):
        cfg = svg_task.validate(brief())
        for path in ("file.svg", "builtin:../../private", "https://invalid.example/"):
            obj = sample()[0]["take"]
            obj["layers"][0]["asset"] = path
            with self.assertRaises(ValueError):
                director.validate_take(obj, cfg, director.preset("object"))
        obj = sample()[0]["take"]
        obj["score"][0]["zoom"] = 20
        with self.assertRaises(ValueError):
            director.validate_take(obj,cfg,director.preset("object"))

    @patch.object(director, "invoke", side_effect=lambda _, **kw: sample())
    def test_preview_edit_approval_and_sandbox(self, invoke):
        key = web._start_svg_job(brief())["id"]
        first = self.wait(key, "awaiting-review")
        self.assertNotIn("mp4_url", first)
        info = web._agent_continue(key, dict(action="preflight", version=1))
        self.assertEqual(info["services"][0]["id"], "agent-revise-openrouter")
        with self.assertRaisesRegex(ValueError, "切换"):
            web._agent_continue(key, dict(action="check", provider="local", version=1, feedback="改"))
        with self.assertRaisesRegex(ValueError, "授权"):
            web._agent_continue(key, dict(action="check", version=1, feedback="改", cloud_consent=True,
                                          approved_services=["agent-revise-deepseek"]))
        prompt = invoke.call_args.args[0]
        for word in ["SKILL.md", "LAST-LIGHT", "旋转"]:
            self.assertIn(word, prompt)
        for word in ["private-name", "image_b64", "<svg", "api_key", str(self.root)]:
            self.assertNotIn(word, prompt)
        for name in flow.FILES:
            self.assertTrue(web._agent_asset(key, 1, name).stat().st_size)
        for name in ("state.json", "actor.svg", "../../.env", "director.json"):
            self.assertIsNone(web._agent_asset(key, 1, name))
        self.assertIsNone(web._agent_asset(key, 2, "take.json"))
        rig = read_json(web._agent_asset(key, 1, "rig.json"))
        take = read_json(web._agent_asset(key, 1, "take.json"))
        old = copy.deepcopy(take)
        take["score"][1]["gesture"] = .5
        rig["amplitude"] = .65
        with self.assertRaisesRegex(ValueError, "授权"):
            web._agent_continue(key, dict(action="check", version=1, feedback="改"))
        web._agent_continue(key, dict(action="check", version=1, rig=rig, take=take))
        self.assertEqual(self.wait(key, "awaiting-review")["review_version"], 2)
        self.assertEqual(invoke.call_count, 1)
        self.assertEqual(read_json(web._agent_asset(key, 1, "take.json")), old)
        self.assertEqual(read_json(web._agent_asset(key, 2, "take.json")), take)
        with self.assertRaisesRegex(ValueError, "版本"):
            web._agent_continue(key, dict(action="approve", version=1))
        web._agent_continue(key, dict(action="check",version=2,feedback="再快一点",
                                      cloud_consent=True, approved_services=["agent-revise-openrouter"]))
        self.assertEqual(self.wait(key, "awaiting-review")["review_version"], 3)
        self.assertIn("再快一点", invoke.call_args.args[0])
        self.assertEqual(invoke.call_args.kwargs["provider"], "openrouter")
        path = web._agent_asset(key, 3, "take.json")
        before = path.read_bytes()
        path.write_bytes(before+b"\n")
        web._agent_continue(key, dict(action="approve", version=3))
        self.assertIn("finish",self.wait(key, "awaiting-review")["error"])
        path.write_bytes(before)
        web._agent_continue(key, dict(action="approve", version=3))
        done = self.wait(key, "ok")
        self.assertTrue(Path(done["out_mp4"]).is_file())
        state = read_json(path.parent/"state.json")
        self.assertEqual(state["reviewed_inputs"],state["film_inputs"])
        self.assertEqual(state["mode"],"approved")

    @patch.object(director, "invoke", side_effect=lambda _, **kw: sample())
    def test_one_shot(self, _):
        key = web._start_svg_job(brief(auto=True,aspect="1:1"))["id"]
        result = self.wait(key, "ok")
        ev = read_json(Path(result["out_mp4"]).parent/"evidence.json")
        self.assertEqual(ev["cli"]["mode"], "auto")
        self.assertIsNone(web._agent_asset(key, 1, "action-check.mp4"))
        self.assertEqual(ev["total_frames"], 24)

    def test_same_model_correction_with_local_diagnostics(self):
        for provider in director.PROVIDERS:
            invalid, route = sample()
            invalid["take"]["bone_tracks"] = {"hair_tip": [[0, 0], [1, 10]]}
            with patch.object(director, "invoke", side_effect=[(invalid, route), sample()]) as invoke:
                key = web._start_svg_job(brief(provider=provider, auto=True,
                                               approved_services=["agent-director-"+provider]))["id"]
                result = self.wait(key, "ok")
            directory = Path(result["out_mp4"]).parent
            diagnostic, = (directory/"diagnostics").glob("*.json")
            data = read_json(diagnostic)
            self.assertEqual(json.loads(data["script"]), invalid)
            self.assertIn("hair_tip", data["error"])
            self.assertFalse(diagnostic.stat().st_mode & 0o077)
            self.assertIsNone(web._agent_asset(key, 1, diagnostic.name))
            self.assertEqual([c.kwargs["provider"] for c in invoke.call_args_list], [provider]*2)
            prompt = invoke.call_args.args[0]
            self.assertIn("未知关节 hair_tip", prompt)
            for forbidden in ("image_b64", "private-name", "test-router", "test-direct", "<svg"):
                self.assertNotIn(forbidden, prompt)
            self.assertEqual(read_json(directory/"evidence.json")["agent"]["attempts"], 2)

    def test_failed_corrections_preserve_each_attempt_and_stop(self):
        invalid, route = sample()
        invalid["take"]["score"][-1]["t"] = 2
        with patch.object(director, "invoke", return_value=(invalid, route)) as invoke:
            key = web._start_svg_job(brief())["id"]
            job = self.wait(key, "failed")
        self.assertEqual(invoke.call_count, 2)
        self.assertIn("实际为 2 秒，需要 1 秒", job["error"])
        self.assertEqual(len(list((self.root/"studio_jobs"/key/"diagnostics").glob("*.json"))), 2)
        self.assertNotIn("script", job)

    def test_invalid_json_corrected_but_receipt_errors_are_terminal(self):
        cfg = svg_task.validate(brief(provider="local"))
        bad = self.reply(local_model.MODEL)
        bad["choices"][0]["message"]["content"] = "{"
        with patch.object(local_model, "_request", side_effect=[bad,self.reply(local_model.MODEL)]):
            _, route = director.direct(cfg, "旋转")
            self.assertIn("JSON", route["corrections"][0])
        with patch.object(local_model, "_request", return_value=self.reply("unexpected")) as request:
            with self.assertRaisesRegex(ValueError,"回执"):
                director.direct(cfg,"旋转")
            request.assert_called_once()

    def test_all_backgrounds_are_host_controlled_and_fields_are_specific(self):
        for provider in director.PROVIDERS:
            for name in ("skill","studio","dark","mountain","transparent"):
                cfg = svg_task.validate(brief(provider=provider,background=name,
                                               approved_services=["agent-director-"+provider]))
                take = sample()[0]["take"]
                take.update(background="ignored", audio="score")
                spec = director.validate_take(take,cfg,director.preset("object"))
                self.assertEqual((spec["background"],spec["audio"]), (name,"none"))
                self.assertEqual(len(spec["layers"]) > 1,name == "mountain")
        for field, actual in (("zoom",3),("lift",700),("camera",2200)):
            take = sample()[0]["take"]
            take["score"][1][field] = actual
            with self.assertRaisesRegex(ValueError, field+" 实际为 "+str(actual)):
                director.validate_take(take,cfg,director.preset("object"))
        with self.assertRaisesRegex(ValueError,"仅适用"):
            svg_task.validate(brief(planner="local",background="skill"))

    def test_correction_does_not_echo_credentials_or_fitted_coordinates(self):
        rig = director.preset("human")
        rig["hair_layers"] = {"face": ["private-name"], "back": ["hair"]}
        rig["bones"]["fore_shin"]["end"][1] = .983218
        rejected, route = sample()
        rejected["direction"] = "test-direct Bearer private-value"
        rejected["take"]["score"][-1]["t"] = 2
        cfg = svg_task.validate(brief(kind="human"))
        failures = []
        with patch.object(director, "invoke",side_effect=[(rejected,route),sample()]) as invoke:
            take,_ = director.direct(cfg,"旋转",rig,on_invalid=lambda *args: failures.append(args))
        self.assertEqual(take["foot_anchor"], .983218)
        for secret in ("test-direct","private-value","private-name","0.983218"):
            self.assertNotIn(secret,invoke.call_args.args[0])
            self.assertNotIn(secret,failures[0][2])
