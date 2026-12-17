"""A03/A04: decoded signal tests, NOT a claim about human judgement or spoken semantics.

The fixture is generated locally. The voice lane contains distinguishable synthetic
chirps instead of recorded voices. Source frame codes and cue codes are different
pixel bands; neither expected location comes from the compiled plan or subtitles.
"""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import numpy as np

import pipeline as p
from storyboard import compile_story


FPS, RATE = 25, 48000
STEP = RATE // FPS
SOURCE_FRAMES = 168
# Freeze the hand-labelled source intervals and expected program frames BEFORE compiling.
# Each group contains three protected intervals, a wait, and a result after the wait.
WINDOWS = (
    ("product", 0, 8), ("work", 8, 16), ("reading", 16, 26), ("wait", 26, 34),
    ("product", 42, 50), ("work", 50, 58), ("reading", 58, 68), ("wait", 68, 76),
    ("product", 84, 92), ("work", 92, 100), ("reading", 100, 110), ("wait", 110, 118),
    ("product", 126, 134), ("work", 134, 142), ("reading", 142, 152), ("wait", 152, 160),
)
# label, source frame, expected decoded program frame. Visual: exact, voice: ±2 ms.
EVENTS = (
    ("金额占位", 2, 2), ("作品来源占位", 10, 10),
    ("点击1", 23, 23), ("结果1", 36, 28), ("点击2", 65, 57), ("结果2", 78, 62),
    ("点击3", 107, 91), ("结果3", 120, 96), ("点击4", 149, 125), ("结果4", 162, 130),
)
VOICE_DELAY, TOLERANCE = 137, 96  # samples relative to the marker, tolerance in samples
EXPECTED_VIDEO = [i for i in range(SOURCE_FRAMES)
                  if not any(kind == "wait" and a <= i < b for kind, a, b in WINDOWS)]


