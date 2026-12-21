import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from components.sequence_guard import Span, Track, observe, visual_match, choose
from pipeline import save, digest, concat_script
import unified


def shot(name,start=0,stop=24,role="body"):
    return Span(name,start,stop,role,name)


class SequenceGuardTest(unittest.TestCase):
    def test_concat_rounds_cumulative_frame_boundaries(self):
        from decimal import Decimal
        rows = [dict(file=Path("x.mp4"),seg=dict(frames=n)) for n in [22,25,31,28]*70]
        durations = [Decimal(line.split()[1]) for line in concat_script(rows,24).splitlines()
                     if line.startswith("duration ")]
        self.assertEqual(len(durations),len(rows))
        elapsed = frames = 0
        for row,value in zip(rows,durations):
            elapsed += value
            frames += row["seg"]["frames"]
            self.assertEqual(round(elapsed*90000),frames*3750)

    def test_union_does_not_double_count(self):
        a = Track([shot("a"),shot("b",role="end")])
        b = Track([shot("a",0,18),shot("a",6,24)])
        row = a.compare(b)
        self.assertEqual(row["coverage"],.5)
        self.assertAlmostEqual(row["overlap_shorter"],24/36)
        self.assertEqual(a.overlap_shorter(b),b.overlap_shorter(a))
        self.assertEqual(row["longest"],18)
        self.assertEqual(row["by_role"],{"body":1,"end":0})
        self.assertEqual(b.compare(a)["coverage"],1)

    def test_shift_and_recut(self):
        a = Track([shot("a"),shot("b"),shot("c")])
        b = Track([shot("z"),shot("a",0,12),shot("a",12),shot("b"),shot("c")])
        row = a.compare(b)
        self.assertEqual((row["longest"],row["same_position"],row["triples"]),(72,0,1))
        c = Track([shot("c"),shot("b"),shot("a")])
        self.assertEqual(a.compare(c)["pairs"],0)

    def test_global_choice(self):
        x,y,z = [(Track([shot(n)]),) for n in "xyz"]
        options = [[x,y],[x,z]]
        self.assertEqual(choose(options,[x],24),[1,1])
        self.assertNotEqual(choose(options,[],24),[0,0])
        self.assertEqual(choose([[(x[0],x[0]),(x[0],y[0])]],[(x[0],x[0])],24),[1])
        with self.assertRaises(ValueError):
            choose([[]],[],24)
        with self.assertRaises(ValueError):
            shot("a",5,4)

    def test_observation_cache_and_transform(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            file = root/"fixture.avi"
            frames = np.random.default_rng(4).integers(0,256,(5,64,64,3),dtype=np.uint8)
            dst = cv2.VideoWriter(str(file),cv2.VideoWriter_fourcc(*"MJPG"),24,(64,64))
            self.assertTrue(dst.isOpened())
            for frame in [*frames,*frames[::-1,:,::-1,:],*np.zeros_like(frames)]:
                dst.write(np.ascontiguousarray(frame))
            dst.release()
            args = file,[(0,5),(5,10),(10,15)],root/"cache"
            a,b,c = observe(*args)
            result = visual_match(a,b)
            self.assertTrue(result["mirror"] and result["reverse"])
            self.assertIsNone(visual_match(c,c))
            with patch("cv2.VideoCapture",side_effect=AssertionError):
                self.assertEqual(observe(*args),[a,b,c])
            next((root/"cache").glob("*.json")).write_text("broken")
            self.assertEqual(observe(*args),[a,b,c])
            with self.assertRaises(ValueError):
                observe(file,[(20,24)],root/"cache")

    def test_pinned_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            base = root/"versions"/"one"
            base.mkdir(parents=True)
            scene = dict(frames=12,shot_role="product",layers=[dict(kind="media",src="x")])
            part = dict(kind="口播",sha="voice",frames=12,source_start=0,start=0)
            project = dict(segments=[scene],canvas=[1080,1920,24],audio_parts=[part])
            save(base/"project.json",project)
            save(base/"sources.lock.json",dict(x="picture"))
            save(base/"result.json",dict(version="one",frames=12,canvas=project["canvas"],
                sidecars={p.name:digest(p) for p in base.iterdir()}))
            tracks = unified.edit_tracks(root,"one")
            result = unified.compare_versions(tracks,tracks)
            self.assertEqual(result["video"]["by_role"],{"product":1})
            self.assertEqual(result["口播"]["longest_s"],.5)
            save(base/"sources.lock.json",dict(x="other"))
            with self.assertRaises(ValueError):
                unified.edit_tracks(root,"one")
