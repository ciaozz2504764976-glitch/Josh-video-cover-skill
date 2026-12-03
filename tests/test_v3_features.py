import argparse
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import codex_showcase_prompt_builder as builder
import cover_ledger as ledger
import cover_series as series
import cover_workflow_state as workflow
import transcribe


SRT = """1
00:00:00,000 --> 00:00:02,500
Skill、Agent、MCP，这些词你是不是也越听越懵？

2
00:00:02,500 --> 00:00:06,000
这段讲解动画是我做的。

3
00:00:21,000 --> 00:00:24,000
第一步，先拆讲解逻辑。
"""


class Home(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_home = os.environ.get("VIDEO_COVER_HOME")
        os.environ["VIDEO_COVER_HOME"] = str(self.root / "home")

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("VIDEO_COVER_HOME", None)
        else:
            os.environ["VIDEO_COVER_HOME"] = self.old_home
        self.temp.cleanup()

    def image(self, name):
        path = self.root / name
        path.write_bytes(b"image-" + name.encode())
        return path

    def quiet(self, func, *args):
        with redirect_stdout(io.StringIO()) as out:
            func(*args)
        return out.getvalue()


class TranscriptTests(Home):
    def test_srt_opening_uses_first_seconds(self):
        segments = transcribe.parse_srt("﻿" + SRT)
        self.assertEqual(len(segments), 3)
        self.assertEqual(segments[2]["start"], 21.0)
        opening = "".join(transcribe.opening_from_segments(segments, opening_seconds=15))
        self.assertTrue(opening.startswith("Skill、Agent、MCP"))
        self.assertNotIn("第一步", opening)

    def test_script_cleaning_drops_headings_and_stage_directions(self):
        text = "# 口播录音稿\n## 约 10s\n【画面：开场】口播：复杂概念越听越懵？\n- 一条指令做成科普视频。\n| 表格 | 行 |\n"
        lines = transcribe.clean_script(text)
        self.assertEqual(lines, ["复杂概念越听越懵？", "一条指令做成科普视频。"])

    def test_cli_prefers_script_then_srt_and_writes_opening(self):
        srt = self.root / "video.srt"
        srt.write_text(SRT, encoding="utf-8")
        video = self.root / "video.mp4"
        video.write_bytes(b"video")
        args = argparse.Namespace(
            video=str(video), script="", srt="", out_dir=str(self.root / "t"), whisper_model="",
            language="zh", opening_seconds=15.0, max_opening_chars=60,
        )
        payload = self.quiet(transcribe.build_transcript, args)
        data = json.loads((self.root / "t" / "transcript.json").read_text(encoding="utf-8"))
        self.assertEqual(data["source"], "srt")
        self.assertIn("越听越懵", data["opening"])
        self.assertIn("口播开头", payload)

    def test_missing_whisper_explains_instead_of_installing(self):
        video = self.root / "silent.mp4"
        video.write_bytes(b"video")
        args = argparse.Namespace(
            video=str(video), script="", srt="", out_dir=str(self.root / "t2"), whisper_model=str(self.root / "missing.bin"),
            language="zh", opening_seconds=15.0, max_opening_chars=60,
        )
        old_default = transcribe.DEFAULT_WHISPER_MODEL
        old_env = os.environ.pop("WHISPER_MODEL", None)
        transcribe.DEFAULT_WHISPER_MODEL = str(self.root / "nope.bin")
        try:
            with self.assertRaises(SystemExit) as raised:
                transcribe.build_transcript(args)
        finally:
            transcribe.DEFAULT_WHISPER_MODEL = old_default
            if old_env is not None:
                os.environ["WHISPER_MODEL"] = old_env
        self.assertIn("whisper", str(raised.exception))


class SeriesAndBuilderTests(Home):
    def register_series(self):
        seed = {
            "_comment": "ignored",
            "id": "paper-test",
            "name": "测试系列",
            "look": "warm paper and ink",
            "main_text": "heavy black ink",
            "accent_text": "cobalt blue",
            "accent_mark": "one red crayon underline",
            "stamp_text": "系列名",
            "person_style": "as a die-cut cutout with a white border",
            "references": {"3:4": ["old-3x4.png"], "4:3": ["old-4x3.png"]},
        }
        self.image("old-3x4.png")
        self.image("old-4x3.png")
        seed_path = self.root / "seed.json"
        seed_path.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        portrait = self.image("me.jpg")
        args = series.build_parser().parse_args(["register", "--from-json", str(seed_path), "--portrait", str(portrait)])
        self.quiet(args.func, args)
        return series.load_series("paper-test")

    def make_job(self, analysis_extra=None, lines=("复杂概念", "一条指令做成", "科普视频")):
        video = self.image("video.mp4")
        job = self.root / "cover_job.json"
        self.quiet(workflow.command_init, argparse.Namespace(job=str(job), video=str(video)))
        analysis = {
            "content_summary": "一条指令做讲解视频",
            "spoken_opening": "这些词你是不是也越听越懵？",
            "transcript_source": "script",
            "hero_object": "a plain mustard-yellow hardcover handbook",
            "hero_action": "holds the handbook up toward the viewer",
            "evidence_object": "a short film strip",
            "series": "paper-test",
            "has_real_person": True,
            "portrait_frame_quality": "poor",
            "cover_scenes": [
                {"id": "A_hold", "label": "举着", "scene": "The presenter on the right holds up the handbook."},
                {"id": "B_point", "label": "指着", "scene": "The handbook is big in the foreground; the presenter points at it.",
                 "landscape_scene": "Title left, presenter right pointing at the handbook."},
            ],
        }
        analysis.update(analysis_extra or {})
        path = self.root / "analysis.json"
        path.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
        self.quiet(workflow.command_record_analysis, argparse.Namespace(job=str(job), analysis=str(path)))
        self.quiet(workflow.command_choose_person, argparse.Namespace(
            job=str(job), mode="uploaded-photo", portrait="", pose_reference="", series="paper-test"))
        self.quiet(workflow.command_choose_title, argparse.Namespace(
            job=str(job), title="", hook="", subtitle="", line=list(lines), accent_line=0, source="opening", tricky=""))
        return job, path

    def build(self, job, analysis, ratio="3:4", out="covers"):
        args = argparse.Namespace(
            analysis=str(analysis), job=str(job), title="", hook="", subtitle="", person_mode="auto", portrait="",
            pose_reference="", ratio=ratio, engine="image2", dreamina_model="auto", dreamina_mode="recipe-direct",
            dreamina_use_selected_cover=True, dreamina_resolution="2k", style_profile="auto", series="",
            style_reference=[], content_reference=[], source_cover="", source_route="", routes=[], vertical_count=2,
            landscape_variants="thumbnail", exact_aspect_ratio=False, out=str(self.root / out),
        )
        self.quiet(builder.build_requests, args)
        return json.loads((self.root / out / "cover_requests.json").read_text(encoding="utf-8"))

    def test_register_copies_files_and_ignores_comment_keys(self):
        data = self.register_series()
        self.assertNotIn("_comment", data)
        self.assertEqual(len(data["references"]["3:4"]), 1)
        self.assertTrue(Path(data["references"]["3:4"][0]).exists())
        self.assertTrue(Path(data["portrait"]).exists())
        self.assertTrue(data["references"]["3:4"][0].startswith(str((self.root / "home").resolve())))

    def test_add_reference_puts_newest_first(self):
        self.register_series()
        newer = self.image("new-3x4.png")
        args = series.build_parser().parse_args(["add-reference", "--id", "paper-test", "--ratio", "3:4", "--image", str(newer)])
        self.quiet(args.func, args)
        first = series.load_series("paper-test")["references"]["3:4"][0]
        self.assertEqual(Path(first).read_bytes(), newer.read_bytes())

    def test_record_analysis_requires_spoken_opening(self):
        self.register_series()
        video = self.image("v.mp4")
        job = self.root / "job2.json"
        self.quiet(workflow.command_init, argparse.Namespace(job=str(job), video=str(video)))
        path = self.root / "a2.json"
        path.write_text(json.dumps({"has_real_person": False}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            workflow.command_record_analysis(argparse.Namespace(job=str(job), analysis=str(path)))
        path.write_text(json.dumps({"has_real_person": False, "transcript_source": "none"}), encoding="utf-8")
        self.quiet(workflow.command_record_analysis, argparse.Namespace(job=str(job), analysis=str(path)))

    def test_series_scene_prompt_for_vertical(self):
        data = self.register_series()
        job, analysis = self.make_job()
        manifest = self.build(job, analysis)
        self.assertEqual([item["name"] for item in manifest["routes"]], ["A_hold", "B_point"])
        route = manifest["routes"][0]
        self.assertEqual(route["prompt_style"], "concrete_scene")
        self.assertEqual(route["reference_roles"][:2], ["style_reference", "identity_reference"])
        self.assertEqual(route["reference_images"][0], data["references"]["3:4"][0])
        prompt = route["prompt"]
        self.assertIn("part of the same series as Image 1", prompt)
        self.assertIn("- Line 1, heavy black ink: 「复杂概念」", prompt)
        self.assertIn("- Line 3, cobalt blue, the largest line, with one red crayon underline: 「科普视频」", prompt)
        self.assertIn("「系列名」", prompt)
        self.assertIn("especially 概", prompt)
        self.assertIn("概 = 木 on the left, 既 on the right", prompt)
        self.assertIn("presenter from Image 2", prompt)
        self.assertIn("holds the handbook up toward the viewer", prompt)
        self.assertIn("240px wide", prompt)
        self.assertIn("49", prompt)
        checks = " ".join(manifest["review_contract"]["must_check"])
        for phrase in ("240px", "points at", "screenshot", "49"):
            self.assertIn(phrase, checks)

    def test_series_landscape_continues_selected_scene(self):
        self.register_series()
        job, analysis = self.make_job()
        self.build(job, analysis)
        chosen = self.image("chosen.png")
        self.quiet(workflow.command_register_candidate, argparse.Namespace(
            job=str(job), ratio="3:4", route="B_point", image=str(chosen), manifest=""))
        self.quiet(workflow.command_select_vertical, argparse.Namespace(job=str(job), image="", route="B_point"))
        manifest = self.build(job, analysis, ratio="4:3", out="landscape")
        self.assertEqual([item["name"] for item in manifest["routes"]], ["B_point__thumbnail"])
        route = manifest["routes"][0]
        self.assertEqual(route["reference_roles"], ["style_reference", "identity_reference", "selected_vertical_reference"])
        self.assertIn("Title left, presenter right pointing", route["prompt"])
        self.assertIn("50-60% of the whole canvas", route["prompt"])
        self.assertIn("continuation of the selected vertical cover in Image 3", route["prompt"])

    def test_lines_drive_primary_copy_for_legacy_prompt(self):
        lines = [{"text": "一张自拍", "role": "main"}, {"text": "表情包", "role": "accent"}]
        self.assertEqual(builder.choose_primary_copy("一张自拍", "表情包", lines)["primary"], "表情包")
        self.assertEqual(builder.copy_lines({"title": "A", "hook": "B"})[-1], {"text": "B", "role": "accent"})

    def test_next_lists_pending_routes_with_reference_order(self):
        self.register_series()
        job, analysis = self.make_job()
        self.build(job, analysis, out="covers_3x4")
        output = self.quiet(workflow.command_next, argparse.Namespace(job=str(job)))
        self.assertIn("route A_hold: TODO", output)
        self.assertIn("Image 1 (style_reference)", output)
        self.assertIn("Image 2 (identity_reference)", output)
        self.assertIn("save to:", output)

    def test_unknown_series_is_rejected(self):
        with self.assertRaises(SystemExit):
            series.load_series("missing-series")


class LedgerTests(Home):
    def run_cli(self, *argv):
        args = ledger.build_parser().parse_args(list(argv))
        return self.quiet(args.func, args)

    def test_add_update_summary_and_pending(self):
        image = self.image("final.png")
        row_a = self.run_cli("add", "--title", "复杂概念 科普视频", "--title-type", "opening", "--action", "hold",
                             "--hero-kind", "metaphor", "--published", "2026-11-23", "--image", str(image)).strip()
        row_b = self.run_cli("add", "--title", "一张自拍 表情包", "--title-type", "benefit", "--published", "2026-11-21").strip()
        self.assertIn(row_b, self.run_cli("pending"))
        self.run_cli("update", "--id", row_a, "--ctr", "12.5%")
        self.run_cli("update", "--id", row_b, "--ctr", "9")
        result = ledger.summary_rows(ledger.load())
        self.assertEqual(result["scored"], 2)
        self.assertEqual(result["groups"]["title_type"][0], {"value": "opening", "count": 1, "mean_ctr": 12.5})
        self.assertTrue(Path(ledger.load()[0]["images"][0]).exists())
        with self.assertRaises(SystemExit):
            self.run_cli("update", "--id", row_a, "--ctr", "120")


if __name__ == "__main__":
    unittest.main()
