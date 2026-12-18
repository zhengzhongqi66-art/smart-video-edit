"""Synthetic local footage only; no models, audio or product projects."""
from pathlib import Path
import subprocess as sp
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import motion
import smoothness as sm


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.black = np.zeros((64,96,3), np.uint8)
        self.white = self.black + 255
        self.assets = {k:dict(path=k,duration=10) for k in ("short","cut","ok")}
        self.seg = dict(id="s",frames=24,layers=[dict(kind="media",src="short")])

    def test_speed_and_fast_action(self):
        for rate in (.43,.849,1.151):
            self.seg["layers"][0]["speed"] = rate
            with self.assertRaisesRegex(ValueError,"超出"):
                sm.guard(self.seg,self.assets,24,True)
        with patch.object(sm,"thumbnails",return_value=[self.black]*24):
            for rate in (.85,.99,1,1.01,1.15):
                self.seg["layers"][0]["speed"] = rate
                self.assertEqual(sm.guard(self.seg,self.assets,24,True)[0]["method"],"sample" if rate == 1 else "mci")
            self.seg["layers"][0].update(speed=.9,action="fast")
            with self.assertRaisesRegex(ValueError,"原速"):
                sm.guard(self.seg,self.assets,24,True)

    def test_flow_speed(self):
        x = np.random.default_rng(6).integers(20,115,self.black.shape,dtype=np.uint8)
        self.assertTrue(sm.inspect_shot(np.roll(x,4*i,axis=1) for i in range(8))["fast"])
        self.assertFalse(sm.inspect_shot(np.roll(x,i,axis=1) for i in range(8))["fast"])

    def test_substitute(self):
        self.seg["takes"] = [dict(src=k,start=0,end=t) for k,t in
                             (("short",.9),("cut",1),("ok",1))]
        def load(name,*args):
            return [self.black]*22 + [self.white if name=="cut" else self.black]
        with patch.object(sm,"thumbnails",side_effect=load):
            self.assertEqual(sm.choose_take(self.seg,self.assets,24)["src"],"ok")
            self.seg["takes"].pop()
            self.assertEqual(sm.choose_take(self.seg,self.assets,24)["speed"],.9)
            self.seg["layers"][0]["action"]="fast"
            with self.assertRaisesRegex(ValueError,"补镜头"):
                sm.choose_take(self.seg,self.assets,24)

    def test_audit(self):
        seq=[self.black]*5+[self.white,self.black,self.black]
        flags=sm.cadence(seq,24,{0},range(8))["events"]
        self.assertEqual({r["kind"] for r in flags},
            {"freeze","flash","repeat","interpolation_spike","internal_cut"})
        self.assertEqual(next(r["frame"] for r in flags if r["kind"]=="flash"),5)
        self.assertFalse(sm.cadence([self.black,self.white],24,{0,1},[])["events"])

    def test_real_cut_and_interpolation(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"bars.mp4"
            sp.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x180:r=24:d=1.75",
                    "-f","lavfi","-i","color=white:s=320x180:r=24:d=1",
                    "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0","-c:v","libx264",str(path)],check=True)
            self.assets["short"].update(path=path,duration=2.75)
            self.seg.update(frames=48)
            with self.assertRaisesRegex(ValueError,"42"):
                sm.guard(self.seg,self.assets,24,True)
            self.seg["layers"][0]["speed"]=.875
            self.assertEqual(sm.guard(self.seg,self.assets,24,True)[0]["method"],"mci")
            def repeats(enabled):
                images=list(motion.frames(path,0,24/.875,48,(320,180),interpolate=enabled))
                self.assertEqual(len(images),48)
                self.assertLess(np.asarray(images[-1]).mean(),200)
                return sum(a.tobytes()==b.tobytes() for a,b in zip(images,images[1:]))
            self.assertGreaterEqual(repeats(False),5)
            self.assertEqual(repeats(True),0)

    def test_retime_real_acceleration_and_high_fps(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"moving.mp4"
            sp.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x180:r=60:d=2",
                    "-c:v","libx264",str(path)],check=True)
            self.assets["short"].update(path=path,duration=2)
            for speed in (.85,1.15):
                self.seg["layers"][0]["speed"]=speed
                info=sm.guard(self.seg,self.assets,24,True)[0]
                self.assertGreater(info["frames"],24)
                self.assertEqual(info["method"],"mci")
                self.assertEqual(len(list(motion.frames(path,0,24/speed,24,(320,180),interpolate=True))),24)

    def test_speed_priority_and_fast_guard(self):
        self.seg["takes"]=[dict(src=k,start=0,end=t) for k,t in (("short",.85),("ok",.97))]
        with patch.object(sm,"thumbnails",return_value=[self.black]*26):
            self.assertEqual(sm.choose_take(self.seg,self.assets,24)["speed"],.97)
            self.seg["takes"].append(dict(src="short",start=0,end=2))
            self.assertEqual(sm.choose_take(self.seg,self.assets,24)["speed"],1)
            self.seg["layers"][0].update(speed=1.1,action="fast")
            with self.assertRaisesRegex(ValueError,"原速"):
                sm.guard(self.seg,self.assets,24,True)
