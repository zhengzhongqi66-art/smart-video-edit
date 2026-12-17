"""A14: ledger import, the matching version and the CSV share one accounting source."""
import csv
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ledger
import meter
import receipt
from pipeline import digest, save


class UsageReceipt(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        for module in (ledger, receipt):
            self.enterContext(patch.object(module, "ROOT", self.root))
        self.pid = "synthetic"
        self.project = self.root / "projects" / self.pid
        self.version = self.project / "versions" / "v2"
        self.version.mkdir(parents=True)
        self.movie = self.version / "movie.mp4"
        self.movie.write_bytes(b"receipt fixture only, no media or decoding")
        self.folder = self.root / "usage" / self.pid
        self.folder.mkdir(parents=True)
        self.run = "c"*32
        self.json = self.folder / (self.run+".json")
        self.a = dict(id="first", frames=75, reused=False, source="a"*64)
        self.b = dict(id="extra", frames=25, reused=True, source="b"*64)
        self.result = dict(version="v2", parent="v1", frames=100, canvas=[1920,1080,25],
                           run_id=self.run, segments=[self.a, self.b])
        save(self.version / "result.json", self.result)

        def event(uid, stage, start, end, **kw):
            return dict(event_id=uid, run_id=self.run, stage=stage, status="success",
                        start_s=start, end_s=end, **kw)
        events = [event("prep", "prepare", 0, 1, version="v2", parent="v1"),
                  event("one", "video", 1, 4, segment="first", source=self.a["source"], reused=False,
                        encoded_frames=75, rendered_frames=75, frames=75),
                  event("two", "video", 3, 5, segment="extra", source=self.b["source"], reused=True,
                        encoded_frames=0, rendered_frames=0, frames=25),
                  event("mux", "mux", 5, 6, copied_frames=100),
                  event("verify", "verify", 6, 6.5),
                  event("preview", "preview", 6.5, 6.5, version="v2", frames=100)]
        self.row = dict(project=self.pid, run_id=self.run, status="success", first_preview_s=6.5,
                        started_utc="2026-12-16T09:00:00+00:00", elapsed_s=7, cpu_s=4, events=events,
                        scope="executor_process_tree_sampled_logical_directory_bytes")
        save(self.json, self.row)
        self.tokens = dict(receipt_id="tk", run_id=self.run, project=self.pid,
                           source="official_codex", verified=True, tokens=dict(total=118))
        self.bill = dict(receipt_id="fee", run_id=self.run, project=self.pid, source="user",
                         verified=True, actual_cost=dict(amount=2, unit="元"))

    def report(self):
        return receipt.describe(self.project, "v2")

    def test_exact_run_and_anonymous_receipt_fields_once(self):
        log = self.json.with_suffix(".jsonl")
        log.write_text("\n".join(map(json.dumps, self.row["events"])), encoding="utf8")
        initial = self.report()
        self.assertIsNone(initial["usage"]["tokens"])
        self.assertIsNone(initial["usage"]["actual_cost"])
        ledger.report(self.pid, incoming=self.tokens)
        self.assertIsNone(self.report()["usage"]["actual_cost"])
        ledger.report(self.pid, incoming=self.bill)
        ledger.report(self.pid, incoming=self.bill)
        out = self.report()
        self.assertEqual(out["usage"]["elapsed_s"], 7)
        self.assertEqual(out["usage"]["tokens"], {"total": 118})
        self.assertEqual(out["usage"]["actual_cost"], {"amount": 2, "unit": "元"})
        detail = out["usage_detail"]
        self.assertEqual(detail["sources"], {"tokens": "official_codex", "actual_cost": "user"})
        self.assertEqual(detail["stages_s"]["video"], 4)  # 3+2 seconds, 1 second of overlap.
        self.assertEqual(detail["segments_s"], {"first": 3, "extra": 2})
        self.assertEqual(detail["slowest_measured_stage"], "video")
        self.assertEqual(detail["counters"]["reused_frames"], 25)
        self.assertEqual(detail["counters"]["copied_frames"], 100)
        self.assertEqual(detail["first_preview_s"], 6.5)
        self.assertEqual(detail["status"], "measured")

    def test_wrong_project_failed_run_wrong_parent_and_stale_clock_are_not_billed(self):
        ledger.report(self.pid, incoming=self.bill)
        for patch_ in (dict(project="another"), dict(version="v3"), dict(parent="v4"),
                       dict(status="failed"), dict(elapsed_s=2), dict(first_preview_s=20)):
            with self.subTest(case=patch_):
                save(self.json, dict(self.row, **patch_))
                out = self.report()
                self.assertTrue(all(v is None for v in out["usage"].values()))
                self.assertEqual(out["usage_detail"]["status"], "unverified")
        save(self.json, self.row)
        self.result["segments"][1]["source"] = "e"*64
        save(self.version / "result.json", self.result)
        self.assertEqual(self.report()["usage_detail"]["status"], "unverified")

    def test_raw_unverified_payment_and_corrupted_receipt_never_hide_preview(self):
        save(self.json, dict(self.row, actual_cost=self.bill["actual_cost"], tokens={"total": 5000}))
        self.assertIsNone(self.report()["usage"]["actual_cost"])
        self.assertIsNone(self.report()["usage"]["tokens"])
        ledger.report(self.pid, incoming=self.bill)
        ledger.report(self.pid, incoming=self.tokens)
        save(self.folder / "receipts/fee.json", dict(self.bill, verified=False))
        out = self.report()
        self.assertEqual(out["movie"], self.movie.as_posix())
        self.assertEqual(out["usage"]["elapsed_s"], 7)
        self.assertEqual(out["usage_detail"]["receipts"], "unverified")
        self.assertIsNone(out["usage"]["actual_cost"])

    def test_csv_uses_only_verified_fields_and_reports_unknown_on_missing_events(self):
        sha = digest(self.movie)
        second = "d"*32
        save(self.folder / (second+".json"), dict(self.row, run_id=second, status="cancelled",
             events=[], actual_cost={"amount": 999, "unit": "元"}, tokens={"total": 9000}))
        ledger.report(self.pid, incoming=self.tokens)
        ledger.report(self.pid, incoming=self.bill)
        path = ledger.export_csv(self.pid)
        self.assertEqual(ledger.export_csv(self.pid), path)
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = {r["run_id"]:r for r in csv.DictReader(stream)}
        self.assertEqual(json.loads(rows[self.run]["tokens"]), self.tokens["tokens"])
        self.assertEqual(json.loads(rows[self.run]["actual_cost"]), self.bill["actual_cost"])
        self.assertEqual(rows[self.run]["reused_frames"], "25")
        self.assertEqual(rows[self.run]["encoded_frames"], "75")
        for name in ("actual_cost","tokens","encoded_frames","reused_frames"):
            self.assertEqual(rows[second][name], "未提供")
        ledger.clear(self.pid, self.pid)
        self.assertFalse(path.exists())
        self.assertEqual(digest(self.movie), sha)
        self.assertEqual(self.report()["usage_detail"]["status"], "missing")

    def test_completed_run_can_refresh_a_prior_incomplete_export(self):
        save(self.json, dict(self.row, status="incomplete"))
        path = ledger.export_csv(self.pid)
        self.assertIn("incomplete", path.read_text("utf-8-sig"))
        save(self.json, self.row)
        ledger.export_csv(self.pid)
        self.assertIn("success", path.read_text("utf-8-sig"))

    def test_csv_rejects_existing_non_meter_output(self):
        path = self.folder / "用量.csv"
        path.write_bytes(b"not a usage CSV")
        with self.assertRaisesRegex(ValueError, "CSV"):
            ledger.export_csv(self.pid)
        self.assertEqual(path.read_bytes(), b"not a usage CSV")

    def test_real_timing_process_no_video(self):
        info = {}
        program = """
from meter import event
event("prepare", version="v2", parent="v1", elapsed_s=0.005)
event("video", frames=75, segment="first", reused=False, encoded_frames=75, elapsed_s=0.003)
event("video", frames=25, segment="extra", reused=True, encoded_frames=0, elapsed_s=0.001)
event("preview", version="v2", frames=100)
"""
        (self.root / "src").mkdir()
        shutil.copyfile(meter.__file__, self.root / "src/meter.py")
        with patch.object(meter, "USAGE", self.root / "usage"), patch.object(meter, "ROOT", self.root):
            code = meter.measure(self.pid, [sys.executable, "-B", "-c", program], self.project, info)
        self.assertEqual(code, 0)
        save(self.version / "result.json", dict(self.result, run_id=info["run_id"]))
        ledger.report(self.pid, incoming=self.tokens)  # Previous run of the same version: not this one.
        out = self.report()
        self.assertEqual(out["usage"]["elapsed_s"], info["elapsed_s"])
        self.assertIsNone(out["usage"]["tokens"])
        self.assertEqual(out["usage_detail"]["counters"]["reused_frames"], 25)