def _pictures(folder):
    # First band identifies every source frame. Second band only flashes on the event frame.
    image = np.full((SOURCE_FRAMES, 180, 320), 26, np.uint8)
    codes = {f: i for i, (_, f, _) in enumerate(EVENTS, 1)}
    for frame in range(SOURCE_FRAMES):
        for y, code in ((24, frame+1), (105, codes.get(frame, 0))):
            for bit in range(8):
                x = 16+36*bit
                image[frame, y:y+42, x:x+28] = 235 if (code >> bit) & 1 else 26
    subprocess.run(p.motion.FF + ["-f", "rawvideo", "-pixel_format", "gray",
        "-video_size", "320x180", "-framerate", str(FPS), "-i", "pipe:0", "-an",
        "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(folder/"take.mp4")],
        input=image.tobytes(), check=True)


def _voice(folder):
    t = np.arange(STEP*2, dtype=np.float64) / RATE
    signals = []
    for i in range(len(EVENTS)):
        phase = 2*np.pi*((440+i*330)*t + 1200*t*t)
        signals.append(np.rint(15000*np.hanning(len(t))*np.sin(phase)).astype("<i2"))
    with wave.open(str(folder/"voice.wav"), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(np.concatenate(signals).tobytes())
    return signals


def _time(frame):
    ms = frame*1000//FPS
    return f"00:00:{ms//1000:02d},{ms%1000:03d}"


def _board(folder):
    shot = dict(id="demo", src="take", evidence="user", reason="合成标定，仅技术回归",
                range=[0, SOURCE_FRAMES/FPS], srt="captions.srt", captions=True,
                markers=[], sound=[], pauses=[])
    for kind, a, b in WINDOWS:
        shot["pauses"].append(dict(kind=kind, range=[a/FPS, b/FPS], confirmed=True))
    srt = []
    for i, (label, frame, _) in enumerate(EVENTS):
        start = frame*STEP + VOICE_DELAY
        shot["markers"].append(dict(label=label, source_s=frame/FPS,
                                    window=[(frame-1)/FPS, (frame+2)/FPS]))
        shot["sound"].append(dict(track="voice", src="voice", start=2*i/FPS,
                                  sample_at=[start, start+2*STEP]))
        srt.append(f"{i+1}\n{_time(frame)} --> {_time(frame+2)}\n信号{i+1}\n")
    (folder/"captions.srt").write_text("\n".join(srt), encoding="utf-8-sig")
    return dict(mode="cut", title="技术回归", type="tutorial", canvas=[1920, 1080, FPS],
                assets={"voice": dict(path="voice.wav", role="source", confirmed=True),
                        "take": dict(path="take.mp4", role="source", confirmed=True)}, body=[shot])


def _decode(movie):
    cmd = p.motion.FF + ["-xerror", "-protocol_whitelist", "file,pipe", "-i", str(movie)]
    raw = subprocess.check_output(cmd + ["-map", "0:v:0", "-vf", "scale=320:180:flags=area",
                            "-fps_mode", "passthrough", "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    decoded = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 180, 320)
    def read_band(y):
        bits = [decoded[:,y:y+20,22+36*i:38+36*i].mean(axis=(1,2)) > 128 for i in range(8)]
        return sum(b.astype(int)*(1 << i) for i,b in enumerate(bits))
    pcm = subprocess.check_output(cmd + ["-map", "0:a:0", "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"])
    return read_band(35)-1, read_band(116), np.frombuffer(pcm, dtype="<f4")


def _locate(pcm, code):
    # Global search, not a query in the expected window. A wrong pulse order must fail.
    x = code.astype(np.float32)
    n = 1 << (len(pcm)+len(x)-2).bit_length()
    corr = np.fft.irfft(np.fft.rfft(pcm, n)*np.fft.rfft(x[::-1], n), n)
    index = int(np.argmax(corr[len(x)-1:len(pcm)]))
    y = pcm[index:index+len(x)]
    return index, float(y @ x / (np.linalg.norm(y)*np.linalg.norm(x)))


class RhythmSignalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        _pictures(folder)
        codes = _voice(folder)
        cls.assembly = compile_story(_board(folder), base=folder)
        project = cls.assembly["project"]
        p.save(folder/"project.json", project)
        p.bind(folder, project)
        # Use the real renderer/mixer, suppressing only meter side effects outside this fixture.
        with patch.object(p, "event"), redirect_stdout(io.StringIO()):
            p.render(folder, project)
        cls.version = next((folder/"versions").iterdir())
        cls.video, cls.events, pcm = _decode(cls.version/"movie.mp4")
        cls.voice = [_locate(pcm, code) for code in codes]

    def test_a03_all_frame_codes_and_sixteen_intervals(self):
        self.assertEqual(self.video.tolist(), EXPECTED_VIDEO)
        self.assertEqual(len(self.assembly["skipped"]), 4)
        for kind, a, b in WINDOWS:
            with self.subTest(kind=kind, source_frame=a):
                surviving = self.video[(self.video >= a) & (self.video < b)]
                self.assertEqual(surviving.tolist(), [] if kind == "wait" else list(range(a,b)))

    def test_a04_ten_independent_picture_and_voice_anchors(self):
        for i, (label, _, expected) in enumerate(EVENTS):
            with self.subTest(label=label):
                flashes = np.flatnonzero(self.events == i+1).tolist()
                self.assertEqual(flashes, [expected])
                sample, score = self.voice[i]
                self.assertGreater(score, .95)
                self.assertLessEqual(abs(sample - expected*STEP - VOICE_DELAY), TOLERANCE)

    def test_sidecar_follows_signals_without_replacing_them(self):
        srt = (self.version/"captions.srt").read_text("utf-8-sig")
        exported = [row for row in srt.splitlines() if "-->" in row]
        self.assertEqual(exported, [f"{_time(t)} --> {_time(t+2)}" for _, _, t in EVENTS])
        result = p.read(self.version/"result.json")
        self.assertFalse(result["human_confirmation"])
        self.assertEqual([s["codec_name"] for s in result["streams"]], ["h264","aac"])


if __name__ == "__main__":
    unittest.main()
