"""A06 on a disposable five-shot introduction. Generated pictures and sound only."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
import wave

import delivery
import pipeline as p
import receipt
from revision import revise


FPS = 30
PCM_BYTES_PER_FRAME = 48000 // FPS * 8  # stereo, signed 32 bit


def draft(folder):
    return {name: (folder / name).read_bytes() for name in ("project.json", "sources.lock.json")}


def snapshot(base):
    return {file.name: p.digest(file) for file in base.iterdir() if file.is_file()}


def video_keys(folder, result):
    return [(seg["source"], p.digest(folder / "cache" / (seg["source"] + ".mp4")))
            for seg in result["segments"]]


def mix_data(folder, result):
    base = folder / "cache" / result["stems"]["folder"]
    with wave.open(str(base / "mix.wav"), "rb") as f:
        if f.getparams()[:4] != (2, 4, 48000, result["frames"] * 1600):
            raise AssertionError("wrong PCM duration or format")
        pcm = f.readframes(f.getnframes())
    return pcm, p.read(base / "audio.json")["locked"]


def render(folder):
    before = set((folder / "versions").glob("*/result.json"))
    with patch.object(p, "event"), redirect_stdout(StringIO()):
        p.render(folder, p.read(folder / "project.json"))
    result, = set((folder / "versions").glob("*/result.json")) - before
    return result.parent, p.read(result)


class RevisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.seed = cls.root / "seed"
        cls.seed.mkdir()
        source = cls.seed / "synthetic.mp4"
        # The changing tone lets a sample-level comparison detect an incorrect source offset.
        sp.run(p.motion.FF + ["-f", "lavfi", "-i", "testsrc2=size=192x108:rate=30:duration=2",
                              "-f", "lavfi", "-i", "aevalsrc=0.1*sin(2*PI*(330*t+88*t*t)):s=48000:d=2",
                              "-c:v", "libx264", "-bf", "0", "-pix_fmt", "yuv420p",
                              "-c:a", "aac", "-ac", "2", str(source)], check=True, timeout=20)
        cls.audio = sp.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source),
                                     "-vn", "-ar", "48000", "-ac", "2", "-f", "s32le", "pipe:1"])
        project = dict(schema=1, title="合成介绍", type="intro", canvas=[1920, 1080, FPS],
                       assets={"take": dict(path=source.name, confirmed=True, role="source")},
                       accent="#9ee6ab", segments=[], audio=None)
        # Shot 04 may be extended into an unused 12-frame gap before the protected final shot.
        for sid, frame in zip(("01", "02", "03", "04", "05"), (0, 9, 18, 27, 48)):
            start = frame / FPS
            media = dict(kind="media", src="take", start=start, fit="contain", at=[0, 9])
            seg = dict(id=sid, label="演示" + sid, frames=9, protect=sid == "05",
                       layers=[media], clean_layers=[deepcopy(media)],
                       sound=[dict(track="original", src="take", start=start, at=[0, 9], locked=sid != "04")],
                       captions=[dict(text="字幕" + sid, at=[3, 6])],
                       markers=[dict(label="锚点" + sid, layer=0, source_s=(frame + 3)/FPS)])
            if sid in ("01", "04"):
                seg["layers"].append(dict(kind="reveal", name="title" + sid, text="演示" + sid,
                                          box=[180, 180, 800, 140], at=[0, 9], size=80, rise=3))
            project["segments"].append(seg)
        p.save(cls.seed / "project.json", project)
        p.bind(cls.seed, project)
        base, _ = render(cls.seed)
        cls.version = base.name

    def setUp(self):
        self.folder = self.root / "projects" / uuid4().hex
        shutil.copytree(self.seed, self.folder)
        self.base = self.folder / "versions" / self.version
        temp = patch.object(receipt, "ROOT", self.root)
        temp.start()
        self.addCleanup(temp.stop)

    def assert_cache_change(self, before, after, indices):
        self.assertEqual([i for i in range(5) if before[i] != after[i]], indices)
        for i, (key, sha) in enumerate(before):
            self.assertEqual(sha, p.digest(self.folder / "cache" / (key + ".mp4")))
            if i in indices:
                self.assertNotEqual(sha, after[i][1])

    def test_retitle_move_extend_revert_with_timeline_audio_and_cache(self):
        initial = p.read(self.base / "result.json")
        first_bytes = snapshot(self.base)
        initial_keys = video_keys(self.folder, initial)
        initial_pcm, initial_locks = mix_data(self.folder, initial)
        unit = PCM_BYTES_PER_FRAME
        self.assertTrue(initial_pcm == self.audio[:36*unit] + self.audio[48*unit:57*unit])
        self.assertEqual(len(initial_locks), 4)
        self.assertTrue(all(lock["exact"] for lock in initial_locks))

        old = draft(self.folder)
        edit = revise(self.folder, self.version, ["title01=先看效果"])
        self.assertEqual(draft(Path(edit["backup"])), old)
        first, first_result = render(self.folder)
        self.assertEqual(first_result["parent"], self.version)
        first_keys = video_keys(self.folder, first_result)
        self.assert_cache_change(initial_keys, first_keys, [0])
        self.assertEqual([s["reused"] for s in first_result["segments"]], [False, True, True, True, True])
        self.assertTrue(first_result["audio_reused"])
        self.assertEqual(first_result["stems"], initial["stems"])

        revise(self.folder, first.name, [], moves=["title04=-60,35"])
        moved, moved_result = render(self.folder)
        self.assertEqual(moved_result["parent"], first.name)
        moved_bytes = snapshot(moved)
        moved_keys = video_keys(self.folder, moved_result)
        self.assert_cache_change(first_keys, moved_keys, [3])
        self.assertEqual([s["reused"] for s in moved_result["segments"]], [True, True, True, False, True])
        self.assertEqual(moved_result["stems"], initial["stems"])
        self.assertTrue(moved_result["audio_reused"])
        before = p.read(moved / "timeline.json")
        self.assertEqual(before["sections"][0]["labels"][0]["text"], "先看效果")
        self.assertEqual(before["sections"][3]["labels"][0]["box"], [120, 215, 800, 140])
        old_plan = p.read(moved / "project.json")
        prior = draft(self.folder)
        preview = revise(self.folder, moved.name, [], deltas=["04=+12"], inspect=True)
        self.assertFalse(preview["applied"])
        self.assertEqual(prior, draft(self.folder))
        self.assertEqual(preview["audio"], "recompose")
        self.assertEqual([r["shifted"] for r in preview["timeline"]], [0, 0, 0, 0, 12])
        self.assertEqual([r["cached"] for r in preview["timeline"]], [True, True, True, False, True])

        longer = revise(self.folder, moved.name, [], deltas=["04=+12"])
        self.assertEqual(longer["delta_frames"], 12)
        expanded, new_result = render(self.folder)
        self.assertEqual(new_result["parent"], moved.name)
        self.assertEqual(new_result["frames"], 57)
        self.assertFalse(new_result["audio_reused"])
        self.assertNotEqual(new_result["audio_cache"], initial["audio_cache"])
        self.assertEqual([s["reused"] for s in new_result["segments"]], [True, True, True, False, True])
        self.assert_cache_change(moved_keys, video_keys(self.folder, new_result), [3])
        after = p.read(expanded / "timeline.json")
        self.assertEqual(after["sections"][3]["frames"], 21)
        self.assertEqual(after["sections"][3]["labels"][0]["at"], [0, 21])
        self.assertEqual(after["sections"][4]["offset"] - before["sections"][4]["offset"], 12)
        self.assertEqual([m["global_frame"] for m in before["markers"]], [3, 12, 21, 30, 39])
        self.assertEqual([m["global_frame"] for m in after["markers"]], [3, 12, 21, 30, 51])
        for version, sec in ((moved, "1.3"), (expanded, "1.7")):
            pos = receipt.describe(self.folder, version.name, sec)["position"]
            self.assertEqual((pos["segment"], pos["segment_frame"]), ("05", 3))
            self.assertAlmostEqual(pos["sources"][0]["source_s"], 1.7)
        self.assertEqual(receipt.describe(self.folder, expanded.name, "1.3")["position"]["segment"], "04")
        prior_srt = (moved / "captions.srt").read_text("utf-8-sig")
        srt = (expanded / "captions.srt").read_text("utf-8-sig")
        self.assertIn("00:00:01,300 --> 00:00:01,400\n字幕05", prior_srt)
        self.assertEqual(srt, prior_srt.replace("01,300 --> 00:00:01,400", "01,700 --> 00:00:01,800"))

        pcm, locked = mix_data(self.folder, new_result)
        self.assertTrue(pcm == self.audio[:57*unit])
        self.assertEqual([x["mix_pcm_sha256"] for x in locked], [x["mix_pcm_sha256"] for x in initial_locks])
        self.assertEqual(locked[-1]["begin"] - initial_locks[-1]["begin"], 12 * 1600)
        self.assertTrue(pcm[48*unit:] == initial_pcm[36*unit:])
        self.assertEqual(delivery.verify(self.folder, expanded.name)["technical"], "pass")

        # Restore 04 after the move, not the old baseline or the newest candidate.
        revise(self.folder, moved.name, [])
        restored_plan = p.read(self.folder / "project.json")
        self.assertEqual(restored_plan, {**old_plan, "parent": moved.name})
        restored, restored_result = render(self.folder)
        self.assertTrue(all(s["reused"] for s in restored_result["segments"]))
        self.assertTrue(restored_result["audio_reused"])
        self.assertEqual(video_keys(self.folder, restored_result), moved_keys)
        self.assertEqual(restored_result["stems"], moved_result["stems"])
        for name in ("movie.mp4", "sources.lock.json", "captions.srt", "timeline.json"):
            self.assertEqual(p.digest(moved / name), p.digest(restored / name))
        self.assertEqual(snapshot(moved), moved_bytes)
        self.assertEqual(snapshot(self.base), first_bytes)
        self.assertEqual(delivery.verify(self.folder, restored.name)["technical"], "pass")

    def test_invalid_requests_do_not_write_working_files_or_history(self):
        original = draft(self.folder)
        for args in (dict(deltas=["04=-9"]), dict(deltas=["04=-3"]), dict(deltas=["04=+80"]),
                     dict(deltas=["05=+1"]), dict(deltas=["04=+12", "04=+2"]),
                     dict(moves=["title04=-999,0"]), dict(moves=["title04=3.5,0"]),
                     dict(edits=["missing=标题"]), dict(edits=["title01= ", "title01=另一个"])):
            with self.subTest(**args), self.assertRaises(ValueError):
                revise(self.folder, self.version, **{"edits": [], **args})
            self.assertEqual(draft(self.folder), original)
            self.assertFalse((self.folder / "history").exists())
        (self.base / "project.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "快照"):
            revise(self.folder, self.version, [])
        self.assertEqual(draft(self.folder), original)

    def test_second_replace_failure_rolls_back_exact_bytes(self):
        # Preserve noncanonical bytes so that reparsing the draft is not enough.
        (self.folder / "project.json").write_bytes(b'\xef\xbb\xbf{"pending": true}\r\n')
        original = draft(self.folder)
        real = os.replace
        def busy(source, target):
            if target == self.folder / "sources.lock.json":
                raise OSError("test lock busy")
            return real(source, target)
        with patch.object(os, "replace", busy), self.assertRaisesRegex(OSError, "test lock busy"):
            revise(self.folder, self.version, ["title01=修改标题"])
        self.assertEqual(draft(self.folder), original)
        self.assertFalse(list(self.folder.glob("*.draft")))
        backup, = (self.folder / "history").iterdir()
        self.assertEqual(draft(backup), original)


if __name__ == "__main__":
    unittest.main()
