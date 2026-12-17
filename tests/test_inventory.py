"""Synthetic source inventory tests; the scanned directory must remain untouched."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import inventory as inv


class InventoryTest(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).resolve().parents[1] / ".local"
        base.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=base)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "新素材"
        self.root.mkdir()

    def make(self, name, *args):
        sp.run(["ffmpeg", "-v", "error", "-nostdin", "-n", *args, str(self.root / name)], check=True)

    def movie(self):
        self.make("take.mp4", "-f", "lavfi", "-i", "color=black:s=120x80:r=25:d=1",
                  "-f", "lavfi", "-i", "color=white:s=120x80:r=25:d=2",
                  "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=48000:duration=3",
                  "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a]volume=enable='between(t,1,2)':volume=0[a]",
                  "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")

    def test_video_rotation_cut_silence_and_read_only(self):
        self.movie()
        self.make("portrait.mov", "-display_rotation:v:0", "90", "-i", str(self.root / "take.mp4"), "-c", "copy")
        (self.root / "copy").mkdir()
        shutil.copyfile(self.root / "take.mp4", self.root / "copy" / "dup.mp4")
        def state():
            return {p: (p.stat().st_mtime_ns, inv._digest(p)) for p in self.root.rglob("*") if p.is_file()}
        before = state()
        result = inv.scan(self.root)
        self.assertEqual(before, state())
        self.assertEqual(result["counts"], {"video": 2})
        self.assertEqual(result["duplicate_files"], 1)
        self.assertFalse(result["measurement"]["automatic_deletions"])
        videos = list(result["assets"].values())
        for item in videos:
            self.assertEqual(item["status"], "sampled", item)
            self.assertTrue(item["usable"])
            self.assertFalse(item["confirmed"])
            self.assertEqual(item["fps"], 25)
            self.assertTrue(item["time_base"])
            self.assertAlmostEqual(item["duration"], 3)
            self.assertAlmostEqual(item["audio"], 3, delta=.05)
            self.assertEqual(item["decode_ranges"], [[0.0, 3.0]])
            self.assertIn(1.0, item["cuts"])
            self.assertTrue(any(b - a >= .75 for a, b in item["still_ranges"]))
            self.assertTrue(any(.9 <= a <= 1.2 and 1.8 <= b <= 2.1 for a, b in item["quiet_ranges"]))
        portrait = next(x for x in videos if x["rotation"])
        self.assertEqual(portrait["dims"], [80, 120])
        self.assertEqual(portrait["coded_dims"], [120, 80])
        self.assertEqual(abs(portrait["rotation"]), 90)
        self.assertNotIn(str(self.root), json.dumps(result, ensure_ascii=False))

    def test_long_sparse_webm_and_audio(self):
        self.make("square.webm", "-f", "lavfi", "-i", "color=red:s=72x72:d=30:r=24",
                  "-an", "-c:v", "libvpx-vp9", "-deadline", "realtime")
        self.make("a.wav", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1")
        self.make("a.mp3", "-i", str(self.root / "a.wav"), "-c:a", "libmp3lame")
        result = inv.scan(self.root)
        records = {a["path"]: a for a in result["assets"].values()}
        self.assertEqual(records["square.webm"]["dims"], [72, 72])
        self.assertEqual(records["square.webm"]["decode_ranges"], [[0., 6.], [12., 18.], [24., 30.]])
        self.assertIsNone(records["square.webm"]["audio"])
        self.assertEqual(records["square.webm"]["cuts"], [])
        self.assertEqual(len(records["square.webm"]["still_ranges"]), 3)
        for path in ("a.wav", "a.mp3"):
            audio = records[path]
            self.assertEqual(audio["kind"], "audio")
            self.assertTrue(audio["usable"], audio)
            self.assertTrue(audio["quiet_ranges"])
            self.assertIsNone(audio["dims"])
            self.assertIsNotNone(audio["time_base"])

    def test_paths_dedup_and_no_script_or_reference_reads(self):
        (self.root / "参考").mkdir()
        (self.root / ".hidden").mkdir()
        (self.root / "待确认").mkdir()
        (self.root / "待确认" / "provisional.png").write_bytes(b"skip me")
        with self.assertRaises(ValueError):
            inv.scan(self.root / "待确认")
        (self.root / "参考" / "clip.mp4").write_bytes(b"skip me")
        (self.root / ".hidden" / "b.mp3").write_bytes(b"skip me")
        (self.root / "readme.md").write_bytes(b"skip me")
        (self.root / "token.wav").write_bytes(b"skip me")
        (self.root / "untrusted.py").write_bytes(b"raise RuntimeError")
        for name in ("a.png", "b.png"):
            Image.new("RGB", (32, 48), "#aabbcc").save(self.root / name)
        with patch.object(inv, "_digest", wraps=inv._digest) as digest:
            before = inv.scan(self.root)
            self.assertEqual({c.args[0].name for c in digest.call_args_list}, {"a.png", "b.png"})
        self.assertEqual(before["counts"], {"image": 1})
        self.assertEqual(before["duplicate_files"], 1)
        sole = next(iter(before["assets"].values()))
        self.assertEqual(sole["id"], "m" + hashlib.sha256((self.root / "a.png").read_bytes()).hexdigest()[:16])
        self.assertEqual(sole["dims"], [32, 48])
        self.assertTrue(sole["usable"])
        (self.root / "a.png").rename(self.root / "renamed.png")
        self.assertEqual(set(before["assets"]), set(inv.scan(self.root)["assets"]))

    def test_srt_is_time_only_bad_media_and_no_remote(self):
        (self.root / "speech.srt").write_text("1\n00:00:00,025 --> 00:00:01,500\nhidden words\n", encoding="utf-16")
        (self.root / "invalid.mp4").write_bytes(b"not media")
        (self.root / "playlist.mkv").write_bytes(b"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nfile:///missing.ts\n")
        result = inv.scan(self.root)
        self.assertNotIn("hidden words", json.dumps(result))
        self.assertTrue(all(not a["usable"] for a in result["assets"].values()))
        statuses = sorted(a["status"] for a in result["assets"].values())
        self.assertEqual(statuses, ["failed", "failed", "timecodes_only"])
        srt = next(a for a in result["assets"].values() if a["kind"] == "srt")
        self.assertEqual(srt["timecodes"], [[.025, 1.5]])
        for root in ("https://example.invalid/path", r"\\server\share", "//server/share", self.root / "../wrong"):
            with self.assertRaises(ValueError):
                inv.scan(root)

    def test_audio_does_not_cancel_opposite_phase_channels(self):
        x = np.tile([20000, -20000], (8000, 1))
        item = {"volume_windows": [], "quiet_ranges": []}
        inv._volume(x, 0, item)
        self.assertFalse(item["quiet_ranges"])

    def test_reparse_rejected(self):
        template = type("Entry", (), {"st_mode": 0, "st_file_attributes": inv.stat.FILE_ATTRIBUTE_REPARSE_POINT})
        self.assertTrue(inv._redirected(template()))
        relink = self.root / "link"
        relink.mkdir()
        (relink / "unused.mp4").write_bytes(b"do not probe")
        with patch.object(inv, "_redirected", side_effect=lambda s: s.st_ino == relink.stat().st_ino):
            with self.assertRaises(ValueError):
                inv.scan(relink)
            self.assertEqual(inv.scan(self.root)["assets"], {})


if __name__ == "__main__":
    unittest.main()
