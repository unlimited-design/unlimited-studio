"""Local routing, planning and codegen contracts. No model calls."""
from pathlib import Path
import unittest
from unittest.mock import patch

from studio_app.codegen import build_shot_codegen_prompt
from studio_app.diagram import demonstration, interaction_checks
from studio_app.pipeline import _track_spec
from studio_app.planner import plan_storyboard
from studio_app.scene_vision import scene_route_mode


class ContinuityTests(unittest.TestCase):
    def test_selective_routes(self):
        img = Path("art.png")
        for topic, expected in (
            ("照片中台球慢慢滚进角袋，其他球留在原位", "photo_multi_object"),
            ("小熊把帆船放到池塘里，又从桥的另一边捞起它", "storybook_layered"),
            ("两人从岔路各自出发，把画分别送到两扇窗", "storybook_layered"),
            ("让这个人站在广场上用右手挥两下，脚别挪", None),
            ("人站在门前挥手，不重绘", None),
            ("让这个人边走边挥手", None),
            ("让这个人站在门口不要挥手", None),
            ("解释如何分别画各个分量，再合成波形", None),
            ("保留原照，红球入袋", None),
            ("手提袋放进柜子", None),
        ):
            with self.subTest(topic=topic):
                self.assertEqual(scene_route_mode(topic, img), expected)
                self.assertIsNone(scene_route_mode(topic, None))

    def plan(self, topic, mode, count=None):
        beats = [dict(narration=t, anchor_words=[t[:2]], visual_brief=t, use_input_image=True)
                 for t in ("种下一颗种子", "长成一棵小树")]
        data = dict(title="窗前", theme=dict(bg="#fff", text="#000"), shots=beats,
                    shared_rig={"needed": True}, continuity_request="ignored", standing_wave=True,
                    turn_taking=True, demonstration={"kind": "ignored"}, measured_event="ignored")
        with patch("studio_app.planner.chat_json", return_value=(data, {})):
            return plan_storyboard(topic, has_image=mode != "none", image_mode=mode,
                                   image_meta={"characters": ["fox"]}, shot_count=count)[0]

    def test_one_program_for_one_event(self):
        for topic, mode in (("绘本故事，两段时间用同一构图", "none"),
                            ("分屏同时停住，再回放", "storybook_layered")):
            plan = self.plan(topic, mode)
            shot, = plan["shots"]
            self.assertFalse(plan["shared_rig"]["needed"])
            self.assertFalse(shot["use_input_image"])
            self.assertEqual(shot["narration"], "种下一颗种子长成一棵小树")
            self.assertEqual(shot["anchor_words"], ["种下", "长成"])
            prompt = build_shot_codegen_prompt(plan=plan, shot=shot, shot_index=0, total_shots=1,
                                                duration=10, anchors={}, safe_area={}, assets_summary={})
            self.assertIn(topic, prompt[-1]["content"])
            self.assertNotIn("standing_wave", plan)

    def test_preserve_explicit_shots_and_unrelated_prompts(self):
        for topic, mode, count in (("童话分屏", "storybook_layered", 2),
                                   ("分屏对比电路", "none", None),
                                   ("保留原照拍摄两段时间", "cutout", None)):
            plan = self.plan(topic, mode, count)
            self.assertEqual(len(plan["shots"]), 2)
            self.assertTrue(plan["shared_rig"]["needed"])
            self.assertNotIn("continuity_request", plan)
            self.assertNotIn("turn_taking", plan)
            self.assertNotIn("demonstration", plan)

    def test_semantic_checks_are_opt_in_for_new_plans(self):
        self.assertEqual(interaction_checks("蓝球落地反弹入筐"), ["bounce"])
        self.assertEqual(interaction_checks("左钩吊起箱，右钩同时放箱，最后放到对面"), ["unhook"])
        self.assertEqual(interaction_checks("球不要弹地，直接进筐"), [])
        self.assertEqual(interaction_checks("双钩放稳箱子但不脱钩"), [])
        shot = dict(tracks={"ball": "move"})
        plan = dict(diagram={"request": "蓝球落地反弹"})
        self.assertNotIn("interactions", _track_spec(plan, shot))
        plan["diagram"]["interactions"] = ["bounce"]
        self.assertEqual(_track_spec(plan, shot)["interactions"], ["bounce"])

    def prompt(self, plan, index=0):
        return build_shot_codegen_prompt(
            plan=plan, shot=plan["shots"][index], shot_index=index, total_shots=len(plan["shots"]),
            duration=10, anchors={}, safe_area={}, assets_summary={},
        )[-1]["content"]

    def test_linked_views_share_one_program_unless_explicit_shots(self):
        topic = "叠加三倍频分量，同步画合成波形与频谱"
        plan = self.plan(topic, "none")
        self.assertEqual(len(plan["shots"]), 1)
        self.assertFalse(plan["shared_rig"]["needed"])
        self.assertEqual(plan["demonstration"], {"kind": "synthesis", "request": topic})
        self.assertIn("abs(a[k])", self.prompt(plan))
        self.assertEqual(len(self.plan(topic, "none", 2)["shots"]), 2)
        self.assertNotIn("demonstration", self.plan(topic, "cutout"))
        self.assertIsNone(demonstration("分析声音频谱，分别显示各个分量"))

    def test_explanation_on_last_shot_only(self):
        for topic, phrase in (("音叉振动，轻触水面", "水纹只是"), ("虹吸两端的液面同高", "管顶高点")):
            plan = self.plan(topic, "none")
            self.assertNotIn(phrase, self.prompt(plan, 0))
            self.assertIn(phrase, self.prompt(plan, 1))

        for topic in ("音叉振动，不要碰水面", "水泵把水从低液面经软管送到高处", "虹吸中保持水位差"):
            self.assertIsNone(demonstration(topic))

    def test_measured_events_require_the_original_action_and_shared_clock(self):
        for topic, kind, marker in [
            ("用小槌敲一下音叉，振动后轻触水面", "strike", "waterline"),
            ("绘本，春秋两段时间。摘下果实把种子送给邻居", "gift", "giverPalm"),
        ]:
            plan = self.plan(topic, "none")
            shot, = plan["shots"]
            self.assertEqual(_track_spec(plan, shot)["interactions"], [kind])
            self.assertIn(marker, self.prompt(plan))
            self.assertNotIn("measured_event", self.plan(topic, "none", 2))
        for other in ("音叉振动轻触水面", "不要敲击音叉，振动时轻触水面",
                      "绘本两段时间，摘下果实邮寄送给朋友"):
            self.assertNotIn("measured_event", self.plan(other, "none"))

    def test_open_lamp_paths_keep_the_existing_diagram_tracks(self):
        topic = "串联和并联对比，各断开一盏灯"
        def plan(text):
            shot = dict(narration="取下一盏灯", anchor_words=["取下"], visual_brief="灯", tracks={"lamp": "move"})
            data = dict(title="回路", theme=dict(bg="#fff", text="#000"), shots=[shot], shared_rig={"needed":False})
            with patch("studio_app.planner.chat_json", return_value=(data, {})):
                return plan_storyboard(text, has_image=True, image_mode="diagram")[0]
        measured = plan(topic)
        self.assertEqual(_track_spec(measured, measured["shots"][0]),
                         dict(roles={"lamp":"move"}, contacts=[], interactions=["branches"]))
        self.assertIn("liveFlow", self.prompt(measured))
        self.assertNotIn("measured_event", plan(topic + "，不要画箭头"))

    def test_distinct_turns_only_for_requested_handoff(self):
        topic = "回放同一阵风。两个人轮流放飞风筝"
        plan = self.plan(topic, "storybook_layered")
        self.assertTrue(plan["turn_taking"])
        self.assertIn("短暂共握", self.prompt(plan))
        for other in (topic.replace("轮流", "不要轮流"), topic.replace("轮流放飞", "一起放飞")):
            self.assertNotIn("turn_taking", self.plan(other, "storybook_layered"))

    def test_departure_and_passing_are_conditional(self):
        boats = "两艘木船先向右驶出，拉开距离后第二艘跟上"
        carts = "两车交错，空推车从载货车前方经过，最后各自停稳"
        self.assertEqual(interaction_checks(boats), ["departure"])
        self.assertEqual(interaction_checks(carts), ["passing"])
        for other in (boats + "，不要画水纹", boats + "，镜头跟随", "两艘船同时驶向远方",
                      carts + "，不滚动", "两车交错停稳", "两车不要交错，从前方经过并分开"):
            self.assertEqual(interaction_checks(other), [])

    def test_split_pass_replans_instead_of_dropping_checks(self):
        topic = "两辆推车交错，空车从前方经过，各自停稳"

        def reply(count):
            return dict(title="交错", theme={"bg": "#fff", "text": "#000"},
                        shots=[dict(narration="两车停稳", anchor_words=["停稳"], visual_brief="交错",
                                    use_input_image=False, tracks={"a": "move", "b": "move"}, contacts=[])
                               for _ in range(count)], shared_rig={"needed": False}), {}

        with patch("studio_app.planner.chat_json", side_effect=[reply(2), reply(1), reply(2)]) as draw:
            plan, _ = plan_storyboard(topic, has_image=True, image_mode="photo_multi_object")
            self.assertEqual(draw.call_count, 2)
            self.assertIn("只允许一个 shot", draw.call_args.kwargs["messages"][-1]["content"])
            self.assertEqual(plan["diagram"]["interactions"], ["passing"])
            self.assertIn("nearWheel", self.prompt(plan))
            multi, _ = plan_storyboard(topic, has_image=True, image_mode="photo_multi_object", shot_count=2)
            self.assertEqual(len(multi["shots"]), 2)
            self.assertNotIn("interactions", multi["diagram"])
