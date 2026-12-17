"""Small synthetic files only. No creator media, network or model used."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess as sp
import unittest
import wave

import numpy as np
import soundtrack as st


def row(*cues, n=30, offset=0):
    return dict(offset=offset, seg=dict(id="test", frames=n, sound=list(cues)))


def cue(track="original", **args):
    return {"src": "src", "track": track, **args}


class SoundtrackTest(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).resolve().parents[1] / ".local"
        local.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=local)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "out"
        self.out.mkdir()
        self.assets = {}
        t = np.arange(st.RATE * 2)
        self.signal = np.stack(((t % 7000) - 3500, 2500 - t % 5000), axis=1).astype("<i2")
        self.add_audio("src", self.signal)

    def add_audio(self, name, samples, rate=st.RATE):
        path = self.base / (name + ".wav")
        with wave.open(str(path), "wb") as f:
            f.setparams((samples.shape[1], 2, rate, len(samples), "NONE", "not compressed"))
            f.writeframes(samples.astype("<i2").tobytes())
        self.assets[name] = dict(path=path, audio=len(samples) / rate,
                                 sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def read(self, name):
        with wave.open(str(self.out / (name + ".wav")), "rb") as f:
            self.assertEqual(f.getparams()[:3], (2, 4, 48000))
            return np.frombuffer(f.readframes(f.getnframes()), "<i4").reshape(-1, 2)

    def test_plan_relative_private_and_stable(self):
        c = cue(start=0.125, at=[1, 3])
        for fps in (24, 25, 30):
            a = st.prepare([row(c, n=5, offset=234)], self.assets, fps)
            b = st.prepare([row(c, n=5, offset=0)], self.assets, fps)
            self.assertEqual(a, b)
            self.assertNotIn("path", json.dumps(a))
            self.assertEqual(json.loads(json.dumps(a)), a)
            self.assertEqual(a["samples"], 5 * (48000 // fps))
            self.assertEqual(a["clips"][0]["source_sample"], 6000)
            self.assertEqual(a["clips"][0]["begin"], 48000 // fps)

    def test_sample_at_exact_splices_and_local_offsets(self):
        first = cue(sample_at=[173, 587], start=19 / st.RATE, locked=False)
        tail = cue(sample_at=[587, 589], start=95998 / st.RATE)
        part = row(first, tail, n=1, offset=209)
        for fps in (24, 25, 30):
            step = st.RATE // fps
            spec = st.prepare([row(n=2, offset=207), part], self.assets, fps)
            self.assertEqual([(c["begin"], c["end"]) for c in spec["clips"]],
                             [(2 * step + 173, 2 * step + 587), (2 * step + 587, 2 * step + 589)])
            preview = st.prepare([part], self.assets, fps)
            self.assertEqual(preview, st.prepare([row(first, tail, n=1)], self.assets, fps))
            self.assertEqual(preview["clips"][0]["begin"], 173)
            self.assertEqual(st.prepare([row(cue(at=[0, 1]))], self.assets, fps),
                             st.prepare([row(cue(sample_at=[0, step]))], self.assets, fps))
        st.mix(spec, self.assets, self.out)
        expected = np.zeros((3 * step, 2), dtype=np.int32)
        expected[2*step+173:2*step+587] = self.signal[19:433].astype(np.int32) << 16
        expected[2*step+587:2*step+589] = self.signal[-2:].astype(np.int32) << 16
        np.testing.assert_array_equal(self.read("mix"), expected)
        np.testing.assert_array_equal(self.read("original"), expected)

    def test_sample_at_rejects_ambiguous_or_short_intervals(self):
        for invalid in (None, [], [0], [1, 1], [3, 2], [-1, 1], [0, 1601],
                        [False, 1], [0, 1.0], [0, 2, 3], "0,1"):
            with self.subTest(interval=invalid), self.assertRaises(ValueError):
                st.prepare([row(cue(sample_at=invalid), n=1)], self.assets, 30)
        for conflict in (dict(at=[0, 1]), dict(at=None), dict(locked=True)):
            with self.subTest(conflict=conflict), self.assertRaisesRegex(ValueError, "sample_at"):
                st.prepare([row(cue(sample_at=[0, 1], **conflict))], self.assets, 30)
        with self.assertRaisesRegex(ValueError, "长度不足"):
            st.prepare([row(cue(start=95998 / st.RATE, sample_at=[41, 44]))], self.assets, 30)
        with self.assertRaisesRegex(ValueError, "重叠"):
            st.prepare([row(cue(at=[0, 1]), cue(sample_at=[1599, 1601]))], self.assets, 30)
        with self.assertRaisesRegex(ValueError, "叠加"):
            st.prepare([row(cue(at=[1, 2], locked=True), cue("sfx", sample_at=[1599, 1601]))],
                       self.assets, 30)

    def test_lock_exact_after_splice_and_across_buffers(self):
        rows = [row(n=4, offset=20), row(cue(start=0.123, locked=True), n=37, offset=24)]
        spec = st.prepare(rows, self.assets, 25)
        report = st.mix(spec, self.assets, self.out)
        self.assertEqual(set(st.FILES), {p.name for p in self.out.iterdir()})
        self.assertEqual(json.loads((self.out / "audio.json").read_text("utf8")), report)
        self.assertNotIn(str(self.base), str(report))
        self.assertEqual(report["samples"], 41 * 1920)
        self.assertTrue(report["locked"][0]["exact"])
        ref = self.signal[5904:5904 + 37 * 1920].astype(np.int32) << 16
        for track in ("original", "mix"):
            samples = self.read(track)
            self.assertFalse(samples[:4 * 1920].any())
            np.testing.assert_array_equal(samples[4 * 1920:], ref)
        for track in ("music", "voice", "sfx"):
            self.assertFalse(self.read(track).any())

    def test_real_aac_decoded_reference_cut(self):
        path = self.base / "recording.m4a"
        sp.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.base / "src.wav"),
                "-c:a", "aac", "-b:a", "192k", str(path)], check=True)
        full_decode = sp.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                                      "-map", "0:a:0", "-ar", "48000", "-f", "s32le", "pipe:1"])
        raw = np.frombuffer(full_decode, "<i4").reshape(-1, 2)
        self.assets["take"] = dict(path=path, audio=2,
                                    sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        selected = row(cue(src="take", locked=True, start=0.1315), n=13)
        report = st.mix(st.prepare([selected], self.assets, 30), self.assets, self.out)
        ref = raw[6312:6312 + 13 * 1600]
        np.testing.assert_array_equal(self.read("mix"), ref)
        self.assertEqual(hashlib.sha256(ref).hexdigest(), report["locked"][0]["source_pcm_sha256"])

    def test_automatic_balance_all_stems(self):
        self.add_audio("tone", np.full((48000, 1), 2048))
        cues = [cue("music", src="tone"), cue("voice", src="tone", at=[5, 14]),
                cue("original", src="tone", at=[10, 16]), cue("sfx", src="tone", at=[22, 25], gain_db=-6)]
        result = st.mix(st.prepare([row(*cues)], self.assets, 30), self.assets, self.out)
        voice, original, music, sfx = [self.read(k).astype(np.int64) for k in st.TRACKS]
        full = 2048 << 16
        self.assertTrue(np.all(music[0] == full))
        self.assertTrue(np.all(music[6 * 1600] == round(full * 10 ** (-12 / 20))))
        self.assertTrue(np.all(voice[6 * 1600] == full))
        self.assertFalse(voice[10 * 1600:].any())
        self.assertFalse(music[10 * 1600:16 * 1600].any())
        self.assertTrue(np.all(original[10 * 1600:16 * 1600] == full))
        self.assertTrue(np.all(sfx[22 * 1600:25 * 1600] == round(full * 10 ** (-6 / 20))))
        self.assertTrue(np.all(music[-1] == full))
        np.testing.assert_array_equal(self.read("mix"), voice + original + music + sfx)
        self.assertEqual(result["ducked_samples"], 5 * 1600)
        self.assertEqual(result["muted_samples"], {"voice": 4 * 1600, "music": 6 * 1600})

    def test_preflight_rejects_bad_times_conflicts_and_unsafe_tracks(self):
        bad = [row(), row(cue("other")), row(cue(at=[2, 31])), row(cue(at=[False, 10])),
               row(cue(locked=1)), row(cue(start=float("nan"))), row(cue(start=1.002)),
               row(cue(src="unknown")), row(cue(src="https://example.invalid/music.wav")),
               row(cue(locked=True, gain_db=-1)), row(cue("music", locked=True)),
               row(cue(locked=True, speed=2)), row(cue("voice"), cue("voice")),
               row(cue(locked=True, at=[3, 10]), cue("sfx", at=[9, 19])),
               row(cue("music", at=[0, 8]), cue(locked=True, at=[7, 12]))]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(ValueError):
                st.prepare([item], self.assets, 30)
        st.prepare([row(cue(locked=True, at=[1, 7]), cue("music", at=[7, 15]))], self.assets, 30)
        linked = row(cue(locked=True))
        linked["seg"]["layers"] = [dict(kind="media", src="src", speed=1.5)]
        with self.assertRaisesRegex(ValueError, "连续原速"):
            st.prepare([linked], self.assets, 30)

    def test_authorization_and_missing_stream(self):
        for change in (dict(confirmed=False), dict(role="reference"), dict(audio=None), dict(sha256=None)):
            assets = {"src": {**self.assets["src"], **change}}
            with self.assertRaises(ValueError):
                st.prepare([row(cue())], assets, 25)
        spec = st.prepare([row(cue())], self.assets, 30)
        (self.base / "src.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "内容已变化"):
            st.mix(spec, self.assets, self.out)
        self.assertFalse(any(self.out.iterdir()))

    def test_mismatched_real_duration_does_not_pad(self):
        self.assets["src"]["audio"] = 5
        spec = st.prepare([row(cue(start=1.9))], self.assets, 30)
        with self.assertRaisesRegex(ValueError, "实际解码不足"):
            st.mix(spec, self.assets, self.out)
        self.assertFalse((self.out / "audio.json").exists())

    def test_clipping_is_an_error_not_normalization(self):
        self.add_audio("hot", np.full((48000, 2), 26000))
        spec = st.prepare([row(cue("voice", src="hot"), cue("sfx", src="hot"))], self.assets, 30)
        with self.assertRaisesRegex(ValueError, "削波"):
            st.mix(spec, self.assets, self.out)
        self.assertFalse((self.out / "audio.json").exists())

    def test_resample_silence_and_no_overwrite(self):
        self.add_audio("quiet", np.zeros((44100, 1)), rate=44100)
        spec = st.prepare([row(cue(src="quiet", locked=True), n=24)], self.assets, 24)
        report = st.mix(spec, self.assets, self.out)
        self.assertEqual(report["source_rates"], {"quiet": 44100})
        self.assertEqual(self.read("mix").shape, (48000, 2))
        self.assertTrue(any("全静音" in m for m in report["warnings"]))
        with self.assertRaisesRegex(ValueError, "空目录"):
            st.mix(spec, self.assets, self.out)


if __name__ == "__main__":
    unittest.main()
