"""Synthetic chapter clocks. No source media, user projects or model settings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from editclock import project_timeline
from pipeline import digest, save
from planning import ROUTES, bind_windows
import receipt


class ReceiptScope(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(receipt, "ROOT", root))
        self.folder = root / "projects" / "demo"
        self.base = self.folder / "versions" / "fixture"
        self.base.mkdir(parents=True)
        (self.base/"movie.mp4").write_bytes(b"metadata fixture only")
        self.canvas = [1920, 1080, 30]
        self.assets = {"take": dict(sha256="3"*64, duration=10)}
        self.rows = []
        beats = []
        for n, (role, _) in enumerate(ROUTES["tutorial"]):
            start = n + 1
            seg = dict(id=role, label=role, frames=30, layers=[dict(kind="media", src="take", start=start)])
            self.rows.append(dict(seg=seg, offset=30*n))
            beats.append(dict(role=role, proof=dict(source_s=[start+.1, start+.9], sha256="3"*64)))
        self.windows = bind_windows(dict(canvas=self.canvas), self.rows, self.assets,
                                    dict(brief=dict(beats=beats)))
        self.plan = dict(type="tutorial", story_plan=dict(token="synthetic", windows=self.windows))

    def present(self, only=None):
        rows = self.rows if only is None else [r for r in self.rows if r["seg"]["id"] == only]
        self.tl, _ = project_timeline(rows, self.canvas, self.assets)
        self.result = dict(version="fixture", only=only, canvas=self.canvas, frames=self.tl["frames"],
                           global_offset=self.tl["global_offset"],
                           segments=[dict(id=s["id"], label=s["label"], frames=s["frames"],
                                          offset=s["offset"], reused=False) for s in self.tl["sections"]])
        save(self.base/"result.json", self.result)
        save(self.base/"timeline.json", self.tl)
        save(self.base/"project.json", self.plan)

    def report(self, where=None):
        return receipt.describe(self.folder, "fixture", where)

    def test_only_reports_local_beat_and_integer_offset_without_rewriting_snapshot(self):
        self.present("operate")
        before = {file:digest(file) for file in self.base.iterdir()}
        out = self.report("1/10")
        self.assertEqual([w["role"] for w in out["evidence_windows"]], ["operate"])
        self.assertEqual(out["evidence_scope"], "segment")
        window, = out["evidence_windows"]
        self.assertEqual(window["frames"], [63,87])
        self.assertEqual(window["local_frames"], [3,27])
        self.assertEqual(window["source_s"], [3.1,3.9])
        self.assertEqual(out["position"]["frame"], 3)
        self.assertEqual(out["position"]["global_frame"], 63)
        self.assertEqual(out["chapters"][0]["global_s"], 2)
        self.assertEqual(out["chapters"][0]["local_s"], 0)
        self.assertEqual({file:digest(file) for file in self.base.iterdir()}, before)
        self.assertEqual(self.report("29/30")["position"]["global_frame"], 89)
        for stamp in ("1", "-1/30", "1/0"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.report(stamp)

    def test_full_keeps_existing_windows_and_shape(self):
        self.present()
        out = self.report("63/30")
        self.assertEqual(out["pitch"], "synthetic")
        self.assertEqual(out["evidence_windows"], self.windows)
        self.assertNotIn("evidence_scope", out)

    def test_unrelated_chapter_does_not_borrow_evidence(self):
        self.rows.append(dict(seg=dict(id="pause", frames=15, layers=[]), offset=150))
        self.present("pause")
        self.assertEqual(self.report()["evidence_windows"], [])

    def test_truncated_or_misaligned_evidence_not_silently_clipped(self):
        self.present("operate")
        for span in ([59,87], [63,91], [63,63], [63.5,87]):
            plan = deepcopy(self.plan)
            plan["story_plan"]["windows"][2]["frames"] = span
            save(self.base/"project.json", plan)
            with self.subTest(span=span), self.assertRaises(ValueError):
                self.report()
        save(self.base/"project.json", self.plan)
        for field, value in (("id", "start"), ("global_frame", 59), ("offset", 1)):
            tl = deepcopy(self.tl)
            tl["sections"][0][field] = value
            save(self.base/"timeline.json", tl)
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.report()
