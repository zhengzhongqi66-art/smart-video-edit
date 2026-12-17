"""Autonomous audio selection on isolated synthetic projects, no user media or model."""
from copy import deepcopy
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import numpy as np

import autosound
import pipeline as p


RATE = 48000


def tone(file, hz=730, samples=RATE, start=0):
    file.parent.mkdir(exist_ok=True, parents=True)
    audio = np.zeros(samples, dtype="<i2")
    t = np.arange(samples-start)/RATE
    audio[start:] = np.rint(9000*np.sin(2*np.pi*hz*t)).astype("<i2")
    with wave.open(str(file), "wb") as out:
        out.setparams((1,2,RATE,0,"NONE",""))
        out.writeframes(audio.tobytes())
    return file


class AutoSoundTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root/"projects"/"demo"
        self.folder.mkdir(parents=True)
        self.audio = self.root/"独立音源"
        self.audio.mkdir()
        p.motion.Image.new("RGB", (160,90), "#19273a").save(self.folder/"take.png")
        tone(self.folder/"a.wav", 440)
        tone(self.folder/"b.wav", 590)
        self.project = dict(schema=1, type="commerce", title="合成测试", canvas=[1080,1920,25],
            accent="#ecd077", audio=None,
            assets={k:dict(path=name,role="source",confirmed=True)
                    for k,name in (("a","a.wav"),("b","b.wav"),("take","take.png"))},
            segments=[dict(id=k, frames=5, layers=[dict(kind="media", src="take")],
                           sound=[dict(src=k, track="original", start=0)])
                      for k in ("a","b")],
            conform=dict(expects_audio=True, reference_sha256="f"*64, timing=dict(gaps=[], sound=[1])))
        self.save()

    def save(self):
        p.save(self.folder/"project.json", self.project)
        p.bind(self.folder, self.project)

    def snapshot(self):
        return {f.name:f.read_bytes() for f in (self.folder/"sources.lock.json", self.folder/"project.json")}

    def run_auto(self, approved=True, dry=False):
        return autosound.prepare(self.folder, self.audio, approved=approved, dry=dry)

    def assert_blocked(self, pattern=None, **options):
        before = self.snapshot()
        result = self.run_auto(**options)
        self.assertFalse(result["ready"], result)
        self.assertFalse(result["applied"])
        self.assertTrue(result["reasons"])
        if pattern:
            self.assertRegex("；".join(result["reasons"]), pattern)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.folder/"history").exists())

    def test_full_mix_wins_replaces_unmatched_plan_and_repeats_safely(self):
        self.project["conform"]["timing"]["gaps"] = [[.05,.12]]
        self.save()
        before = self.snapshot()
        tone(self.audio/"配乐.wav", 1040)
        master = tone(self.audio/"成品混音"/"approved 01.wav", 1230)
        result = self.run_auto()
        self.assertTrue(result["ready"], result)
        self.assertTrue(result["applied"])
        self.assertEqual(result["mode"], "master")
        for name, body in before.items():
            self.assertEqual((Path(result["backup"])/name).read_bytes(), body)
        revised = p.read(self.folder/"project.json")
        self.assertEqual(revised["audio_design"]["approved_source_sha256"], p.digest(master))
        self.assertTrue(revised["audio"]["locked"])
        self.assertEqual(revised["conform"]["prior_audio_match"]["gaps"], [[.05,.12]])
        self.assertFalse(any("sound" in s for s in revised["segments"]))
        after = self.snapshot()
        for repeated in (self.run_auto(), autosound.prepare(self.folder,None)):
            self.assertTrue(repeated["ready"], repeated)
            self.assertFalse(repeated["applied"])
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(len(list((self.folder/"history").iterdir())), 1)
        self.assertFalse((self.folder/"versions").exists())
        tone(master, 1400)
        for changed in (self.run_auto(), autosound.prepare(self.folder,None)):
            self.assertFalse(changed["ready"])
        self.assertEqual(self.snapshot(), after)

    def test_dry_bed_is_independent_continuous_and_idempotent(self):
        tone(self.audio/"BGM_5.wav")
        self.assert_blocked("干声")
        self.assert_blocked("干声", dry="false")
        out = self.run_auto(dry=True)
        self.assertTrue(out["ready"], out)
        self.assertEqual(out["mode"], "bed")
        q = p.read(self.folder/"project.json")
        self.assertEqual([s["sound"][0]["track"] for s in q["segments"]], ["voice","voice"])
        self.assertEqual([s["sound"][1]["start"] for s in q["segments"]], [0,.2])
        self.assertEqual(out["continuity"]["tracks"]["music"], dict(gaps=[], jumps=[]))
        self.assertFalse(self.run_auto(dry=True)["applied"])
        saved = self.snapshot()
        tone(self.audio/"mix.wav", 1600)
        self.assertFalse(self.run_auto(dry=True)["ready"])
        self.assertEqual(self.snapshot(), saved)

    def test_unapproved_sources_never_scanned(self):
        with patch.object(autosound.inventory, "_walk", side_effect=AssertionError):
            self.assert_blocked("未明确确认", approved=False)
            self.assert_blocked("未明确确认", approved=1)

    def test_ambiguous_short_or_misleading_names_do_not_choose(self):
        for name in ("remix", "mastering", "instrumental", "no_music", "无配乐", "clip"):
            tone(self.audio/(name+".wav"))
        self.assert_blocked("明确", dry=True)
        tone(self.audio/"BGM_mix.wav")
        self.assert_blocked("同时", dry=True)
        (self.audio/"BGM_mix.wav").unlink()
        tone(self.audio/"完整混音.wav", 400, samples=19199)
        self.assert_blocked("过短")
        tone(self.audio/"master.wav", 620)
        tone(self.audio/"mix-v2.wav", 820)
        self.assert_blocked("多条")

    def test_silent_or_signal_only_outside_selected_range_blocked(self):
        for start in (0, 20000):
            tone(self.audio/"mix.wav", 0 if not start else 610, start=start)
            self.assert_blocked("静音|有效声音")
        (self.audio/"mix.wav").unlink()
        tone(self.audio/"配乐.wav", 0)
        self.assert_blocked("静音|有效声音", dry=True)

    def test_existing_only_requires_continuity_or_declared_silence(self):
        self.assertFalse(autosound.prepare(self.folder,None)["ready"])
        self.project["segments"][1]["sound"][0].update(src="a", start=.2)
        self.save()
        before = self.snapshot()
        out = autosound.prepare(self.folder,None)
        self.assertTrue(out["ready"], out)
        self.assertEqual(out["mode"], "existing")
        self.assertEqual(self.snapshot(), before)
        for seg in self.project["segments"]:
            seg.pop("sound")
        self.save()
        self.assertFalse(autosound.prepare(self.folder,None)["ready"])
        del self.project["conform"]
        del self.project["audio"]
        self.save()
        self.assertFalse(autosound.prepare(self.folder,None)["ready"])
        self.project["audio"] = None
        self.save()
        self.assertEqual(autosound.prepare(self.folder,None)["mode"], "silent")
        tone(self.audio/"完整混音.wav")
        self.assertEqual(self.run_auto()["mode"], "master")

    def test_reference_same_material_existing_music_locks_and_gap(self):
        tone(self.audio/"对标"/"master.wav")
        self.assert_blocked("明确")
        bed = self.audio/"music"/"track.wav"
        bed.parent.mkdir()
        shutil.copyfile(self.folder/"a.wav", bed)
        self.assert_blocked("同源", dry=True)
        tone(bed, 933)
        base = deepcopy(self.project)
        for change in ("reference","missing","gap","lock","music","old"):
            with self.subTest(change=change):
                self.project = deepcopy(base)
                cue = self.project["segments"][0]["sound"][0]
                if change == "reference":
                    self.project["conform"]["reference_sha256"] = p.digest(bed)
                elif change == "missing":
                    self.project["conform"]["timing"]["gaps"] = [[.03,.04]]
                elif change == "gap":
                    cue["sample_at"] = [1,9600]
                elif change == "lock":
                    cue["locked"] = True
                elif change == "music":
                    cue["track"] = "music"
                else:
                    (self.folder/"versions").mkdir()
                self.save()
                self.assert_blocked(dry=True)

    def test_existing_source_or_promptly_changed_candidate_not_rebound(self):
        master = tone(self.audio/"master.wav")
        original = autosound.soundguard.design
        def changed(*args, **kwargs):
            result = original(*args, **kwargs)
            tone(master, 1170)
            return result
        with patch.object(autosound.soundguard, "design", side_effect=changed):
            self.assert_blocked("改变")
        tone(self.folder/"a.wav", 220)
        self.assert_blocked("改变|变动|绑定")

    def test_project_id_not_confused_with_reference_role(self):
        dest = self.folder.parent / "ref-01"
        self.folder.rename(dest)
        self.folder = dest
        self.project["conform"] = {"expects_audio": False}
        for seg in self.project["segments"]:
            seg.pop("sound")
        self.save()
        self.assertEqual(autosound.prepare(self.folder,None)["mode"], "silent")
        tone(self.audio/"独立-master.wav")
        selected = self.run_auto()
        self.assertTrue(selected["ready"], selected)
        self.assertEqual(selected["mode"], "master")

    def test_role_labels_are_explicit(self):
        for name in ("完整混音.wav", "成品混音-01.wav", "Mix.wav", "A_MASTER_v2.wav", "master/01.wav"):
            self.assertEqual(autosound._role(Path(name)), "master")
        for name in ("配乐.wav", "bgm.wav", "music/01.wav", "背景音乐_02.wav"):
            self.assertEqual(autosound._role(Path(name)), "bed")


if __name__ == "__main__":
    unittest.main()
