"""Isolated synthetic executor/receipt fixtures. Never reads the working usage directory."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import ledger
import meter
from pipeline import digest, read, save


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        change = patch.object(ledger, "ROOT", self.root)
        change.start()
        self.addCleanup(change.stop)
        self.folder = self.root / "usage" / "demo"
        self.folder.mkdir(parents=True)
        self.a, self.b = "a"*32, "b"*32
        self.receipt = dict(receipt_id="one", run_id=self.a, project="demo", source="official_codex",
                            verified=True, tokens=dict(input=10, cached_input=6, output=5, reasoning=2, total=15),
                            actual_cost=dict(amount=1.75, unit="CNY"))

    def make(self, run, offset=0, status="success", version="v1", parent=None):
        def event(uid, stage, **kw):
            return dict(run_id=run, event_id=uid, stage=stage, status="success", **kw)
        events = [event("prepare", "prepare", version=version, parent=parent, start_s=0, end_s=1),
                  event("aa", "video", segment="hook", start_s=1, end_s=4, frames=75,
                        encoded_frames=75, rendered_frames=75, reused=False),
                  event("bb", "video", segment="body", start_s=3, end_s=5, frames=25, source="ac12",
                        encoded_frames=0, rendered_frames=0, reused=True),
                  event("mux", "mux", start_s=5, end_s=6, copied_frames=100, bytes=400)]
        data = dict(run_id=run, attempt_id=run, project="demo", status=status,
                    started_utc=f"2026-12-15T12:00:{offset:02d}+00:00", elapsed_s=7, cpu_s=3,
                    peak_rss_bytes=200, delta_bytes=-50, events=events,
                    scope="executor_process_tree_sampled_logical_directory_bytes")
        save(self.folder / (run + ".json"), data)
        (self.folder / (run + ".jsonl")).write_text("\n".join(map(json.dumps, events)), encoding="utf8")
        return data

    def test_parallel_dedup_failure_and_revision(self):
        self.make(self.a)
        self.make(self.b, 3, "cancelled", "v2", "v1")
        self.make("c"*32, 15, "failed", "v3", "v1")
        out = ledger.report("demo")
        t = out["totals"]
        self.assertEqual(t["executor_union_s"], 17)
        self.assertEqual(t["cpu_s"]["known"], 9)
        self.assertEqual(t["statuses"], dict(success=1, cancelled=1, failed=1))
        self.assertEqual(len(out["revision_runs"]), 2)
        self.assertEqual(t["counters"]["copied_frames"]["known"], 300)
        self.assertEqual(t["counters"]["reused_frames"]["known"], 75)
        self.assertEqual(t["counters"]["encoded_frames"]["known"], 225)
        self.assertEqual(t["segments"]["hook"]["counters"]["rendered_frames"]["known"], 225)
        self.assertEqual(t["stages"]["video"]["union_s"], 11)
        self.assertIsNone(t["tokens"]["total"]["known"])
        self.assertIsNone(t["actual_cost"])
        self.assertIsNone(t["gpu_s"]["known"])
        self.assertEqual(ledger.report("demo", version="v2")["totals"]["runs"], 1)

    def test_attempt_conflict_and_incomplete(self):
        data = self.make(self.a, status="incomplete")
        data.pop("elapsed_s")
        extra = dict(data["events"][1], attempt="2")
        data["events"].append(extra)
        path = self.folder / (self.a + ".json")
        save(path, data)
        totals = ledger.report("demo")["totals"]
        self.assertIsNone(totals["executor_union_s"])
        self.assertEqual(totals["counters"]["rendered_frames"]["known"], 150)
        with self.assertRaisesRegex(ValueError, "未完成"):
            ledger.clear("demo", "demo")
        data["events"].append(dict(extra, rendered_frames=20))
        save(path, data)
        with self.assertRaisesRegex(ValueError, "冲突记录"):
            ledger.report("demo")

    def test_receipts_known_partial_identity_and_dedup(self):
        self.make(self.a)
        self.make(self.b, 8, version="v2")
        first = ledger.report("demo", incoming=self.receipt)
        again = ledger.report("demo", incoming=self.receipt)
        self.assertEqual(first, again)
        totals = again["totals"]
        self.assertEqual(totals["tokens"]["total"], dict(known=15, covered=1, count=2))
        self.assertEqual(totals["actual_cost"], {"CNY": dict(known="1.75", covered=1)})
        self.assertEqual(again["runs"][0]["receipts"][0]["source"], "official_codex")
        for change in (dict(receipt_id="two"), dict(project="other"), dict(run_id="wrong"),
                       dict(verified=False), dict(source="estimate"), dict(prompt="must not persist"),
                       dict(tokens=dict(total=-3)), dict(tokens=dict(input=9))):
            with self.assertRaises(ValueError):
                ledger.report("demo", incoming=dict(self.receipt, **change))
        manual = dict(receipt_id="two", run_id=self.b, project="demo", source="user", verified=True,
                      actual_cost=dict(amount=5, unit="积分"))
        out = ledger.report("demo", incoming=manual)
        self.assertEqual(out["totals"]["actual_cost"]["积分"]["known"], "5")
        self.assertEqual(out["totals"]["tokens"]["total"]["covered"], 1)

    def test_adopted_master_only(self):
        self.make(self.a)
        self.make(self.b, 3, "cancelled", "v2", "v1")
        folder = self.root / "projects/demo/versions/v1"
        folder.mkdir(parents=True)
        movie = folder / "movie.mp4"
        movie.write_bytes(b"synthetic denominator fixture")
        result = dict(run_id=self.a, version="v1", frames=900, canvas=[1920, 1080, 30],
                      only=None, sha256=digest(movie))
        save(folder / "result.json", result)
        ledger.report("demo", incoming=self.receipt)
        unit = ledger.report("demo", adopted="v1")["per_minute"]
        self.assertEqual(unit["executor_s"], 20)
        self.assertEqual(unit["tokens"]["total"], 30)
        self.assertEqual(unit["actual_cost"]["CNY"], 3.5)
        save(folder / "result.json", dict(result, only="hook"))
        with self.assertRaises(ValueError):
            ledger.report("demo", adopted="v1")

    def test_clear_whitelisted_only(self):
        self.make(self.a)
        ledger.report("demo", incoming=self.receipt)
        controls = [self.folder / "movie.mp4", self.folder / "notes.json",
                    self.root / "projects/demo/versions/base/movie.mp4",
                    self.root / "usage/other" / (self.a + ".json")]
        for path in controls:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"unchanged")
        with self.assertRaises(ValueError):
            ledger.clear("demo", "other")
        for bad in ("../demo", "C:/unsafe", "//host/public", "D:unknown"):
            with self.assertRaises(ValueError):
                ledger.clear(bad, bad)
        self.assertEqual(ledger.clear("demo", "demo")["cleared_files"], 3)
        self.assertTrue(all(path.read_bytes() == b"unchanged" for path in controls))
        self.assertEqual(list(self.folder.glob("*.jsonl")), [])

    def test_clear_hardlink_refused_before_changes(self):
        self.make(self.a)
        log = self.folder / (self.a + ".jsonl")
        (self.root / "other-log").hardlink_to(log)
        with self.assertRaisesRegex(ValueError, "独立"):
            ledger.clear("demo", "demo")
        self.assertTrue(log.exists())
        self.assertTrue((self.folder / (self.a + ".json")).exists())

    def test_cli_private_receipt_and_confirmation(self):
        self.make(self.a)
        path = self.root / ".local/receipt.json"
        path.parent.mkdir()
        save(path, self.receipt)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            ledger.cli(["demo", "--receipt", ".local/receipt.json"])
        self.assertNotIn(str(self.root), output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["totals"]["tokens"]["total"]["known"], 15)
        with self.assertRaises(ValueError):
            ledger.cli(["demo", "--receipt", str(path)])
        with self.assertRaises(ValueError):
            ledger.cli(["demo", "--clear"])
        self.assertEqual(read(path), self.receipt)

    def test_real_executor_isolated(self):
        work = self.root / "job"
        work.mkdir()
        with patch.object(meter, "USAGE", self.root / "usage"):
            self.assertEqual(meter.measure("demo", [sys.executable, "-B", "-c", "pass"], work), 0)
            self.assertEqual(meter.measure("demo", [sys.executable, "-B", "-c", "raise SystemExit(130)"], work), 130)
        result = ledger.report("demo")
        self.assertEqual(result["totals"]["statuses"], {"success": 1, "cancelled": 1})
        self.assertGreater(result["totals"]["executor_union_s"], 0)
        self.assertIsNone(result["totals"]["tokens"]["total"]["known"])


if __name__ == "__main__":
    unittest.main()
