"""Cloud-only entry points must stop before consuming inputs or starting jobs."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from studio_app import cloud_config, creative, llm, paper_portrait, rig_service, svg_task, web
from studio_app import settings


class CloudConfigTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for context in (patch.dict(os.environ, {}, clear=True), patch.object(settings, "ROOT", self.root),
                        patch.object(web, "RUNS_ROOT", self.root), patch.object(web, "_JOBS", {}),
                        patch.object(web.threading.Thread, "start", side_effect=AssertionError("worker started")),
                        patch("requests.sessions.Session.request", side_effect=AssertionError("external request"))):
            context.start()
            self.addCleanup(context.stop)

    def test_absent_env_blocks_generation_creative_and_portrait_before_upload(self):
        settings.load_env()
        msg = r"\.env.*OPENROUTER_API_KEY.*重启"
        regular = dict(topic="test", tts="edge", cloud_consent=True, approved_services=["director","edge"])
        art = dict(topic="test", preset="paper", provider="OpenRouter", cloud_consent=True)
        for report in [web._preflight(regular), creative.preflight(art),
                       creative.preflight(dict(art, portrait=True))]:
            self.assertRegex(report["errors"][0], msg)
        with self.assertRaisesRegex(ValueError, msg):
            web._start_generate_job(regular)
        with self.assertRaisesRegex(ValueError, msg):
            web._start_svg_job(art, creative_mode=True)
        with self.assertRaisesRegex(ValueError, msg):
            paper_portrait.start(art)
        with self.assertRaisesRegex(RuntimeError, msg):
            llm.require_model_key()
        with self.assertRaisesRegex(rig_service.RigUnavailable, r"\.env.*OPENAI_API_KEY"):
            rig_service.analyze_api(b"unused", "openai", True)
        self.assertFalse(web._JOBS)
        self.assertFalse(list(self.root.iterdir()))

    def test_configured_env_supports_only_the_selected_services(self):
        token = "example-test-key"
        (self.root / ".env").write_text("OPENROUTER_API_KEY=" + token + "\n")
        settings.load_env()
        regular = dict(image_mode="original", tts="edge", has_image=True)
        for report in (creative.preflight(dict(provider="OpenRouter")), web._preflight(regular)):
            self.assertFalse(report["errors"])
            self.assertNotIn(token, json.dumps(report))
        result = web._preflight(dict(regular, image_mode="illustrate_svg", tts="minimax"))
        self.assertEqual(len(result["errors"]), 2)
        self.assertIn("QIANFAN_API_KEY", result["errors"][0])
        self.assertIn("MINIMAX_API_KEY", result["errors"][1])
        self.assertNotIn(token, json.dumps(result))

    def test_no_keys_needed_for_offline_svg(self):
        with patch("studio_app.local_model.prerequisites", return_value=[]), \
                patch("motion.metal.prerequisites", return_value=[]):
            info = svg_task.preflight(dict(image_name="a.png", topic="test", duration=3,
                                           engine="mlx-q8", recognizer="local", planner="local"))
        self.assertEqual(info, dict(services=[], errors=[]))

    def test_minimax_region_for_generation_and_speech_changes(self):
        from studio_app import tts
        for region, hostname in (("", "api.minimax.cn"), ("cn", "api.minimax.cn"),
                                 ("intl", "api.minimax.io"), (" INTL ", "api.minimax.io")):
            with self.subTest(region=region), patch.dict(os.environ, MINIMAX_REGION=region,
                    MINIMAX_API_KEY="example-test-key"), patch("requests.post") as post:
                post.return_value.__enter__.return_value.status_code = 302
                with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
                    tts.synthesize_minimax("test", self.root / "generation.wav")
                self.assertEqual(post.call_count, 1)
                call = post.call_args
                self.assertEqual(call.args[0], f"https://{hostname}/v1/t2a_v2")
                self.assertIs(call.kwargs["allow_redirects"], False)
                self.assertIs(call.kwargs["json"]["stream"], True)
                self.assertEqual(call.kwargs["json"]["model"], tts.MINIMAX_MODEL)

    def test_bad_region_blocks_only_minimax_before_network(self):
        from studio_app import tts

        (self.root / ".env").write_text("MINIMAX_API_KEY=example-test-key\nMINIMAX_REGION=typo\n"
                                        "OPENROUTER_API_KEY=example-test-key\n")
        settings.load_env()
        self.assertIn("MINIMAX_REGION", web._preflight({"tts": "minimax"})["errors"][0])
        self.assertFalse(web._preflight({"tts": "edge"})["errors"])
        self.assertIn("MINIMAX_REGION", str(web._preflight(dict(edit=True, edit_kind="speech",
                      tts="minimax", voice=tts.MINIMAX_DEFAULT_VOICE, text="test"))["errors"]))
        with self.assertRaisesRegex(ValueError, "MINIMAX_REGION"):
            tts.synthesize_minimax("test", self.root / "generation.wav")

    def test_placeholder_and_seedream_preflight(self):
        for value in ("", "   ", "your_api_key", "replace_me", "sk-...", "bad key"):
            with self.subTest(value=value), patch.dict(os.environ, OPENROUTER_API_KEY=value):
                self.assertTrue(creative.preflight(dict(provider="OpenRouter"))["errors"])
        report = svg_task.preflight(dict(duration=3, topic="test", image_name="a.png",
                                         stylize=True, engine="qianfan", planner="openrouter"))
        self.assertEqual([s["id"] for s in report["services"]], ["svg-seedream","svg-qianfan","svg-director"])
        self.assertIn("OPENROUTER_API_KEY", " ".join(report["errors"]))

    def test_no_local_creative_and_no_silent_rerouting(self):
        for provider in ("local", None, "another-service"):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                creative.preflight(dict(provider=provider))
            with self.assertRaises(ValueError):
                creative.validate(dict(provider=provider, cloud_consent=True))
            with self.assertRaisesRegex(ValueError, "仅支持 OpenRouter"):
                web._preflight(dict(provider=provider, tts="edge"))
