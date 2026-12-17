"""Autorecipe regression: disposable sources only, no downloads or service calls."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
import wave

from PIL import Image

import autorecipe
import inventory
import pipeline as p
import soundguard
import studio


def picture(path, color, size=(180, 320)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def video(path, size, fps, hz=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    args = ["ffmpeg", "-v", "error", "-n", "-nostdin", "-f", "lavfi",
            "-i", f"testsrc2=s={size}:rate={fps}:duration=1"]
    if hz:
        args.extend(["-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration=1",
                     "-c:a", "aac"])
    sp.run([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=20)


class LocalRecipe(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / "inputs"
        self.src.mkdir()
        self.out = self.root / "test-project"

    def propose(self, data, kind="intro", product=None, title="原素材试剪", *, assign=None):
        before = deepcopy(data)
        report = autorecipe.propose(self.src, data, kind, title, product, assign=assign)
        self.assertEqual(report, json.loads(json.dumps(report)))
        self.assertEqual(data, before)
        return report

    def ingest(self, data, report):
        self.assertTrue(report["ready"], report["reasons"])
        brief = report["brief"]
        self.assertEqual(brief["approved"], [shot["src"] for shot in brief["shots"]])
        intake = studio.intake(self.out, self.src, brief, inventory=data)
        project = p.read(self.out / "project.json")
        self.assertEqual(set(project["assets"]), set(brief["approved"]))
        self.assertTrue(all(seg["protect"] and len(seg["layers"]) == 1
                            for seg in project["segments"][1:]))
        self.assertTrue(all(not seg.get("captions") for seg in project["segments"]))
        return intake, project

    def assert_blocked(self, result, match):
        self.assertIs(result["ready"], False)
        self.assertIsNone(result["brief"])
        self.assertRegex("；".join(result["reasons"]), match)
        self.assertFalse(self.out.exists())

    def test_intro_mixed_names_full_duration_role_scoring_and_rename(self):
        picture(self.src / "09_effect.PNG", "red", (320, 180))
        picture(self.src / "pain-point.png", "green", (320, 180))
        video(self.src / "03_feature-demo.MP4", "320x180", 30)
        video(self.src / "02_功能演示.mp4", "180x320", 30)
        video(self.src / "作品" / "Z009.mp4", "288x162", 24)
        picture(self.src / "unused.png", "black")
        picture(self.src / "参考" / "preview.png", "pink")
        data = inventory.scan(self.src)
        decision = self.propose(data)
        self.assertTrue(decision["ready"], decision["reasons"])
        picks = [s["src"] for s in decision["brief"]["shots"]]
        self.assertEqual(data["assets"][picks[2]]["dims"], [320, 180])
        self.assertEqual(data["ignored"]["reference"], 1)
        self.assertEqual(decision["brief"]["audio"], "none")
        self.assertEqual(len(next(row for row in decision["decisions"] if row.get("role") == "demo")["alternatives"]), 1)

        # Change role language, name prefixes, paths and inventory insertion order.
        for before, after in (("09_effect.PNG", "1_效果.png"), ("pain-point.png", "8_痛点.png"),
                              ("03_feature-demo.MP4", "9_功能演示.mp4"), ("02_功能演示.mp4", "demo_4.mp4"),
                              ("作品/Z009.mp4", "5_对比.mp4")):
            (self.src / before).rename(self.src / after)
        second = inventory.scan(self.src)
        second["assets"] = dict(reversed(list(second["assets"].items())))
        changed = self.propose(second)
        self.assertEqual(changed, decision)
        info, project = self.ingest(second, changed)
        self.assertEqual(info["segments"], ["effect", "pain", "demo", "work"])
        self.assertEqual(info["frames"], 30 * 8)
        self.assertFalse(info["sound"])
        self.assertEqual(project["canvas"], [1920, 1080, 30])
        self.assertEqual([s["frames"] for s in project["segments"]], [90, 90, 30, 30])
        headings = [layer["text"] for seg in project["segments"] for layer in seg["layers"] if layer.get("name")]
        self.assertEqual(headings, ["原素材试剪"])

    def test_commerce_unlocked_sources_continuity_then_approved_master(self):
        group = self.src / "SKU-A"
        video(group / "开场" / "5.mp4", "180x320", 25, 440)
        picture(group / "主图" / "4.png", "green")
        video(group / "使用" / "3.mp4", "180x320", 25, 520)
        video(group / "reaction" / "2.mp4", "180x320", 25, 600)
        picture(group / "催单" / "1.png", "pink")
        data = inventory.scan(self.src)
        self.assert_blocked(self.propose(data, "commerce"), "商品 ID")
        self.assert_blocked(self.propose(data, "commerce", "SKU-B"), "分组")
        self.assert_blocked(self.propose(data, "commerce", "SKU-A", "只要9.9元"), "价量")
        proposal = self.propose(data, "commerce", "SKU-A")
        info, project = self.ingest(data, proposal)
        self.assertEqual(info["segments"], ["hook", "product", "demo", "result", "cta"])
        self.assertEqual(info["frames"], 25 * 9)
        self.assertEqual(proposal["brief"]["product"], {"id": "SKU-A", "facts": {}})
        self.assertTrue(all(a["product"] == "SKU-A" for a in project["assets"].values()))
        self.assertEqual(proposal["brief"]["audio"], "original")
        self.assertEqual([(s["id"], c["track"], c["locked"]) for s in project["segments"] for c in s.get("sound", [])],
                         [(role, "original", False) for role in ("hook", "demo", "result")])
        self.assertTrue(soundguard.inspect(project)["blocked"])
        master = self.root / "complete.wav"
        with wave.open(str(master), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            f.writeframes(b"\0\0" * (48000 * 9))
        updated, _, continuity = soundguard.design(self.out, project, p.read(self.out / "sources.lock.json"), master, "master")
        self.assertFalse(continuity["blocked"])
        self.assertFalse(soundguard.inspect(updated)["blocked"])

    def test_still_only_language_roles_identity_and_mixed_products(self):
        for name, color in (("4_hook", "cyan"), ("3_main-image", "purple"),
                            ("2_product-demo", "gray"), ("1_result", "black")):
            picture(self.src / (name + ".png"), color)
        data = inventory.scan(self.src)
        proposal = self.propose(data, "commerce", "A")
        self.assertTrue(proposal["ready"], proposal["reasons"])
        self.assertEqual(proposal["brief"]["audio"], "none")
        def check_mismatch(name):
            shifted = deepcopy(data)
            next(iter(shifted["assets"].values()))["path"] = name
            self.assert_blocked(self.propose(shifted, "commerce", "A", assign={"hook": next(iter(shifted["assets"]))}), "商品标识")
        for name in ("SKU-B/反应/1.png", "梨子/反应.png", "商品B_开场.png", "B_result.png"):
            with self.subTest(name=name):
                check_mismatch(name)
        info, _ = self.ingest(data, proposal)
        self.assertEqual(info["segments"], ["hook", "product", "demo", "result"])
        self.assertFalse(info["sound"])

    def test_numbered_product_paths_and_conflicting_root(self):
        for name, color in (("开场", "red"), ("主图", "gray"), ("展示", "purple"), ("结果", "blue")):
            picture(self.src / ("01_SKU-123_" + name + ".png"), color)
        data = inventory.scan(self.src)
        self.assertTrue(self.propose(data, "commerce", "SKU-123")["ready"])
        self.assert_blocked(self.propose(data, "commerce", "SKU-124"), "商品标识")
        self.src = self.src.rename(self.root / "SKU-124")
        self.assert_blocked(self.propose(inventory.scan(self.src), "commerce", "SKU-123"), "根目录")

    def test_partial_assignment_disambiguates_and_accepts_unlabelled_but_not_unsafe(self):
        for name, color in (("效果", "red"), ("演示", "gray"), ("demo", "purple"), ("clip003", "blue")):
            picture(self.src / (name + ".png"), color)
        data = inventory.scan(self.src)
        tags = {Path(a["path"]).stem: ref for ref, a in data["assets"].items()}
        picked = {"demo": tags["演示"], "work": tags["clip003"]}
        self.assert_blocked(self.propose(data), "技术同分")
        self.assert_blocked(self.propose(data, assign={"演示": tags["demo"]}), "effect.*pain.*demo.*work")
        self.assert_blocked(self.propose(data, assign={**picked, "work": picked["demo"]}), "重复")
        self.assert_blocked(self.propose(data, assign={**picked, "demo": "missing"}), "不自动替换")
        for bad in (dict(usable=False), dict(status="partial"), dict(use="analysis_only"),
                    dict(aliases=["参考/演示.png"]), dict(path="待确认/演示.png"), dict(path="../演示.png")):
            altered = deepcopy(data)
            altered["assets"][picked["demo"]].update(bad)
            self.assert_blocked(self.propose(altered, assign=picked), "不自动替换")
        result = self.propose(data, assign=picked)
        info, _ = self.ingest(data, result)
        self.assertEqual(info["segments"], ["effect", "demo", "work"])
        self.assertEqual(result["brief"]["approved"], [tags["效果"], tags["演示"], tags["clip003"]])
        choices = [d for d in result["decisions"] if d["status"] == "selected"]
        self.assertEqual([d["manual"] for d in choices], [False, True, True])
        self.assertEqual([d["evidence"] for d in choices], ["metadata", "user", "user"])
        self.assertEqual(choices[1]["alternatives"][0]["src"], tags["demo"])

    def test_ambiguous_duplicate_alias_missing_or_unusable_never_fill_a_role(self):
        for name, color in (("01_开场", "red"), ("02_功能", "gray"), ("03_作品", "blue")):
            picture(self.src / (name + ".png"), color)
        data = inventory.scan(self.src)
        self.assertTrue(self.propose(data)["ready"])
        self.assert_blocked(self.propose(data, "tutorial"), "教学")
        for bad in (dict(usable=False), dict(status="partial"), dict(use="analysis_only"),
                    dict(aliases=["竞品/作品.png"]), dict(path="reference/作品.png"),
                    dict(path="待确认-作品.png"), dict(allowed_in_final=False), dict(packaging_issue=True)):
            altered = deepcopy(data)
            next(a for a in altered["assets"].values() if "作品" in a["path"]).update(bad)
            self.assert_blocked(self.propose(altered), "缺少可用的作品")
        shutil.copyfile(self.src / "01_开场.png", self.src / "04_对比.png")
        self.assert_blocked(self.propose(inventory.scan(self.src)), "多个用途")
        (self.src / "04_对比.png").unlink()
        picture(self.src / "05_work.png", "yellow")
        self.assert_blocked(self.propose(inventory.scan(self.src)), "技术同分")


if __name__ == "__main__":
    unittest.main()
