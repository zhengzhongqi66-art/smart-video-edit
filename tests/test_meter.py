"""Local executor tests: python -B -m unittest tests.test_meter -v (from M0)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import meter


class TestMeter(unittest.TestCase):
    def setUp(self):
        # Each test exercises the real CLI against an isolated copy, never a real project.
        meter.USAGE.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="meter-test-", dir=meter.USAGE)
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.proj = self.base / "demo"
        self.proj.mkdir()
        self.script = self.proj / "render.py"
        self.logdir = self.base / "usage" / "demo"
        (self.base / "src").mkdir()
        shutil.copyfile(meter.__file__, self.base / "src/meter.py")

    def execute(self, src, code=0):
        self.script.write_text(src, encoding="utf8")
        old = set(self.logdir.glob("*.json"))
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(self.base / "src/meter.py"),
                                 "demo", "render.py", "sentinel_private_arg"], cwd=self.base,
                                text=True, encoding="utf8", capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, result.stderr)
        path, = set(self.logdir.glob("*.json")) - old
        private = path.read_text("utf8") + path.with_suffix(".jsonl").read_text("utf8")
        for token in ("sentinel_private", str(self.proj), "render.py", "PYTHONPATH"):
            self.assertNotIn(token, private)
        return json.loads(path.read_text("utf8"))

    def test_success_sampling_preview_and_dedup(self):
        row = self.execute("""
from meter import event
from pathlib import Path
import time, subprocess, sys
assert Path.cwd().name == "demo"
child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(.6)"])
temporary = Path("temporary")
temporary.write_bytes(bytes(200000))
Path("sentinel_private_file").write_bytes(bytes(127))
event("preview", status="failed")
child.wait()
for _ in range(2):
    event("video", segment="01", elapsed_s=.25, frames=6, reused=True,
          source="v02", event_id="same", note="sentinel_private_text")
temporary.unlink()
event("preview", event_id="first")
event("preview", event_id="second")
""")
        self.assertEqual(row["status"], "success")
        self.assertEqual(row["delta_bytes"], 127)
        self.assertEqual(row["added_files"], 1)
        self.assertGreaterEqual(row["peak_delta_bytes"], 200127)
        self.assertGreaterEqual(row["disk_samples"], 3)
        if "process_sampling_unavailable" not in row["sampling_gaps"]:
            self.assertIsNotNone(row["cpu_s"])
            self.assertGreater(row["peak_rss_bytes"], 0)
            self.assertGreaterEqual(row["process_count_sampled"], 2)
        self.assertEqual(row["event_count"], 4)
        self.assertEqual(row["events"][1]["source"], "v02")
        self.assertEqual(row["first_preview_s"], row["events"][2]["end_s"])
        self.assertLessEqual(row["first_preview_s"], row["elapsed_s"])
        self.assertTrue(all(row[k] is None for k in ("tokens", "actual_cost", "gpu_s", "human_wait_s")))

    def test_failure_cancel_and_retry(self):
        results = [self.execute(f"raise SystemExit({n})", n) for n in [11, 130, 0]]
        self.assertEqual([r["status"] for r in results], ["failed", "cancelled", "success"])
        self.assertEqual(len({r["run_id"] for r in results}), 3)
        self.assertTrue(all(r["first_preview_s"] is None for r in results))
        self.assertTrue(all(r["elapsed_s"] > 0 for r in results))
        self.assertEqual(len(list(self.logdir.glob("*.json"))), 3)

    def test_measure_api(self):
        with patch.object(meter, "USAGE", self.base / "usage"):
            code = meter.measure("demo", [sys.executable, "-B", "-c", "raise SystemExit(17)"], self.proj)
        self.assertEqual(code, 17)
        p, = self.logdir.glob("*.json")
        self.assertEqual(json.loads(p.read_text("utf8"))["failure_type"], "child_exit")

    def test_disabled_and_bad_path(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(meter.event("video", frames=20))
        with self.assertRaises(ValueError):
            meter.measure("../outside", [], self.proj)
        # Logging denied must not block the real program.
        blocker = self.base / "blocked"
        blocker.touch()
        with patch.object(meter, "USAGE", blocker):
            status = meter.measure("demo", [sys.executable, "-B", "-c",
                "from pathlib import Path; Path('proof').write_text('ok')"], self.proj)
        self.assertEqual(status, 0)
        self.assertEqual((self.proj / "proof").read_text(), "ok")

    def test_interrupted_last_record(self):
        path = self.base / "partial.jsonl"
        path.write_bytes(b'{"run_id":"x","event_id":"e"}\n{"partial":')
        rows, skipped = meter._read_events(path, "x")
        self.assertEqual((len(rows), skipped), (1, 1))


if __name__ == "__main__":
    unittest.main()
