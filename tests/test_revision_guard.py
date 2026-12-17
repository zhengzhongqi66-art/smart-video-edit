"""A06/F06: only local synthetic image and sound; no creator media or working drafts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess as sp
import unittest
from uuid import uuid4
import wave

import pipeline as p
import revision
import soundguard
from tests.test_revision import draft, render, snapshot


class RevisionGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.seed = base = cls.root / "seed"
        base.mkdir()
        p.motion.Image.new("RGB", (120,80), "#20473c").save(base/"item.png")
        for name, hz in (("voice", 607), ("music", 241)):
            sp.run(p.motion.FF + ["-f", "lavfi", "-i",
                   f"aevalsrc=0.11*sin(2*PI*({hz}*t+68*t*t)):s=48000:d=2",
                   "-c:a", "pcm_s32le", "-ac", "2", str(base/(name+".wav"))], check=True, timeout=10)
        assets = {}
        for ref, name in (("item","item.png"), ("voice","voice.wav"), ("music","music.wav")):
            assets[ref] = dict(role="source", path=name, confirmed=True, sha256=p.digest(base/name), product="X")
        fact = dict(confirmed=True, value="29元", source="已确认测试条目", product="X")
        evidence = dict(product=dict(id="X", facts={"price":fact}),
                        decisions=[dict(id="a", src="item", claims=["price"]), dict(id="b", src="item", claims=[])])
        project = dict(schema=1, type="commerce", title="合成", canvas=[1920,1080,30],
                       accent="#c1fa4e", assets=assets, audio=None, segments=[], initial_assembly=evidence,
                       audio_design=dict(mode="bed", src="music", dry_confirmed=True,
                                         approved_source_sha256=assets["music"]["sha256"]))
        for i, sid in enumerate(("a", "b")):
            label = dict(kind="reveal", name="title"+sid, text="开场", box=[120,80,650,112],
                         alternatives=[[160,540,650,112]], rise=3)
            project["segments"].append(dict(id=sid, frames=9, label=sid,
                layers=[dict(kind="media",src="item"),label], avoid=[dict(box=[0,0,900,300])],
                sound=[dict(src="music", track="music", start=.1+.3*i, gain_db=-18),
                       dict(src="voice", track="voice", start=.3*i, at=[0,9])]))
        p.save(base/"project.json", project)
        p.bind(base, project)
        version, _ = render(base)
        cls.version = version.name

    def setUp(self):
        self.folder = self.root / uuid4().hex
        shutil.copytree(self.seed, self.folder)
        self.base = self.folder/"versions"/self.version

    def revise(self, edits=(), **options):
        return revision.revise(self.folder, self.version, edits, **options)

    def test_price_requires_bound_current_shot_fact(self):
        old = draft(self.folder)
        for bad in ("titlea=仅需19元", "titlea=买三送一", "titleb=仅需29元"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "价量"):
                self.revise([bad])
        self.assertEqual(draft(self.folder), old)
        self.assertFalse((self.folder/"history").exists())
        self.assertTrue(self.revise(["titlea=仅需29元"])["applied"])

    def test_move_relative_to_displayed_position(self):
        actual = p.read(self.base/"timeline.json")["sections"][0]["labels"][0]["box"]
        self.assertEqual(actual,[160,540,650,112])
        self.revise(moves=["titlea=-16,18"])
        version, _ = render(self.folder)
        updated = p.read(version/"timeline.json")["sections"][0]["labels"][0]["box"]
        self.assertEqual(updated,[144,558,650,112])

    def test_real_bed_stays_continuous_without_retiming_the_voice(self):
        before = p.read(self.base/"project.json")
        initial = snapshot(self.base)
        report = self.revise(deltas=["a=+12"])
        after = p.read(self.folder/"project.json")
        self.assertFalse(soundguard.inspect(after)["blocked"])
        self.assertEqual([s["sound"][1] for s in before["segments"]],
                         [s["sound"][1] for s in after["segments"]])
        self.assertEqual(report["music_edits"],[
            dict(segment="a", src="music", before_samples=[4800,19200], after_samples=[4800,38400]),
            dict(segment="b", src="music", before_samples=[19200,33600], after_samples=[38400,52800])])
        _, output = render(self.folder)
        self.assertEqual(report["audio_key"],output["audio_cache"])
        self.assertEqual([x["source_key"] for x in report["timeline"]],[r["source"] for r in output["segments"]])
        file = self.folder/"cache"/output["stems"]["folder"]/"audio.json"
        audio = p.read(file)
        self.assertEqual([x["source_sample"] for x in audio["clips"] if x["track"]=="music"],[4800,38400])
        self.assertEqual([x["source_sample"] for x in audio["clips"] if x["track"]=="voice"],[0,14400])
        with wave.open(str(file.with_name("music.wav")), "rb") as f:
            self.assertEqual(f.getnframes(), 48000)
        self.assertEqual(snapshot(self.base), initial)

    def test_pending_or_concurrently_replaced_draft_not_overwritten(self):
        self.revise(["titlea=先改这里"])
        pending = draft(self.folder)
        with self.assertRaisesRegex(ValueError, "未出片"):
            self.revise(["titleb=另一段"])
        self.assertEqual(draft(self.folder), pending)
        self.revise()  # explicitly restore the parent version
        args = revision._draft(self.folder, self.version, ["titleb=预检"], [], [])
        self.revise(["titlea=新的修改"])
        current = draft(self.folder)
        with self.assertRaisesRegex(ValueError, "工作稿"):
            revision._install(self.folder,*args)
        self.assertEqual(draft(self.folder), current)
        self.assertFalse(list(self.folder.glob("*.draft")))

    def test_unapproved_or_locked_music_cannot_be_automatically_slid(self):
        for kind in ("unapproved","locked","excluded"):
            with self.subTest(kind=kind):
                q = p.read(self.base/"project.json")
                if kind == "unapproved":
                    del q["audio_design"]
                elif kind == "locked":
                    q["segments"][1]["locks"]=["audio"]
                else:
                    q["assets"]["music"]["exclude"]=[[.85,1]]
                p.save(self.folder/"project.json", q)
                version, _ = render(self.folder)
                old = draft(self.folder)
                with self.assertRaises(ValueError):
                    revision.revise(self.folder, version.name, [], deltas=["a=+12"])
                self.assertEqual(draft(self.folder), old)
