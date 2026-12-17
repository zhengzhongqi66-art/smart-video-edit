"""A07: a successful decode, or approval of surviving shots, is not a release."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import delivery
import pipeline as p
import review


def render(folder, project, **options):
    prior = set(folder.glob("versions/*/result.json"))
    with patch.object(p, "event"), redirect_stdout(StringIO()):
        p.render(folder, project, **options)
    result, = set(folder.glob("versions/*/result.json")) - prior
    return result.parent


class ReviewSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.seed = cls.root / "fixture"
        cls.seed.mkdir()
        for module in (review, delivery):
            mocked = patch.object(module, "ROOT", cls.root)
            mocked.start()
            cls.addClassCleanup(mocked.stop)
        subprocess.run(p.motion.FF + [
            "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=419:sample_rate=48000:duration=1",
            "-c:v", "libx264", "-bf", "0", "-c:a", "aac", "-ac", "2",
            str(cls.seed / "take.mp4")], check=True)
        cls.spec = dict(schema=1, title="合成测试", type="intro", canvas=[1920, 1080, 30],
                        accent="#94d42d", audio=None,
                        assets={"s": dict(role="source", confirmed=True, path="take.mp4")},
                        segments=[])
        for i, sid in enumerate(("a", "b", "c")):
            cls.spec["segments"].append(dict(
                id=sid, frames=6, label=sid, protect=True,
                layers=[dict(kind="media", src="s", start=i/5, fit="contain")],
                sound=[dict(track="original", src="s", start=i/5, locked=True)]))
        p.bind(cls.seed, cls.spec)
        cls.version = render(cls.seed, cls.spec).name

    def setUp(self):
        self.folder = self.root / "projects" / uuid4().hex
        shutil.copytree(self.seed, self.folder)
        self.base = self.folder / "versions" / self.version
        self.result = p.read(self.base / "result.json")
        self.stems = self.result["stems"]
        self.tracks = self.folder / "cache" / self.stems["folder"]

    def confirm(self, version, segment=None):
        return review.confirm(self.folder, version, creator_confirmed=True, evidence="fixture",
                              segment=segment, all_segments=segment is None)

    def test_deletion_requires_seam_confirmation_and_new_context(self):
        baseline = deepcopy(self.spec)
        for seg in baseline["segments"]:
            del seg["sound"]
            del seg["protect"]
        parent = render(self.folder, baseline).name
        self.confirm(parent)
        for index, boundary, anchor in [(1, 6, "c"), (0, 0, "b"), (2, 12, "b")]:
            with self.subTest(index=index):
                edited = deepcopy(baseline)
                edited["parent"] = parent
                removed = edited["segments"].pop(index)["id"]
                child = render(self.folder, edited).name
                data = review.status(self.folder, child)
                self.assertEqual(data["needs_review"], [anchor])
                self.assertFalse(data["creator_approved"])
                with self.assertRaisesRegex(ValueError, "确认"):
                    delivery.export(self.folder, child)
                pair, = review.diff(self.folder, parent, child)["comparisons"]
                self.assertEqual(pair["segment"], removed)
                self.assertEqual(pair["new"]["context_frames"], [boundary, 12-boundary])
                self.assertEqual(pair["new"]["changed_local_s"], [boundary / 30]*2)
                p.check(Path(pair["new"]["movie"]), self.spec["canvas"], 12, False)
                self.assertTrue(self.confirm(child, anchor)["creator_approved"])
                self.assertTrue(delivery.export(self.folder, child)["approved"])

    def refuse(self, reason):
        p.save(self.base / "result.json", self.result)
        self.confirm(self.version)
        with self.assertRaisesRegex(ValueError, reason):
            delivery.export(self.folder, self.version, with_stems=True)
        self.assertFalse((self.folder / "exports").exists())

    def test_swapped_stems_with_rewritten_export_manifest(self):
        voice = self.tracks / "voice.wav"
        original = self.tracks / "original.wav"
        a, b = voice.read_bytes(), original.read_bytes()
        self.assertNotEqual(a, b)
        voice.write_bytes(b)
        original.write_bytes(a)
        for path in (voice, original):
            self.stems["sha"][path.name] = p.digest(path)
        self.refuse("分轨.*(摘要|不一致)")

    def test_altered_original_pcm_even_when_both_file_hashes_are_rewritten(self):
        track = self.tracks / "original.wav"
        changed = bytearray(track.read_bytes())
        changed[-10] ^= 1
        track.write_bytes(changed)
        path = self.tracks / "audio.json"
        report = p.read(path)
        self.stems["sha"][track.name] = p.digest(track)
        report["tracks"]["original"]["sha256"] = p.digest(track)
        p.save(path, report)
        self.stems["sha"][path.name] = p.digest(path)
        self.refuse("original.wav.*锁原声")

    def test_dropped_lock_is_not_a_vacuous_success(self):
        path = self.tracks / "audio.json"
        report = p.read(path)
        report["locked"] = []
        p.save(path, report)
        self.stems["sha"][path.name] = p.digest(path)
        self.refuse("锁原声")

    def test_different_mix_with_valid_cache_and_movie(self):
        other = deepcopy(self.spec)
        other["segments"][1]["sound"] = [dict(track="voice", src="s", start=.2, gain_db=-7)]
        take = render(self.folder, other)
        report = p.read(take / "result.json")
        self.assertNotEqual(report["audio_cache"], self.result["audio_cache"])
        # The wrong take, stems and packet cache all agree; the approved plan does not.
        for k in ("stems", "audio_cache", "sha256"):
            self.result[k] = report[k]
        shutil.copyfile(take / "movie.mp4", self.base / "movie.mp4")
        self.refuse("混音.*计划")

    def test_partial_master_and_legacy_encoder_provenance(self):
        spec = deepcopy(self.spec)
        for seg in spec["segments"]:
            del seg["sound"]
        spec["audio"] = dict(src="s", start=.1)
        path = render(self.folder, spec, only="c")
        result = p.read(path / "result.json")
        self.assertEqual(result["global_offset"], 12)
        self.assertTrue(result["master_encoder"])
        run = subprocess.check_output
        def upgraded(args, *a, **kw):
            if args == ["ffmpeg", "-version"]:
                return b"ffmpeg version synthetic-upgrade"
            return run(args, *a, **kw)
        with patch.object(subprocess, "check_output", upgraded):
            self.assertTrue(delivery.verify(self.folder, path.name)["sound"])
        del result["master_encoder"]
        p.save(path / "result.json", result)
        self.assertTrue(delivery.verify(self.folder, path.name)["sound"])
        before = p.digest(path / "result.json")
        with patch.object(subprocess, "check_output", upgraded), self.assertRaisesRegex(ValueError, "旧版本"):
            delivery.verify(self.folder, path.name)
        self.assertEqual(before, p.digest(path / "result.json"))

    def test_different_master_with_valid_cache_and_movie(self):
        spec = deepcopy(self.spec)
        for seg in spec["segments"]:
            del seg["sound"]
        spec["audio"] = dict(src="s", start=0)
        left = render(self.folder, spec)
        spec["audio"]["start"] = .2
        right = render(self.folder, spec)
        self.assertTrue(delivery.verify(self.folder, left.name)["sound"])
        result, other = [p.read(path / "result.json") for path in (left, right)]
        self.assertNotEqual(result["audio_cache"], other["audio_cache"])
        for k in ("audio_cache", "sha256"):
            result[k] = other[k]
        p.save(left / "result.json", result)
        shutil.copyfile(right / "movie.mp4", left / "movie.mp4")
        self.confirm(left.name)
        with self.assertRaisesRegex(ValueError, "整轨"):
            delivery.export(self.folder, left.name)
        self.assertFalse((self.folder / "exports").exists())


if __name__ == "__main__":
    unittest.main()
