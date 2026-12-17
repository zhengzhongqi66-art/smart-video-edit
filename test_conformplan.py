"""Compile against tiny synthetic inputs, without rendering or inspecting any user media."""
from copy import deepcopy
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import conformplan as cp
import pipeline as p


class ConformPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name).resolve()
        cls.root = cls.base / "input"
        cls.root.mkdir()
        cls.source = cls.root / "take.mp4"
        subprocess.run(p.motion.FF + ["-f", "lavfi", "-i", "testsrc2=size=96x54:rate=24:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.source)], check=True)

    def setUp(self):
        self.folder = self.base / "projects" / self._testMethodName
        stub = patch.object(cp, "project_folder", return_value=self.folder)
        stub.start()
        self.addCleanup(stub.stop)
        self.report = dict(status="analyzed", reference_use="analysis_only", reference_sha256="f"*64,
            reference=dict(duration=1.6, fps=28., width=544, height=960, audio=True),
            sources=dict(take=dict(path="take.mp4", sha256=p.digest(self.source)),
                         unused=dict(path="not_read.mp4", sha256="b"*64)),
            parts=[dict(src="take", program=[0,.5], source=[0,.5], status="match"),
                   dict(src="take", program=[.5,1], source=[.72,1.22], status="check"),
                   dict(src="take", program=[1,1.6], source=[1.4,2], status="match")],
            sound=dict(duration=1.6, spans=[
                dict(src="take", program=[.08325,1.2855], source=[.33125,1.5335], confidence=.989)],
                gaps=[[0,.08325],[1.2855,1.6]]))

    def compile(self, report=None):
        return cp.create("draft", self.root, self.report if report is None else report)

    def test_independent_audio_and_frame_clocks(self):
        original = deepcopy(self.report)
        out = self.compile()
        self.assertEqual(original, self.report)
        self.assertEqual((out["fps"], out["frames"]), (30, 48))
        self.assertFalse(out["human_approved"])
        self.assertTrue(any(x.get("id") == "cut002" for x in out["review"]))
        project = p.read(Path(out["project"]))
        self.assertEqual(project["canvas"], [1080,1920,30])
        self.assertEqual(list(project["assets"]), ["take"])
        self.assertEqual(p.read(self.folder/"sources.lock.json"), {"take":p.digest(self.source)})
        self.assertEqual(out["timing"]["gaps"], self.report["sound"]["gaps"])
        self.assertEqual(len(out["timing"]["av_offsets"]), 3)
        self.assertNotEqual(out["timing"]["av_offsets"][0]["audio_minus_picture_ms"],
                            out["timing"]["av_offsets"][1]["audio_minus_picture_ms"])
        rows, audio, _, n = p.plan(self.folder, project)
        clips = audio["spec"]["clips"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(n, 48)
        self.assertEqual([(s["begin"], s["end"]) for s in clips],
                         [(3996,24000),(24000,48000),(48000,61704)])
        self.assertEqual([s["source_sample"] for s in clips], [15900,35904,59904])
        for s in project["segments"]:
            self.assertNotIn("captions", s)
            self.assertEqual(len(s["layers"]), 1)
            self.assertNotIn("at", s["sound"][0])
            self.assertEqual(s["sound"][0]["track"], "original")
        self.assertFalse((self.folder/"versions").exists())
        # A naive -ss 1.4 skips the final required frame in this 24 -> 30 fps tail.
        last = project["segments"][-1]
        layer = last["layers"][0]
        self.assertLessEqual(layer["start"], 33/24)
        frames = p.motion.frames(self.source, layer["start"], 30/layer["speed"], last["frames"], [96,54])
        self.assertEqual(sum(1 for _ in frames), 18)

    def test_retime_changes_only_measured_picture(self):
        item=self.report["parts"][0]
        item.update(status="retime",measured_rate=.82,source=[0,.41],score=.96,alignment_p90_frames=1.2)
        out=cp.create("draft", self.root, self.report, headroom_db=1.2)
        cfg=p.read(Path(out["project"]))
        first=cfg["segments"][0]
        self.assertAlmostEqual(first["layers"][0]["speed"],.82)
        self.assertEqual(first["sound"][0]["gain_db"],-1.2)
        self.assertEqual(first["sound"][0]["sample_at"],[3996,24000])
        self.assertNotIn("speed",first["sound"][0])

    def test_plan_never_overwrites(self):
        out = self.compile()
        before = p.digest(Path(out["project"]))
        with self.assertRaisesRegex(ValueError, "不覆盖"):
            self.compile()
        self.assertEqual(before, p.digest(Path(out["project"])))

    def test_video_only_slowdown_is_bounded_and_disclosed(self):
        self.report["reference"].update(duration=2., audio=False, width=1920, height=1080, fps=25.)
        self.report.pop("sound")
        self.report["parts"] = [dict(src="take", program=[0,2], source=[0,1.99],
                                    status="match", duration_shortfall_s=.01)]
        out = self.compile()
        cfg = p.read(Path(out["project"]))
        self.assertEqual(cfg["canvas"], [1920,1080,25])
        self.assertAlmostEqual(cfg["segments"][0]["layers"][0]["speed"], .995)
        self.assertTrue(any("慢放" in r["issue"] for r in out["review"]))
        self.assertNotIn("sound", cfg["segments"][0])

    def test_no_fill_when_all_audio_is_unmatched(self):
        self.report["sound"] = dict(duration=1.6, spans=[], gaps=[[0,1.6]])
        out = self.compile()
        cfg = p.read(Path(out["project"]))
        self.assertEqual(out["timing"]["gaps"], [[0,1.6]])
        self.assertIsNone(p.plan(self.folder, cfg)[1])

    def test_bad_sources_and_picture_gaps_block_without_publishing(self):
        for kind in ("hash", "reference", "path", "gap", "overlap", "missing", "slow", "length", "sound"):
            with self.subTest(kind=kind):
                d = deepcopy(self.report)
                if kind == "hash":
                    d["sources"]["take"]["sha256"] = "a"*64
                if kind == "reference":
                    d["reference_sha256"] = p.digest(self.source)
                if kind == "path":
                    d["sources"]["take"]["path"] = "../input/take.mp4"
                if kind == "gap":
                    d["parts"][1]["status"] = "gap"
                if kind == "overlap":
                    d["parts"][1]["program"][0] -= .1
                if kind == "missing":
                    d["parts"].pop()
                if kind == "slow":
                    d["parts"][0]["source"] = [0,.48]
                if kind == "length":
                    d["sound"]["spans"][0]["source"] = [1,2.20225]
                if kind == "sound":
                    d["sound"]["gaps"].append([.9,.92])
                with self.assertRaises(ValueError):
                    self.compile(d)
                self.assertFalse(self.folder.exists())

    def test_invalid_preflight_has_no_visible_project(self):
        with patch.object(p, "plan", side_effect=ValueError("preflight")):
            with self.assertRaisesRegex(ValueError, "preflight"):
                self.compile()
        self.assertFalse(self.folder.exists())
        self.assertEqual(list(self.folder.parent.glob(".conform-*")), [])


if __name__ == "__main__":
    unittest.main()
