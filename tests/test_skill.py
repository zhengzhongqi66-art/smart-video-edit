"""Exercise the actual repository skill in a clean copy. Never use a creator project."""
import json
from pathlib import Path
import subprocess as sp
import sys

from pipeline import digest, read, save
from tests.test_batch import LocalBatch


class ProjectSkill(LocalBatch):
    def test_probe_from_another_working_directory_without_writes(self):
        script = self.app / ".agents/skills/smart-video-edit/scripts/workflow.py"
        direct = sp.run([sys.executable, "-B", "-X", "utf8", str(script), "doctor"],
                        cwd=self.jobs, env=self.env, check=True, capture_output=True)
        result = self.cmd("skill", "doctor")
        self.assertEqual(result, json.loads(direct.stdout))
        self.assertTrue(result["ready"])
        for name in ("cut-as-code", "agentcut", "motionsmith", "encoders", "presets"):
            self.assertTrue(result["checks"][name]["ok"])
        self.assertFalse(any((self.app / name).exists() for name in (".local", "projects", "usage")))
        self.assertEqual(self.cmd("trial", "status")["auto_review"], False)

    def test_two_rounds_select_only_one_doubt_then_resume_by_ticket_and_verify_receipt(self):
        source = self.jobs / "未命名素材"
        self.pictures(source, ["effect", "demo", "demo-2", "work", "work-2"])
        first = self.cmd("skill", "plan", source, "--type", "intro", code=2)
        current = first
        for name, filename in (("demo", "demo-2.png"), ("work", "work.png")):
            job = current["jobs"][0]
            self.assertEqual(job["status"], "needs_judgment")
            mid = "m" + digest(source / filename)[:16]
            response = self.cmd("skill", "answer", current["ticket"], job["project"],
                                "--assign", f"{name}={mid}")
            self.assertEqual(response["recorded"], {name:mid})
            self.assertFalse(response["rendered"])
            current = self.cmd("skill", "resume", current["ticket"], code=2 if name == "demo" else 0)
        approved = current["ticket"]
        selected = current["jobs"][0]
        self.assertEqual(selected["status"], "planned")
        self.assertNotEqual(approved, first["ticket"])
        self.assertEqual(len([d for d in selected["decisions"] if d.get("manual")]), 2)
        permit = ["--approved-sources", "--preview"]
        rejected = self.cmd("skill", "resume", first["ticket"], *permit, code=2)
        self.assertEqual(rejected["counts"], {"error":1})
        self.assertFalse((self.app / "projects").exists())
        preview = self.cmd("skill", "resume", approved, *permit)["jobs"][0]
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(preview["shot_map"], selected["shot_map"])
        self.assertEqual(preview["project"], selected["project"])
        self.assertFalse(preview["human_approved"])
        self.assertGreater(preview["usage"]["elapsed_s"], 0)
        movie = Path(preview["movie"])
        self.assertEqual(read(movie.parent / "project.json")["shot_map"], selected["shot_map"])
        receipt = self.cmd("skill", "locate", preview["project"], preview["version"], "--at", "3.2")
        self.assertEqual(receipt["position"]["segment"], "demo")
        self.assertEqual(receipt["position"]["sources"][0]["asset"], "m"+digest(source / "demo-2.png")[:16])
        self.assertEqual(receipt["sha256"], digest(movie))
        self.assertEqual(receipt["usage"], preview["usage"])
        ledger = {f.name:digest(f) for f in (self.app/"usage").glob("*/*.json")}
        again = self.cmd("skill", "resume", approved, *permit)["jobs"][0]
        self.assertEqual(again["status"], "reused")
        self.assertEqual(again["prior"]["sha256"], receipt["sha256"])
        self.assertFalse(again["rendered_now"])
        self.assertEqual(ledger, {f.name:digest(f) for f in (self.app/"usage").glob("*/*.json")})
        self.assertFalse(list((self.app / "projects").glob("*/exports")))
        self.assertFalse((self.app / ".local/trials").exists())

    def test_missing_approval_or_changes_block_render_even_if_paths_are_the_same(self):
        source = self.jobs / "介绍" / "介绍一"
        self.pictures(source, ["effect", "demo", "work"])
        flags = ["--approved-sources", "--preview"]
        self.cmd("skill", "plan", self.jobs, *flags, code=2)
        plan = self.cmd("skill", "plan", self.jobs)
        ticket = plan["ticket"]
        self.cmd("skill", "resume", ticket, "--preview", code=2)
        self.cmd("skill", "resume", ticket, "--approved-sources", code=2)
        self.cmd("skill", "answer", ticket, "auto-" + "0"*20, "--assign", "demo=m11", code=2)
        (source / "work.png").write_bytes((source / "demo.png").read_bytes())
        stale = self.cmd("skill", "resume", ticket, *flags, code=2)["jobs"][0]
        self.assertIn("变化", stale["reasons"][0])
        self.pictures(source.parent / "未授权的新目录", ["effect", "demo", "work"])
        result = self.cmd("skill", "resume", ticket, *flags, code=2)
        self.assertIn("目录有增减", result["error"])
        path = self.app / ".local/skill/tickets" / (ticket + ".json")
        data = read(path)
        data["options"].append("--preview")
        save(path, data)
        self.assertIn("任务内容", self.cmd("skill", "resume", ticket, code=2)["error"])
        self.assertFalse((self.app / "projects").exists())
        self.assertFalse((self.app / "usage").exists())

    def test_missing_is_not_a_choice_and_unlabelled_can_be_resolved(self):
        first = self.jobs / "介绍" / "A"
        second = self.jobs / "介绍" / "B"
        self.pictures(first, ["effect", "work"])
        self.pictures(second, ["effect", "work", "clip01"])
        plan = self.cmd("skill", "plan", self.jobs, code=2)
        a, b = plan["jobs"]
        self.assertFalse(read(Path(a["question"]))["can_assign"])
        question = read(Path(b["question"]))
        self.assertTrue(question["can_assign"])
        candidate, = question["candidates"]
        self.assertEqual(candidate["path"], "clip01.png")
        reply = ("skill", "answer", plan["ticket"], b["project"], "--assign")
        self.cmd(*reply, "work="+candidate["id"], code=2)
        self.cmd(*reply, "demo="+candidate["id"])
        again = self.cmd("skill", "resume", plan["ticket"], code=2)
        self.assertEqual(again["counts"], {"planned": 1, "needs_judgment": 1})
        self.assertFalse((self.app / "projects").exists())
