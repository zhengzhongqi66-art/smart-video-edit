"""Exercise actual local export on isolated synthetic pictures, captions and locked audio."""
from contextlib import redirect_stdout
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
import soundtrack


class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.seed = cls.root / "fixture"
        cls.seed.mkdir()
        for module in (delivery, review):
            mocked = patch.object(module, "ROOT", cls.root)
            mocked.start()
            cls.addClassCleanup(mocked.stop)
        # 12 frames, 19,200 samples; no downloaded source or real project ID.
        subprocess.run(p.motion.FF + [
            "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=0.4",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "0", "-c:a", "aac",
            "-ac", "2", str(cls.seed / "fixture.mp4")], check=True)
        spec = dict(schema=1, title="临时测试", type="intro", canvas=[1920, 1080, 30],
                    accent="#94d42d", audio=None,
                    assets={"take": dict(role="source", confirmed=True, path="fixture.mp4")},
                    segments=[])
        for i, name in enumerate(("start", "end")):
            spec["segments"].append(dict(id=name, frames=6, label=name, protect=True,
                layers=[dict(kind="media", src="take", start=i/5, fit="contain")],
                sound=[dict(track="original", src="take", start=i/5, locked=True)],
                captions=[dict(text=("合成开场", "合成结尾")[i], at=[0, 5])],
                markers=[dict(label=name, layer=0, source_s=i/5+.1)]))
        p.bind(cls.seed, spec)
        p.save(cls.seed / "project.json", spec)
        with patch.object(p, "event"), redirect_stdout(StringIO()):
            p.render(cls.seed, spec)
            cls.version = next((cls.seed / "versions").iterdir()).name
            p.render(cls.seed, spec, only="end")
            cls.partial = next(f.name for f in (cls.seed / "versions").iterdir() if f.name != cls.version)
            p.render(cls.seed, spec, clean=True)
            cls.clean = next(f.name for f in (cls.seed / "versions").iterdir()
                             if f.name not in (cls.version, cls.partial))

    def setUp(self):
        self.folder = self.root / "projects" / uuid4().hex
        shutil.copytree(self.seed, self.folder)
        self.base = self.folder / "versions" / self.version
        self.result = p.read(self.base / "result.json")
        self.movie = self.base / "movie.mp4"

    def approve_fixture(self, segment=None):
        return review.confirm(self.folder, self.version, creator_confirmed=True,
                              evidence="synthetic-test-only", segment=segment, all_segments=segment is None)

    def test_technical_pass_never_approves(self):
        report = delivery.verify(self.folder, self.version)
        self.assertEqual((report["technical"], report["frames"], report["captions"]), ("pass", 12, 2))
        self.assertTrue(report["sound"])
        self.assertEqual(report["human_review"], "separate")
        with self.assertRaisesRegex(ValueError, "确认"):
            delivery.export(self.folder, self.version)
        with self.assertRaisesRegex(ValueError, "明确确认"):
            review.confirm(self.folder, self.version, all_segments=True)
        self.assertFalse(self.approve_fixture("start")["creator_approved"])
        with self.assertRaisesRegex(ValueError, "确认"):
            delivery.export(self.folder, self.version, True)
        self.assertFalse((self.folder / "exports").exists())

    def test_explicit_mock_approval_export_with_all_tracks(self):
        self.assertTrue(self.approve_fixture()["creator_approved"])
        result = delivery.export(self.folder, self.version, with_stems=True)
        out = Path(result["folder"])
        self.assertTrue(out.is_relative_to(self.folder / "exports"))
        receipt = p.read(out / "delivery.json")
        self.assertTrue(receipt["approved"])
        self.assertFalse(receipt["self_contained"])
        wanted = {"movie.mp4", "result.json", "timeline.json", "project.json",
                  "sources.lock.json", "captions.srt", *("tracks/" + k for k in soundtrack.FILES)}
        self.assertEqual(set(result["files"]), wanted)
        self.assertEqual({f.relative_to(out).as_posix() for f in out.rglob("*") if f.is_file()},
                         wanted | {"delivery.json"})
        hashes = {name: p.digest(out / name) for name in wanted}
        self.assertEqual(hashes, receipt["sha256"])
        for name, sha in self.result["sidecars"].items():
            self.assertEqual(hashes[name], sha)
        for name, sha in self.result["stems"]["sha"].items():
            self.assertEqual(hashes["tracks/" + name], sha)
        self.assertEqual(hashes["movie.mp4"], self.result["sha256"])
        locks = p.read(out / "tracks/audio.json")["locked"]
        self.assertTrue(locks and all(row["exact"] for row in locks))

    def test_partial_preview_not_master(self):
        report = delivery.verify(self.folder, self.partial)
        self.assertEqual((report["frames"], report["captions"]), (6, 1))
        with self.assertRaisesRegex(ValueError, "单段|局部"):
            delivery.export(self.folder, self.partial)

    def test_swapped_audio_even_with_updated_movie_hash(self):
        fake = self.base / "other.mp4"
        subprocess.run(p.motion.FF + [
            "-i", str(self.movie), "-f", "lavfi", "-i", "sine=frequency=995:sample_rate=48000:duration=0.4",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-ac", "2", str(fake)], check=True)
        fake.replace(self.movie)
        p.check(self.movie, self.result["canvas"], 12, True)
        self.assertNotEqual(p.digest(self.movie), self.result["sha256"])
        self.result["sha256"] = p.digest(self.movie)
        p.save(self.base / "result.json", self.result)
        with self.assertRaisesRegex(ValueError, "音频内容|混音不一致"):
            delivery.verify(self.folder, self.version)

    def test_drifted_subtitle_even_with_updated_srt_hash(self):
        path = self.base / "captions.srt"
        before = path.read_text("utf-8-sig")
        after = before.replace("00:00:00,200", "00:00:00,233", 1)
        self.assertNotEqual(before, after)
        path.write_text(after, encoding="utf-8-sig")
        self.result["sidecars"][path.name] = p.digest(path)
        p.save(self.base / "result.json", self.result)
        with self.assertRaisesRegex(ValueError, "字幕漂移"):
            delivery.verify(self.folder, self.version)

    def test_changed_picture_even_with_updated_movie_hash(self):
        fake = self.base / "other.mp4"
        subprocess.run(p.motion.FF + [
            "-i", str(self.movie), "-vf", "hflip", "-c:v", "libx264", "-bf", "0", "-c:a", "copy",
            str(fake)], check=True)
        self.assertEqual(delivery._audio_sha(fake), delivery._audio_sha(self.movie))
        fake.replace(self.movie)
        p.check(self.movie, self.result["canvas"], 12, True)
        self.result["sha256"] = p.digest(self.movie)
        p.save(self.base / "result.json", self.result)
        with self.assertRaisesRegex(ValueError, "画面内容"):
            delivery.verify(self.folder, self.version)

    def test_rewritten_timeline_and_srt_must_match_snapshot(self):
        srt = self.base / "captions.srt"
        timeline = self.base / "timeline.json"
        data = p.read(timeline)
        data["sections"][1]["captions"][0]["at"][0] += 1
        p.save(timeline, data)
        srt.write_text(srt.read_text("utf-8-sig").replace("00:00:00,200", "00:00:00,233"),
                       encoding="utf-8-sig")
        for file in (srt, timeline):
            self.result["sidecars"][file.name] = p.digest(file)
        p.save(self.base / "result.json", self.result)
        with self.assertRaisesRegex(ValueError, "字幕漂移"):
            delivery.verify(self.folder, self.version)

    def test_rehashed_source_id_or_marker_rejected(self):
        path = self.base / "timeline.json"
        original = path.read_bytes()
        for field in ("id", "frame", "global_frame"):
            with self.subTest(field=field):
                path.write_bytes(original)
                data = p.read(path)
                if field == "id":
                    data["sections"][0]["sources"][0]["id"] = "other"
                else:
                    data["sections"][0]["markers"][0][field] += 1
                p.save(path, data)
                self.result["sidecars"][path.name] = p.digest(path)
                p.save(self.base / "result.json", self.result)
                with self.assertRaisesRegex(ValueError, "素材 ID|事件标记"):
                    delivery.verify(self.folder, self.version)

    def test_clean_uses_frozen_snapshot_not_later_draft(self):
        p.save(self.folder / "project.json", {"segments": []})
        p.save(self.folder / "sources.lock.json", {})
        report = delivery.verify(self.folder, self.clean)
        self.assertEqual(report["technical"], "pass")
        self.assertEqual(report["captions"], 2)

    def test_missing_artifacts_block_export_after_approval(self):
        self.approve_fixture()
        cache = self.folder / "cache"
        paths = [self.movie, self.base / "captions.srt", self.base / "timeline.json",
                 self.folder / "fixture.mp4", cache / (self.result["audio_cache"] + ".m4a"),
                 cache / self.result["stems"]["folder"] / "original.wav",
                 cache / (self.result["segments"][0]["source"] + ".mp4")]
        for path in paths:
            with self.subTest(name=path.name):
                held = path.with_suffix(".held")
                path.rename(held)
                try:
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        delivery.export(self.folder, self.version, True)
                finally:
                    held.rename(path)
                self.assertFalse((self.folder / "exports").exists())


if __name__ == "__main__":
    unittest.main()
