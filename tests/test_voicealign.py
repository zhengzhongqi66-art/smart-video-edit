"""Synthetic waveform-only tests. Nothing reads reference libraries or edits source media."""
import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from voicealign import RATE, _align, match_sound


class VoiceAlignTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(7)
        self.a = self.noise(4*RATE)
        self.b = self.noise(4*RATE)

    def noise(self, n):
        return self.rng.normal(0, .15, n).astype("f")

    def run_alignment(self, signal, tracks=None, **kwargs):
        tracks = {"a": self.a, "b": self.b} if tracks is None else tracks
        result = _align(signal, tracks, len(signal)/RATE, **kwargs)
        json.dumps(result, allow_nan=False)
        intervals = sorted([s["program"] for s in result["spans"]] + result["gaps"])
        cursor = 0
        for a, b in intervals:
            self.assertEqual(a, cursor)
            self.assertGreater(b, a)
            cursor = b
        self.assertEqual(cursor, len(signal)/RATE)
        for clip in result["spans"]:
            x, y = clip["source"]
            a, b = clip["program"]
            self.assertGreaterEqual(x, 0)
            self.assertLessEqual(y, len(tracks[clip["src"]])/RATE)
            self.assertAlmostEqual(b-a, y-x)
            self.assertTrue(.6 <= clip["confidence"] <= 1)
        return result

    def test_several_off_grid_cuts_track_across_gain_and_order(self):
        ref = np.r_[self.a[135:4731]*.8, self.b[1731:5637]*1.33, self.a[8925:]]
        result = self.run_alignment(ref, {"b": self.b, "a": self.a})
        self.assertEqual(result["gaps"], [])
        self.assertEqual([s["src"] for s in result["spans"]], ["a", "b", "a"])
        for span, sample in zip(result["spans"], [135, 1731, 8925]):
            self.assertAlmostEqual(span["source"][0], sample/RATE, delta=.002)
        self.assertAlmostEqual(result["spans"][1]["program"][0], (4731-135)/RATE, delta=.002)

    def test_independent_jump_inside_one_source(self):
        out = self.run_alignment(np.r_[self.a[300:6100], self.a[7400:9400], self.a[10000:12000]])
        self.assertEqual(len(out["spans"]), 3)
        self.assertAlmostEqual(out["spans"][1]["source"][0], 7400/RATE, delta=.002)
        self.assertAlmostEqual(out["spans"][1]["program"][0], 5800/RATE, delta=.002)

    def test_silent_and_unmatched_gaps_remain_explicit(self):
        for gap in (np.zeros(1042, dtype="f"), self.noise(1867)):
            out = self.run_alignment(np.r_[self.a[:3500], gap, self.b[:4200]])
            self.assertEqual(len(out["gaps"]), 1)
            x, y = out["gaps"][0]
            self.assertAlmostEqual(x, 3500/RATE, delta=.004)
            self.assertAlmostEqual(y, (3500+len(gap))/RATE, delta=.004)
        self.assertGreater(out["gap_stats"][0]["rms"], .10)

    def test_no_match_for_ambiguous_silence_unavailable_or_retimed(self):
        for ref, tracks in ((self.a[:RATE], {"a": self.a, "copy": self.a.copy()}),
                            (self.a[:RATE], {}), (np.zeros(RATE, dtype="f"), None)):
            self.assertEqual(self.run_alignment(ref, tracks)["gaps"], [[0, 1]])
        for speed in (1.04, 1.0005):
            y = np.interp(np.arange(14000)*speed, np.arange(len(self.a)), self.a).astype("f")
            self.assertEqual(self.run_alignment(y)["spans"], [])

    def test_stream_origin_and_duration_trim(self):
        out = self.run_alignment(self.a[:2*RATE], origin=RATE//4)
        self.assertEqual(out["gaps"], [[0., .25]])
        self.assertEqual(out["spans"][0]["source"], [0., 1.75])
        out = self.run_alignment(self.a[:2*RATE], origin=-RATE//4)
        self.assertEqual(out["gaps"], [[1.75, 2.]])
        self.assertEqual(out["spans"][0]["source"], [.25, 2.])

    def test_real_wav_decode_only_named_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def save(name, signal):
                file = root / name
                with wave.open(str(file), "wb") as f:
                    f.setparams((1, 2, RATE, 0, "NONE", ""))
                    f.writeframes((signal*24000).astype("<i2").tobytes())
                return file
            ref = save("ref.wav", self.a[640:8640])
            source = save("take.wav", self.a)
            before = {f.name: f.read_bytes() for f in root.iterdir()}
            out = match_sound(ref, {"take": source}, 2.125)
            self.assertEqual(out["spans"][0]["src"], "take")
            self.assertEqual(out["spans"][0]["source"], [.16, 2.16])
            self.assertEqual(out["gaps"], [[2, 2.125]])
            self.assertEqual(out["gap_stats"][0]["measured_s"], 0)
            self.assertNotIn(str(root), json.dumps(out))
            with self.assertRaisesRegex(ValueError, "参考音轨"):
                match_sound(ref, {"bad": ref}, 2)
            with self.assertRaises(ValueError):
                match_sound(ref, {"bad": "https://example.invalid/track"}, 2)
            self.assertEqual(before, {f.name: f.read_bytes() for f in root.iterdir()})


if __name__ == "__main__":
    unittest.main()
