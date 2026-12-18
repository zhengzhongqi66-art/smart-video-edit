"""Read the skill's public indexes outside the working directory."""
import json
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path


class IndexTest(unittest.TestCase):
    def lookup(self, kind, *query):
        root = Path(__file__).resolve().parents[1]
        script = root / ".agents/skills/smart-video-edit/scripts/workflow.py"
        with tempfile.TemporaryDirectory() as temp:
            result = sp.run([sys.executable, "-B", "-X", "utf8", str(script), kind, *query],
                            capture_output=True, check=True, cwd=temp, timeout=30)
            self.assertEqual(list(Path(temp).iterdir()), [])
        info = json.loads(result.stdout)
        self.assertEqual(info["count"], len(info["matches"]))
        return info["matches"]

    def test_route_guards(self):
        rows = self.lookup("routes")
        self.assertGreaterEqual(len(rows), 20)
        self.assertTrue(any(row["入口"].startswith("skill locate P V") for row in rows))
        for row in rows:
            if row["入口"].startswith("skill resume T --"):
                self.assertIn("--approved-sources", row["入口"])
        self.assertEqual(self.lookup("routes", "没有此项; render P"), [])

    def test_flow_scope(self):
        rows = self.lookup("routes")
        choices = {r["入口"] for r in rows if r["入口"].startswith("flow ")}
        self.assertEqual(choices, {"flow title","flow trail","flow tone","flow align","flow score","flow classical"})
        self.assertEqual([r["入口"] for r in self.lookup("routes","粒子聚字")], ["flow title"])

    def test_data_filter(self):
        self.assertEqual(self.lookup("data", "TIMELINE.JSON")[0]["路径"], "V/timeline.json")
        self.assertTrue(any("run_id" in row["内容与主键"] for row in self.lookup("data", "result.json")))
