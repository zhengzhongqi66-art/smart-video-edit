"""Continuity gate tests: generated tones, isolated snapshots and simulated decisions only."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import numpy as np

import delivery
import pipeline as p
import review
import soundguard as guard


RATE = 48000


def _tone(path, frequency, n=RATE):
    t = np.arange(n)/RATE
    data = np.rint(11000*np.sin(2*np.pi*frequency*t)).astype("<i2")
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1,2,RATE,0,"NONE",""))
        stream.writeframes(data.tobytes())
    return path


def _decode(path):
    return np.frombuffer(subprocess.check_output(p.motion.FF + [
        "-xerror", "-protocol_whitelist", "file,pipe", "-i", str(path),
        "-map", "0:a:0", "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"]), dtype="<f4")


def _amplitude(pcm, frequency, at):
    """Measure a known tone in an independent 100 ms section of the delivered AAC."""
    n = RATE//10
    start = round(at*RATE)
    return abs(pcm[start:start+n] @ np.exp(-2j*np.pi*frequency*np.arange(n)/RATE))*2/n


class SoundguardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "projects" / "mock"
        self.folder.mkdir(parents=True)
        for module in (review, delivery):
            mock = patch.object(module, "ROOT", self.root)
            mock.start()
            self.addCleanup(mock.stop)
        p.motion.Image.new("RGB", (160,90), "#243247").save(self.folder/"shot.png")
        _tone(self.folder/"a.wav", 440)
        _tone(self.folder/"b.wav", 760)
        self.bed = _tone(self.root/"music.wav", 1200)
        self.master = _tone(self.root/"master.wav", 1600)
        assets = {k:dict(role="source", confirmed=True, path=file)
                  for k,file in (("take","shot.png"), ("a","a.wav"), ("b","b.wav"))}
        segments = [dict(id=k, label=k, frames=6, layers=[dict(kind="media", src="take")],
                         sound=[dict(track="original", src=k, start=0)]) for k in ("a","b")]
        self.plan = dict(schema=1, type="commerce", title="本机合成试片", canvas=[1920,1080,30],
            accent="#90bbdf", audio=None, assets=assets, segments=segments,
            conform=dict(reference_sha256="f"*64, expects_audio=True,
                         timing=dict(gaps=[], sound=[dict(src="a"),dict(src="b")]),
                         review=[dict(id="a", issue="保留画面复核"),dict(issue="旧声音待复核")]))
        self.locks = p.bind(self.folder, self.plan)
        p.save(self.folder/"project.json", self.plan)

    def design(self, path=None, mode="bed", **options):
        return guard.design(self.folder, self.plan, self.locks, path or self.bed, mode, **options)

    def cli(self, *args):
        with patch("director.project_folder", return_value=self.folder), redirect_stdout(StringIO()) as out:
            guard.cli(["mock", *map(str,args)])
        return json.loads(out.getvalue())

    def render(self, project):
        with patch.object(p, "event"), redirect_stdout(StringIO()):
            p.render(self.folder, project)
        return next((self.folder/"versions").iterdir()).name

    def test_even_fully_covered_original_must_not_change_track(self):
        for change in (dict(src="b", start=0), dict(src="a", start=.3),
                       dict(src="a", start=.2, gain_db=-1), dict(src="a", start=.2+1/RATE)):
            with self.subTest(change=change):
                q = deepcopy(self.plan)
                q["segments"][1]["sound"][0].update(change)
                status = guard.inspect(q)
                self.assertEqual(status["uncovered"], [])
                self.assertEqual(status["tracks"]["original"]["jumps"], [.2])
                self.assertTrue(status["blocked"])
                with self.assertRaisesRegex(ValueError, "换源|跳切|连续性"):
                    self.render(q)
        self.assertFalse((self.folder/"versions").exists())
        self.plan["segments"][1]["sound"][0].update(src="a", start=.2)
        self.assertFalse(guard.require(self.plan)["blocked"])

    def test_one_sample_gap_and_unmatched_reference_remain_blocked(self):
        self.plan["segments"][0]["sound"][0]["sample_at"] = [0,9599]
        self.plan["segments"][1]["sound"][0].update(src="a", start=9599/RATE)
        report = guard.inspect(self.plan)
        self.assertEqual(report["uncovered"], [[9599/RATE, .2]])
        self.assertTrue(report["blocked"])
        self.plan["conform"]["timing"]["gaps"] = [[.001,.002]]
        with self.assertRaisesRegex(ValueError, "缺口|未匹配"):
            self.design(dry=True)
        self.plan["segments"][0]["sound"] = []
        self.plan["segments"][1]["sound"] = []
        self.assertTrue(guard.inspect(self.plan)["blocked"])

    def test_locks_blind_overlay_and_duplicate_audio_rejected(self):
        with self.assertRaises(ValueError):
            self.design()
        with self.assertRaisesRegex(ValueError, "重复"):
            self.design(self.folder/"a.wav", dry=True)
        clone = self.root/"duplicate.wav"
        shutil.copyfile(self.folder/"b.wav", clone)
        with self.assertRaisesRegex(ValueError, "重复"):
            self.design(clone, dry=True)
        self.plan["segments"][0]["sound"].append(dict(src="b", track="music"))
        self.assertTrue(guard.inspect(self.plan)["blocked"])
        with self.assertRaisesRegex(ValueError, "存在配乐|重复"):
            self.design(dry=True)
        self.plan["segments"][0]["sound"].pop()
        for mode in ("master","bed"):
            for lock in ("clip","segment","whole"):
                with self.subTest(mode=mode, lock=lock):
                    q = deepcopy(self.plan)
                    if lock == "clip":
                        q["segments"][0]["sound"][0]["locked"] = True
                    elif lock == "segment":
                        q["segments"][0]["locks"] = ["audio"]
                    else:
                        q["audio"] = dict(src="a", locked=True)
                    with self.assertRaisesRegex(ValueError, "锁定"):
                        guard.design(self.folder, q, self.locks, self.master, mode, dry=mode=="bed")
        for seg in self.plan["segments"]:
            seg.pop("sound")
        with self.assertRaisesRegex(ValueError, "人声"):
            self.design(dry=True)

    def test_reference_directory_digest_and_short_file(self):
        for name in ("对标片", "仅供参考", "待确认"):
            path = self.root / name / "clip.wav"
            path.parent.mkdir()
            shutil.copyfile(self.bed, path)
            with self.assertRaisesRegex(ValueError, "参考|对标"):
                self.design(path, dry=True)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            self.design(_tone(self.root/"short.wav", 860, 19199), dry=True)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            self.design(self.master, "master", start=.6001)
        self.plan["conform"]["reference_sha256"] = p.digest(self.master)
        with self.assertRaisesRegex(ValueError, "对标"):
            self.design(self.master, "master")

    def test_confirmation_is_boolean_not_a_truthy_string_or_number(self):
        q, _, _ = self.design(dry=True)
        for unconfirmed in ("false", "true", 1, None):
            with self.subTest(value=unconfirmed):
                with self.assertRaises(ValueError):
                    self.design(dry=unconfirmed)
                q["audio_design"]["dry_confirmed"] = unconfirmed
                self.assertTrue(guard.inspect(q)["blocked"])

    def test_design_is_bound_to_approved_id_digest_and_actual_track(self):
        for mode in ("bed", "master"):
            source = self.bed if mode == "bed" else self.master
            project, _, _ = self.design(source, mode, dry=mode == "bed")
            approved = project["audio_design"]["src"]
            self.assertEqual(project["audio_design"]["approved_source_sha256"], p.digest(source))
            for field in ("asset", "approval", "id", "track"):
                with self.subTest(mode=mode, changed=field):
                    q = deepcopy(project)
                    if field == "asset":
                        q["assets"][approved]["sha256"] = "c"*64
                    if field == "approval":
                        q["audio_design"]["approved_source_sha256"] = "c"*64
                    if field == "id":
                        q["audio_design"]["src"] = "other"
                        q["assets"]["other"] = deepcopy(q["assets"][approved])
                    if field == "track":
                        # Replace the entire track to avoid introducing a splice.
                        # Mere continuity must not make this replacement valid.
                        if mode == "bed":
                            for seg in q["segments"]:
                                seg["sound"][-1]["src"] = "a"
                            self.assertEqual(guard.coverage(q)["tracks"]["music"]["jumps"], [])
                        else:
                            q["audio"]["src"] = "a"
                    with self.assertRaisesRegex(ValueError, "音源|已确认"):
                        guard.require(q)

    def test_cli_dry_run_and_approval(self):
        before = (self.folder/"project.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "独立音源|确认"):
            self.cli("--bed", self.bed, "--dry-confirmed", "--apply")
        with self.assertRaises(ValueError):
            self.cli("--bed", self.bed, "--approved-audio", "--apply")
        result = self.cli("--bed", self.bed, "--approved-audio", "--dry-confirmed")
        self.assertFalse(result["applied"])
        self.assertEqual((self.folder/"project.json").read_bytes(), before)
        self.assertEqual(p.read(self.folder/"sources.lock.json"), self.locks)
        self.assertFalse((self.folder/"history").exists())

    def test_bed_survives_both_voice_segments_and_real_delivery(self):
        before = (self.folder/"project.json").read_bytes()
        result = self.cli("--bed", self.bed, "--approved-audio", "--dry-confirmed",
                          "--gain", -10, "--start", .125, "--apply")
        self.assertTrue(result["applied"])
        self.assertEqual((Path(result["backup"])/"project.json").read_bytes(), before)
        project = p.read(self.folder/"project.json")
        a,b = project["segments"]
        self.assertEqual([s["sound"][-1]["start"] for s in (a,b)], [.125,.325])
        self.assertEqual([s["sound"][0]["track"] for s in (a,b)], ["voice","voice"])
        self.assertEqual(result["tracks"]["music"], dict(gaps=[], jumps=[]))
        self.assertFalse(result["blocked"])
        for change in (dict(start=.30), dict(gain_db=-7), dict(src="a"), dict(at=[1,6])):
            q = deepcopy(project)
            q["segments"][1]["sound"][-1].update(change)
            self.assertTrue(guard.inspect(q)["blocked"])
        version = self.render(project)
        self.assertTrue(delivery.verify(self.folder, version)["sound"])
        with self.assertRaisesRegex(ValueError, "确认"):
            delivery.export(self.folder, version)
        review.confirm(self.folder, version, creator_confirmed=True, evidence="fixture-only", all_segments=True)
        exported = delivery.export(self.folder, version, with_stems=True)
        out = Path(exported["folder"])
        self.assertTrue(out.is_relative_to(self.folder))
        pcm = _decode(out/"movie.mp4")
        for time, voice, absent in ((.05,440,760),(.25,760,440)):
            self.assertGreater(_amplitude(pcm, voice, time), .15)
            self.assertLess(_amplitude(pcm, absent, time), .005)
            self.assertGreater(_amplitude(pcm, 1200, time), .01)
        self.assertTrue((out/"tracks/music.wav").is_file())

    def test_approved_master_and_prior_gap_history(self):
        self.plan["conform"]["timing"]["gaps"] = [[.1,.14]]
        p.save(self.folder/"project.json", self.plan)
        result = self.cli("--master", self.master, "--approved-audio", "--apply")
        self.assertFalse(result["blocked"])
        q = p.read(self.folder/"project.json")
        self.assertTrue(q["audio"]["locked"])
        self.assertFalse(any(s.get("sound") for s in q["segments"]))
        self.assertEqual(q["conform"]["prior_audio_match"]["gaps"], [[.1,.14]])
        self.assertEqual(q["conform"]["timing"]["gaps"], [])
        self.assertEqual(q["conform"]["review"][0]["id"], "a")
        version = self.render(q)
        checked = delivery.verify(self.folder, version)
        pcm = _decode(checked["movie"])
        for t in (.05,.25):
            self.assertGreater(_amplitude(pcm, 1600, t), .15)
            self.assertLess(_amplitude(pcm, 440, t), .005)
        before = p.digest(self.folder/"project.json")
        with self.assertRaisesRegex(ValueError, "全新计划|既有"):
            self.cli("--version", version, "--master", self.master, "--approved-audio", "--apply")
        self.assertEqual(p.digest(self.folder/"project.json"), before)

    def test_legacy_switched_track_snapshot_cannot_be_exported(self):
        # Emulate a pre-guard fixture in this temporary root. No real approval or project.
        with patch.object(guard, "require"):
            version = self.render(self.plan)
        self.assertTrue(delivery.verify(self.folder, version)["sound"])
        review.confirm(self.folder, version, creator_confirmed=True, evidence="legacy-fixture-only",
                       all_segments=True)
        with self.assertRaisesRegex(ValueError, "声音连续性|换源|跳切"):
            delivery.export(self.folder, version, with_stems=True)
        self.assertFalse((self.folder/"exports").exists())


if __name__ == "__main__":
    unittest.main()
