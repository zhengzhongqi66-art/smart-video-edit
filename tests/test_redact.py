"""Differential synthetic privacy checks. No user recordings or OCR."""
import copy
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

import redact as r


class RedactionTest(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).resolve().parents[1] / ".local"
        local.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=local)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(schema="allowlist/v1", source=dict(width=180, height=80, fps=10, frames=8, sha256="0"*64),
                         deny=[[64, 0, 52, 80]], scenes=[
            dict(step="01", title="开始", note="示意", at=[0, 2], mask="遮挡", tiles=[]),
            dict(step="02", title="局部", note="示意", at=[2, 5], tiles=[
                dict(src=[1, 1, 61, 77], dst=[910, 190, 380, 540]),
                dict(src=[120, 2, 56, 50], dst=[1350, 270, 390, 420])]),
            dict(step="03", title="结尾", note="示意", at=[5, 7], mask="遮挡", tiles=[
                dict(src=[120, 2, 56, 50], dst=[1120, 756, 130, 120])]),
            dict(step="04", title="结束", note="示意", at=[7, 8], mask="遮挡", tiles=[])])

    def synth(self, name, private, visible=80):
        movie = self.root / (name + ".mp4")
        captions = self.root / "example.srt"
        captions.write_text("1\n00:00:00,100 --> 00:00:00,700\nremoved content\n", encoding="utf8")
        frames = []
        for n in range(8):
            im = np.full((80, 180, 3), private, np.uint8)
            if 2 <= n < 5:
                im[1:78, 1:62] = [visible + n, 23, 115]
            if 2 <= n < 7:
                im[2:52, 120:176] = [7, 55 + n, 200]
            frames.append(cv2.cvtColor(im, cv2.COLOR_RGB2YUV_I420).tobytes())
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "rawvideo", "-s", "180x80",
               "-r", "10", "-pix_fmt", "yuv420p", "-i", "pipe:0", "-f", "lavfi", "-i",
               "sine=frequency=550:d=0.8", "-i", str(captions), "-map", "0:v", "-map", "1:a",
               "-map", "2:s", "-c:v", "libx264", "-qp", "0", "-c:a", "aac", "-c:s", "mov_text",
               "-metadata", "title=removed title", str(movie)]
        sp.run(cmd, input=b"".join(frames), check=True)
        return movie

    def run_sample(self, name, color, visible=80):
        source = self.synth(name, color, visible)
        config = copy.deepcopy(self.plan)
        config["source"]["sha256"] = r.digest(source)
        target = self.root / (name + "-safe.mp4")
        report = self.root / (name + ".json")
        result = r.render(source, config, target, report)
        self.assertEqual(result["verified_frames"], 8)
        self.assertEqual(result["fully_hidden_frames"], 3)
        self.assertEqual(result["tracks"], ["h264"])
        self.assertEqual(result["output_sha256"], r.digest(target))
        self.assertNotIn(b"removed title", target.read_bytes())
        self.assertNotIn(b"removed content", target.read_bytes())
        with self.assertRaisesRegex(ValueError, "不覆盖"):
            r.render(source, config, target, report)
        return result

    def test_changing_only_hidden_content_does_not_change_any_output_pixel(self):
        first = self.run_sample("a", 4)
        second = self.run_sample("b", 240)
        self.assertNotEqual(first["source_sha256"], second["source_sha256"])
        self.assertEqual(first["frames_sha256"], second["frames_sha256"])
        third = self.run_sample("c", 4, 200)
        self.assertNotEqual(first["frames_sha256"], third["frames_sha256"])

    def test_out_of_bounds_gap_overlap_and_deny(self):
        for mutate in (lambda s: s[1].update(at=[3, 5]), lambda s: s[1].update(at=[1, 5]),
                       lambda s: s[1]["tiles"][0].update(src=[4, 2, 100, 75]),
                       lambda s: s[1]["tiles"][0].update(src=[-1, 0, 20, 20]),
                       lambda s: s[1]["tiles"][0].update(src=[2, 2, 4, 4]),
                       lambda s: s[1]["tiles"][0].update(dst=[5, 10, 1950, 20]),
                       lambda s: s[2]["tiles"][0].update(dst=[950, 510, 210, 120])):
            plan = copy.deepcopy(self.plan)
            mutate(plan["scenes"])
            with self.assertRaises(ValueError):
                r.compile_plan(plan)
        self.assertEqual(r.guarded([1, 1, 61, 77]), [4, 4, 56, 72])

    def test_wrong_media_or_clock_fails_closed(self):
        source = self.synth("wrong", 45)
        out = self.root / "never.mp4"
        report = self.root / "never.json"
        with self.assertRaisesRegex(ValueError, "白名单"):
            r.render(source, self.plan, out, report)
        self.plan["source"].update(sha256=r.digest(source), fps=25)
        with self.assertRaisesRegex(ValueError, "帧率"):
            r.render(source, self.plan, out, report)
        self.assertFalse(out.exists())
        self.assertFalse(report.exists())


if __name__ == "__main__":
    unittest.main()
