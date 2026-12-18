"""Migration exercises with generated signals, movable local files and fake review decisions."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
import sys
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import delivery
import director
import pipeline as p
import relink
import review


def tree(base):
    return {f.relative_to(base).as_posix(): p.digest(f) if f.is_file() else None
            for f in base.rglob("*")}


class RelinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        for module in (director, review):
            override = patch.object(module, "ROOT", cls.root)
            override.start()
            cls.addClassCleanup(override.stop)
        cls.seed = cls.root / "seed"
        old = cls.seed / "old"
        old.mkdir(parents=True)
        p.motion.Image.new("RGB", (192, 108), "#1a3250").save(old / "cover.png")
        sp.run(p.motion.FF + ["-f", "lavfi", "-i", "testsrc2=size=192x108:rate=30:duration=0.4",
                              "-f", "lavfi", "-i", "sine=frequency=730:sample_rate=48000:duration=0.4",
                              "-c:v", "libx264", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac",
                              str(old / "take.mp4")], check=True, timeout=20)
        project = dict(schema=1, type="intro", title="Synthetic", canvas=[1920, 1080, 30],
                       accent="#85fabb", audio=None, assets={
                           "card": dict(path="old/cover.png", role="source", confirmed=True),
                           "clip": dict(path="old/take.mp4", role="source", confirmed=True,
                                        sha256=p.digest(old / "take.mp4"))}, segments=[
                           dict(id="first", frames=6, label="cover", layers=[dict(kind="media", src="card")]),
                           dict(id="show", frames=12, label="take", protect=True,
                                layers=[dict(kind="media", src="clip", fit="contain")],
                                sound=[dict(track="original", src="clip", locked=True)],
                                captions=[dict(at=[1, 10], text="合成测试")])])
        p.bind(cls.seed, project)
        p.save(cls.seed / "project.json", project)
        with patch.object(p, "event"), redirect_stdout(StringIO()):
            p.render(cls.seed, project)
        cls.version, = [f.name for f in (cls.seed / "versions").iterdir()]

    def setUp(self):
        self.folder = self.root / "projects" / uuid4().hex
        shutil.copytree(self.seed, self.folder)
        self.old = self.folder / "old"
        self.base = self.folder / "versions" / self.version
        self.moved = self.root / uuid4().hex
        self.moved.mkdir()

    def cli(self, apply=False, code=0):
        args = [self.folder.name, self.version, str(self.moved)]
        reply = StringIO()
        with redirect_stdout(reply):
            self.assertEqual(relink.cli(args + (["--apply"] if apply else [])), code)
        return json.loads(reply.getvalue())

    def render_new(self):
        with patch.object(p, "event"), redirect_stdout(StringIO()):
            p.render(self.folder, p.read(self.folder / "project.json"))
        new, = [v for v in self.base.parent.iterdir() if v != self.base]
        result = p.read(new / "result.json")
        self.assertEqual(result["parent"], self.version)
        audit = delivery.verify(self.folder, new.name)
        self.assertEqual((audit["technical"], audit["frames"], audit["captions"]), ("pass", 18, 1))
        self.assertTrue(audit["sound"])
        return new, result

    def test_moved_renamed_review_draft_reopen_and_reuse(self):
        review.confirm(self.folder, self.version, all_segments=True, creator_confirmed=True,
                       evidence="synthetic-only")
        (self.old / "take.mp4").rename(self.moved / "renamed.mp4")
        (self.old / "cover.png").rename(self.moved / "海报.png")
        (self.moved / "take.mp4").write_bytes(b"wrong source, same name")
        shutil.copyfile(self.moved / "海报.png", self.moved / "duplicate.png")
        # Neither a stale draft lock nor an unrelated pending title can override the selected snapshot.
        p.save(self.folder / "sources.lock.json", {"card": "0"*64})
        (self.folder / "project.json").write_bytes(b'\xef\xbb\xbf{"title":"pending"}\r\n')
        before = {name: (self.folder / name).read_bytes() for name in relink.DRAFT}
        frozen, sources, original = tree(self.base), tree(self.moved), tree(self.folder)
        preview = self.cli()
        self.assertTrue(preview["ready"])
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["changed_names"], ["clip"])
        self.assertEqual(preview["matches"]["clip"]["path"], "renamed.mp4")
        self.assertEqual(preview["matches"]["card"]["identical_copies"], 2)
        self.assertEqual(tree(self.folder), original)
        applied = self.cli(apply=True)
        self.assertTrue(applied["applied"])
        keep = self.folder / applied["backup"]
        self.assertEqual({n: (keep / n).read_bytes() for n in relink.DRAFT}, before)
        project = p.read(self.folder / "project.json")
        self.assertEqual(project["title"], "Synthetic")
        self.assertEqual(project["parent"], self.version)
        self.assertEqual(p.read(self.folder / "sources.lock.json"), p.read(self.base / "sources.lock.json"))
        self.assertEqual(Path(project["assets"]["clip"]["path"]), self.moved / "renamed.mp4")
        linked = tree(self.folder)
        self.assertFalse(self.cli(apply=True)["applied"])
        self.assertEqual(tree(self.folder), linked)
        new, result = self.render_new()
        self.assertTrue(all(row["reused"] for row in result["segments"]))
        self.assertTrue(result["audio_reused"])
        self.assertEqual(p.digest(new / "movie.mp4"), p.digest(self.base / "movie.mp4"))
        self.assertTrue(review.status(self.folder, self.version)["creator_approved"])
        self.assertEqual(review.status(self.folder, new.name)["sections"]["show"]["status"], "confirmed_unchanged")
        self.assertEqual(tree(self.base), frozen)
        self.assertEqual(tree(self.moved), sources)

    def test_rebuild_without_draft_or_cache_after_partial_move(self):
        (self.old / "take.mp4").rename(self.moved / "clip.mp4")
        (self.folder / "cache").rename(self.root / uuid4().hex)
        for name in relink.DRAFT:
            (self.folder / name).unlink()
        info = self.cli(apply=True)
        self.assertEqual(info["matches"]["card"]["status"], "retained")
        self.assertEqual(info["reused_video"], [])
        self.assertFalse(info["reused_audio"])
        _, result = self.render_new()
        self.assertTrue(all(not s["reused"] for s in result["segments"]))
        self.assertFalse(result["audio_reused"])

    def test_wrong_digest_and_reference_only_fail_closed(self):
        for label in ("参考", "对标", "待确认", "未确认素材", "unapproved"):
            location = self.moved / label
            location.mkdir()
            shutil.copyfile(self.old / "take.mp4", location / "right.mp4")
            with self.assertRaises(ValueError):
                relink.relink(self.folder, self.version, location, apply=True)
        (self.old / "take.mp4").unlink()
        (self.moved / "take.mp4").write_bytes(b"wrong bytes")
        before = tree(self.folder)
        report = self.cli(apply=True, code=2)
        self.assertEqual(report["missing"], ["clip"])
        self.assertEqual(report["changed_names"], ["clip"])
        self.assertFalse(report["ready"] or report["applied"])
        self.assertEqual(tree(self.folder), before)

    def test_snapshot_integrity_and_permission_check_before_search(self):
        with patch.object(relink, "_index", side_effect=AssertionError("must not scan")):
            project = p.read(self.base / "project.json")
            project["assets"]["card"]["confirmed"] = False
            p.save(self.base / "project.json", project)
            with self.assertRaisesRegex(ValueError, "冻结版"):
                relink.relink(self.folder, self.version, self.moved)
            r = p.read(self.base / "result.json")
            r["sidecars"]["project.json"] = p.digest(self.base / "project.json")
            p.save(self.base / "result.json", r)
            with self.assertRaisesRegex(ValueError, "未确认"):
                relink.relink(self.folder, self.version, self.moved, apply=True)
            self.assertFalse((self.folder / "history").exists())

    def test_change_during_scan_is_not_bound(self):
        target = self.moved / "new.mp4"
        (self.old / "take.mp4").rename(target)
        index = relink._index
        def changed(root):
            result = index(root)
            target.write_bytes(b"changed after measurement")
            return result
        before = tree(self.folder)
        with patch.object(relink, "_index", changed), self.assertRaises(ValueError):
            relink.relink(self.folder, self.version, self.moved, apply=True)
        self.assertEqual(tree(self.folder), before)

    def test_draft_edited_during_search_is_preserved(self):
        (self.old / "take.mp4").rename(self.moved / "clip.mp4")
        index = relink._index
        def changed(root):
            result = index(root)
            p.save(self.folder / "project.json", {"title": "edited concurrently"})
            return result
        with patch.object(relink, "_index", changed), self.assertRaisesRegex(ValueError, "工作稿已改变"):
            relink.relink(self.folder, self.version, self.moved, apply=True)
        self.assertEqual(p.read(self.folder / "project.json")["title"], "edited concurrently")
        self.assertFalse((self.folder / "history").exists())

    @unittest.skipUnless(os.name == "nt", "Windows command entry")
    def test_distributed_command_default_is_read_only_then_render(self):
        runtime = ("director.cmd", "src/director.py", "src/pipeline.py", "src/smoothness.py", "src/relink.py", "src/revision.py",
                   "src/delivery.py", "src/inventory.py", "src/references.py", "src/motion.py", "src/meter.py",
                   "src/syncmix.py", "src/soundtrack.py", "src/editclock.py", "src/receipt.py", "src/ledger.py", "components/__init__.py",
                   "components/bridge.py", "components/numeric.cjs", "components/canvas.py")
        for name in runtime:
            target = self.root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(Path(__file__).resolve().parents[1] / name, target)
        env = dict(os.environ, H3_EDIT_PY=sys.executable, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        def run(*args):
            result = sp.run([os.environ["COMSPEC"], "/d", "/c", "director.cmd", *map(str, args)],
                            cwd=self.root, env=env, stdout=sp.PIPE, stderr=sp.STDOUT,
                            encoding="utf8", errors="replace", timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout)
            return json.loads(result.stdout.strip().splitlines()[-1])
        (self.old / "take.mp4").rename(self.moved / "moved.mp4")
        args = ("relink", self.folder.name, self.version, self.moved)
        before = tree(self.folder)
        self.assertFalse(run(*args)["applied"])
        self.assertEqual(tree(self.folder), before)
        self.assertTrue(run(*args, "--apply")["applied"])
        receipt = run("render", self.folder.name)
        self.assertEqual(receipt["parent"], self.version)
        self.assertEqual(run("delivery", "verify", self.folder.name, receipt["version"])["technical"], "pass")

    def test_restore_prior_draft_if_second_publication_fails(self):
        (self.old / "take.mp4").rename(self.moved / "clip.mp4")
        p.save(self.folder / "sources.lock.json", {"card": "0"*64})
        before = {name: (self.folder / name).read_bytes() for name in relink.DRAFT}
        replace = os.replace
        def fail(src, dst):
            if dst == self.folder / "sources.lock.json":
                raise OSError("synthetic sharing conflict")
            return replace(src, dst)
        with patch.object(os, "replace", fail), self.assertRaisesRegex(OSError, "synthetic"):
            relink.relink(self.folder, self.version, self.moved, apply=True)
        self.assertEqual({n: (self.folder / n).read_bytes() for n in relink.DRAFT}, before)


if __name__ == "__main__":
    unittest.main()
