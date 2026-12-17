"""Scoped skill previews on synthetic sources; never use a creator's local projects."""
from pathlib import Path
import subprocess as sp
import wave

import numpy as np

from pipeline import digest, read
from tests.test_batch import LocalBatch


RATE = 48000


def decoded(movie):
    data = sp.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(movie),
                            "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "pipe:1"])
    return np.frombuffer(data, dtype="<f4")


class ScopeAudio(LocalBatch):
    def test_middle_segment_uses_the_right_master_window_and_separate_version(self):
        source = self.jobs/"intro"
        self.pictures(source/"素材", ["effect", "demo", "work"])
        master = source/"音频"/"完整混音.wav"
        master.parent.mkdir()
        # A 9 s chirp, not a periodic tone: starting at 0 s instead of 3 s is detectable.
        t = np.arange(9 * RATE) / RATE
        samples = (8000 * np.sin(2 * np.pi * (700*t + 150*t*t))).astype("<i2")
        with wave.open(str(master), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            wav.writeframes(samples.tobytes())
        original = digest(master)
        plan = self.cmd("skill", "plan", source, "--type", "intro", "--approved-audio")
        pid = plan["jobs"][0]["project"]
        job = self.app/"projects"/pid
        resume = ("skill", "resume", plan["ticket"], "--project", pid, "--approved-sources", "--preview")
        only = ("--only", "demo")
        partial, = self.cmd(*resume, *only)["jobs"]
        self.assertEqual(partial["status"], "preview", partial)
        self.assertEqual((partial["only"], partial["variant"], partial["sound_mode"]),
                         ("demo", "design", "master"))
        self.assertEqual((partial["global_offset"], partial["frames"]), (90, 90))
        self.assertEqual(partial["redrawn"], ["demo"])
        self.assertEqual(list((job/"versions").glob("*/movie.mp4")), [Path(partial["movie"])])
        clip = decoded(partial["movie"])
        # Exclude AAC boundary padding, but do not align, shift, or normalize away timing errors.
        window = slice(RATE//10, 3*RATE-RATE//10)
        target = samples[3*RATE:6*RATE][window]
        self.assertGreater(np.corrcoef(target, clip[window])[0, 1], .98)
        located = self.cmd("skill", "locate", pid, partial["version"], "--at", "0.2")
        self.assertEqual(located["position"]["segment"], "demo")
        self.assertEqual((located["position"]["frame"], located["position"]["global_frame"]), (6, 96))
        self.assertEqual(located["chapters"][0]["global_s"], 3)
        # Even a simulated approval limited to the excerpt must not authorize full delivery.
        self.cmd("review", "confirm", pid, partial["version"], "--all", "--creator-confirmed",
                 "--evidence", "synthetic")
        refused = self.cmd("delivery", "export", pid, partial["version"], code=2)
        self.assertIn("单段", refused["error"])
        self.assertFalse((job/"exports").exists())

        whole, = self.cmd(*resume)["jobs"]
        self.assertEqual(whole["status"], "preview", whole)
        self.assertIsNone(whole["only"])
        self.assertEqual((whole["global_offset"], whole["frames"]), (0, 270))
        self.assertFalse(whole["human_approved"])
        self.assertNotEqual(whole["version"], partial["version"])
        self.assertEqual(whole["reused"], ["demo"])
        self.assertEqual(whole["redrawn"], ["effect", "work"])
        self.assertGreater(np.corrcoef(target, decoded(whole["movie"])[3*RATE:6*RATE][window])[0, 1], .98)
        before = {f.name: digest(f) for f in (self.app/"usage"/pid).glob("*.json")}
        self.assertEqual(len(before), 2)
        for flags, rendered in ((only, partial), ((), whole)):
            again, = self.cmd(*resume, *flags)["jobs"]
            self.assertEqual(again["status"], "reused", again)
            self.assertFalse(again["rendered_now"])
            self.assertEqual(again["prior"]["version"], rendered["version"])
            self.assertEqual(again["prior"]["sha256"], digest(Path(rendered["movie"])))
        self.assertEqual(before, {f.name: digest(f) for f in (self.app/"usage"/pid).glob("*.json")})
        self.assertEqual(digest(master), original)

    def test_single_tutorial_step_reports_only_the_shown_evidence(self):
        source = self.jobs/"保存设置"
        self.movie(source/"process.mp4", audio=True)
        notes = ["[起点] 已打开测试文件", "[入口] 设置入口", "[操作] 选择主题", "[变化] 页面变色", "[验证] 重开查看"]
        (source/"process.srt").write_text("".join(
            f"{i+1}\n00:00:0{i},000 --> 00:00:0{i},900\n{s}\n\n" for i, s in enumerate(notes)),
            encoding="utf8")
        plan = self.cmd("skill", "plan", source, "--type", "tutorial", "--verified-markers")
        pid = plan["jobs"][0]["project"]
        step = "step03_operate"
        peek, = self.cmd("skill", "resume", plan["ticket"], "--project", pid,
                         "--only", step, "--approved-sources", "--inspect")["jobs"]
        self.assertEqual(peek["status"], "inspected", peek)
        self.assertEqual(peek["workload"]["new_stem_pcm_bytes"], RATE * 2 * 4 * 5)
        self.assertFalse((self.app/"usage").exists())
        part, = self.cmd("skill", "resume", plan["ticket"], "--project", pid,
                         "--only", step, "--approved-sources", "--preview")["jobs"]
        self.assertEqual(part["status"], "preview", part)
        self.assertEqual((part["only"], part["global_offset"], part["frames"]), (step, 50, 25))
        self.assertEqual([s["id"] for s in part["sections"]], [step])
        self.assertEqual(part["evidence_scope"], "segment")
        self.assertEqual([w["segment"] for w in part["evidence_windows"]], [step])
        snapshot = read(Path(part["movie"]).parent/"project.json")
        self.assertEqual(len(snapshot["story_plan"]["windows"]), 5)
        at = self.cmd("skill", "locate", pid, part["version"], "--at", "0.2")
        self.assertEqual(at["evidence_scope"], "segment")
        evidence, = at["evidence_windows"]
        self.assertEqual((evidence["segment"], evidence["role"]), (step, "operate"))
        self.assertEqual((evidence["frames"], evidence["local_frames"]), ([50, 72], [0, 22]))
        self.assertEqual((at["position"]["frame"], at["position"]["global_frame"]), (5, 55))
        self.assertAlmostEqual(at["position"]["sources"][0]["source_s"], 2.2)
        self.assertEqual([chapter["id"] for chapter in at["chapters"]], [step])
        self.assertFalse(at["audio_warnings"])
