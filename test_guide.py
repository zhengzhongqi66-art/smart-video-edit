"""Action-guide contracts. All files and video signals live in a disposable project root."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import explainer as ex
from guide import compile_walkthrough
import motion
import pipeline as p


def action(kind, prompt):
    return dict(kind=kind, action="选择主题", detail="保留一段说明", hint="查看当前步骤",
                context="演示区", prompt=prompt, seconds=3)


class WalkthroughTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        root = patch.object(ex, "ROOT", self.home)
        root.start()
        self.addCleanup(root.stop)
        self.brief = dict(format="walkthrough", approved=True, title="制作主题卡", goal="设置主题与名称",
                          outcome="setup", steps=[action("chat", "帮我选一个主题"),
                          action("file", "主题示例.zip"), action("code", "••••••")])

    def video(self, sound=False):
        path = self.home / ("sound.mp4" if sound else "recording.mp4")
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
               "testsrc2=size=320x180:rate=30:duration=4"]
        if sound:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=400:duration=4", "-c:a", "aac"]
        sp.run([*cmd, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=20)
        # Fixture only: the source is a generated test pattern, never a screen recording.
        report = dict(schema="allowlist/v1", output_sha256=p.digest(path), canvas=[320, 180, 30],
                      verified_frames=120, tracks=["h264"], audio=False, subtitles=False, chapters=False)
        p.save(self.home / "check.json", report)
        screen = dict(path=path.name, confirmed=True, redacted=True, report="check.json",
                      crop=[8, 16, 288, 75], start=.5)
        self.brief["steps"][-1] = dict(kind="proof", action="核对结果", detail="检查演示图案",
                                     context="示例片段", hint="确认画面变化", screen=screen, seconds=3)
        self.brief["outcome"] = "result"
        return screen, report

    def make(self, name):
        direct = compile_walkthrough(self.brief, self.home)
        receipt = ex.create(name, self.brief, self.home)
        path = Path(receipt["project"])
        self.assertEqual(path.parent, self.home / "projects" / name)
        project = p.read(path)
        self.assertEqual(project, direct)
        rows, audio, assets, frames = p.plan(path.parent, project)
        self.assertIsNone(audio)
        self.assertEqual(frames, 270)
        self.assertEqual(receipt["frames"], frames)
        self.assertEqual([r["offset"] for r in rows], [0, 90, 180])
        self.assertEqual(project["canvas"], [1920, 1080, 30])
        self.assertEqual(project["type"], "tutorial")
        return project, receipt, rows, assets

    def compose(self, project, row, assets):
        samples = {}
        count = 0
        for i, im in enumerate(motion.compose(project["canvas"], row["seg"], assets, project["accent"])):
            count += 1
            self.assertEqual(im.size, (1920, 1080))
            if i in (0, 40, 89):
                samples[i] = im
        self.assertEqual(count, 90)
        return samples

    def test_graphics_setup_has_progress_not_result_evidence(self):
        project, receipt, rows, assets = self.make("graphics")
        self.assertFalse(assets)
        self.assertEqual(project["outcome"], "setup")
        self.assertTrue(any("不证明" in s for s in project["review_needed"]))
        self.assertEqual([s["source"] for s in receipt["steps"]], ["graphics"] * 3)
        for index, (row, skin) in enumerate(zip(rows, ("chat", "file", "code")), 1):
            layers = row["seg"]["layers"]
            panels = [layer for layer in layers if layer["kind"] == "panel"]
            self.assertEqual([layer["skin"] for layer in panels], ["track", skin, "rail"])
            self.assertEqual((panels[0]["index"], panels[0]["steps"]), (index, 3))
            self.assertFalse(any("src" in layer for layer in layers))
            self.assertTrue(any("示意" in layer.get("text", "") for layer in layers))
            frames = self.compose(project, row, assets)
            x, y, width, h = panels[0]["box"]
            initial = np.asarray(frames[0])[y:y+h, x:x+width]
            final = np.asarray(frames[89])[y:y+h, x:x+width]
            self.assertGreater(np.count_nonzero(final != initial), 100)
        self.brief["outcome"] = "result"
        with self.assertRaisesRegex(ValueError, "结果实录"):
            compile_walkthrough(self.brief, self.home)

    def test_video_result_composes_cropped_evidence_and_reopens(self):
        screen, _ = self.video()
        project, receipt, rows, assets = self.make("example")
        self.assertEqual(project["outcome"], "result")
        self.assertFalse(any("不证明实际结果" in s for s in project["review_needed"]))
        last = rows[-1]["seg"]
        picture, = [layer for layer in last["layers"] if layer["kind"] == "media"]
        self.assertEqual(picture["crop"], screen["crop"])
        self.assertEqual(picture["start"], .5)
        self.assertEqual(last["clean_layers"], [picture])
        self.assertTrue(any("已脱敏" in layer.get("text", "") for layer in last["layers"]))
        frames = self.compose(project, rows[-1], assets)
        x, y, w, h = picture["box"]
        early, late = [np.asarray(frames[i])[y:y+h, x:x+w] for i in (40, 89)]
        self.assertGreater(np.count_nonzero(early != late), 1000)
        self.assertEqual([s["source"] for s in receipt["steps"]], ["graphics", "graphics", "media"])
        # Proof at an earlier step does not convert a setup ending into a result.
        self.brief["steps"].reverse()
        with self.assertRaisesRegex(ValueError, "结果实录"):
            compile_walkthrough(self.brief, self.home)
        self.brief["outcome"] = "setup"
        self.assertEqual(compile_walkthrough(self.brief, self.home)["outcome"], "setup")

    def test_structure_and_reading_time(self):
        for update in (dict(approved=False), dict(outcome="auto"), dict(extra=True),
                       dict(steps=self.brief["steps"][:2]), dict(steps=self.brief["steps"] * 4)):
            with self.subTest(keys=list(update)), self.assertRaises(ValueError):
                compile_walkthrough({**self.brief, **update}, self.home)
        for update in (dict(seconds=2.99), dict(seconds=25.01), dict(seconds=True), dict(seconds=float("nan")),
                       dict(kind="unknown"), dict(kind="proof"), dict(screen={}), dict(prompt=""),
                       dict(action="错" * 13), dict(hint="注\n释"), dict(command="unsupported")):
            b = deepcopy(self.brief)
            b["steps"][0].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                compile_walkthrough(b, self.home)
        del self.brief["steps"][0]["detail"]
        path = self.home / "incomplete.json"
        p.save(path, self.brief)
        reply = StringIO()
        with redirect_stdout(reply):
            self.assertEqual(ex.cli(["bad", "--brief", str(path)]), 2)
        self.assertIn("error", json.loads(reply.getvalue()))
        self.assertFalse((self.home / "projects").exists())

    def test_wrong_report_hash_clock_or_dimensions(self):
        _, report = self.video()
        for change in (dict(schema="other"), dict(output_sha256="0"*64), dict(verified_frames=119),
                       dict(canvas=[180, 320, 30]), dict(canvas=[320, 180, 24], verified_frames=96)):
            p.save(self.home / "check.json", {**report, **change})
            with self.subTest(change=change), self.assertRaises(ValueError):
                ex.create("invalid", self.brief, self.home)
            self.assertFalse((self.home / "projects" / "invalid").exists())

    def test_missing_approval_audio_and_crop_overflow(self):
        self.video(sound=True)
        with self.assertRaises(ValueError):
            compile_walkthrough(self.brief, self.home)
        self.video()
        for update in (dict(confirmed=False), dict(redacted=False), dict(start=1.01),
                       dict(crop=[1, 2, 3]), dict(crop=[False, 1, 40, 75]), dict(crop=[270, 10, 70, 60])):
            b = deepcopy(self.brief)
            b["steps"][-1]["screen"].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                ex.create("bad", b, self.home)
            self.assertFalse((self.home / "projects" / "bad").exists())

    def test_panel_invalid_skin_and_progress_step(self):
        frame = Image.new("RGB", (420, 260))
        panel = dict(kind="panel", box=[10, 26, 390, 24])
        with self.assertRaisesRegex(ValueError, "版式"):
            motion.paint(frame, dict(panel, skin="invalid"), 0, 12, "#00ff00", None)
        track = dict(panel, skin="track", steps=3, index=2)
        motion.paint(frame, track, 0, 12, "#00ff00", None)
        start = [frame.getpixel((x, 38)) for x in (60, 210, 350)]
        self.assertEqual(start[0], (0, 255, 0))
        self.assertEqual(start[1], start[2])
        self.assertNotEqual(start[0], start[1])
        motion.paint(frame, track, 11, 12, "#00ff00", None)
        self.assertEqual(frame.getpixel((210, 38)), start[0])
        self.assertEqual(frame.getpixel((350, 38)), start[2])


if __name__ == "__main__":
    unittest.main()
