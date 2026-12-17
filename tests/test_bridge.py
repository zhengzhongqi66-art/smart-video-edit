"""Run: python -B -m unittest tests.test_bridge -v (from M0)."""
import hashlib
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from components import bridge as b


class BridgeTests(unittest.TestCase):
    def test_edit_anchors(self):
        for start, frame in [(10, 372), (9.6, 360)]:
            clips = [(10, 15, start, 1)]
            t = b.map_to_program(clips, 12.4)
            self.assertEqual(round(t * 30), frame)
            self.assertEqual(b.map_to_source(clips, t), 12.4)
        self.assertIsNone(b.map_to_program([(10, 12, 0, 1), (13, 15, 2, 1)], 12.4))

    def test_time_boundaries(self):
        clips = [(2, 4, 0, 2), (7, 11, 1, 0.5)]
        self.assertEqual(b.map_to_source(clips, 1), 7)
        self.assertEqual(b.map_to_source(clips, 0.25), 2.5)
        self.assertEqual(b.map_to_program(clips, 8), 3)
        self.assertIsNone(b.map_to_program(clips, 4))
        self.assertIsNone(b.map_to_source(clips, 9))
        self.assertIsNone(b.map_to_source([(0, 0.2, 0.1, 1)], 0.3))
        self.assertIsNone(b.map_to_source([], 0))

    def test_easing(self):
        with patch.object(b.subprocess, "run", wraps=subprocess.run) as runner:
            y = b.easing(420)
            self.assertEqual(runner.call_count, 1)
            self.assertTrue(Path(runner.call_args.args[0][1]).is_absolute())
        self.assertEqual((len(y), y[0], y[-1]), (420, 0.0, 1.0))
        self.assertEqual(y, sorted(y))
        self.assertEqual(b.easing(5), [0, 0.103515625, 0.5, 0.896484375, 1])

    def test_motionsmith_curves(self):
        script = (Path(__file__).resolve().parents[1] / "components" / "numeric.cjs").read_text("utf8")
        extract = script.split("L53,56-82,87-90 (unchanged)\n")[1].split("\n\n// Agentcut")[0]
        self.assertEqual(hashlib.sha256(extract.encode()).hexdigest(),
                         "a945cdfda93175086fdeaac3f91a25de6a358cc5f35db284580ea6bed98b607e")
        curves = {name:b.easing(101, name) for name in b.CURVES}
        for values in curves.values():
            self.assertEqual((len(values), values[0], values[-1]), (101, 0, 1))
            self.assertEqual(values, sorted(values))
        self.assertEqual(len(set(curves["ticks"])), 13)
        self.assertAlmostEqual(curves["quick"][25], .7073, places=4)
        self.assertAlmostEqual(curves["settle"][50], .6823, places=4)
        with patch.object(b, "_batch") as call, self.assertRaises(ValueError):
            b.easing(25, "unregistered")
        call.assert_not_called()

    def test_crop_boxes(self):
        keys = [(4, 0, 0, 1920, 1080), (6, 200, 100, 960, 540), (8, 400, 300, 640, 360)]
        with patch.object(b.subprocess, "run", wraps=subprocess.run) as runner:
            got = b.crop_boxes(keys, [3, 5, 6, 7, 10])
            self.assertEqual(runner.call_count, 1)
        self.assertEqual(got, [keys[0][1:], (100, 50, 1440, 810), keys[1][1:],
                               (300, 200, 800, 450), keys[-1][1:]])

    def test_combine(self):
        clips = [(12, 18, 3, 2)]
        ts = [b.map_to_source(clips, f / 25) for f in range(75, 150)]
        boxes = b.crop_boxes([(12, 0, 0, 800, 450), (18, 600, 0, 800, 450)], ts)
        self.assertEqual((len(boxes), boxes[25][0]), (75, 200))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            b.crop_boxes([(0, 0, 0, 2, 1)] * 2, [0])
        with self.assertRaises(ValueError):
            b.map_to_source([(2, 3, 0, 0)], 0)
        with self.assertRaises(ValueError):
            b.easing(1)
        with self.assertRaises(ValueError):
            b.crop_boxes([], [0])
        with self.assertRaises(FileNotFoundError), patch.object(b.shutil, 'which', return_value=None):
            b.easing(2)

    def test_licenses(self):
        for project, blob in {"motionsmith":"735b9731f41d8ab119a0eb97b1045bc2bb9a3981","agentcut":"3b2e98d315e7e9a31c0013eecddf01294e7b9050","cut-as-code":"e48ff7cefa088b0efa4f1dba3ee695fd5f759876"}.items():
            data = (Path(__file__).resolve().parents[1] / "components" / f"MIT-{project}.txt").read_bytes()
            self.assertEqual(hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), blob)
