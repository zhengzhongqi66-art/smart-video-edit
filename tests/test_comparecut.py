"""Synthetic descriptors and short locally generated signals only."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np
import comparecut as cc
import pipeline


class Metrics(unittest.TestCase):
    def test_weak_window_and_non_integral_segment_grid(self):
        x = np.eye(64,dtype=np.float32)[:56]
        y = x.copy()
        y[7:35]=0.
        result = dict(canvas=[1920,1080,30],segments=[dict(id="one",offset=0,frames=17),
                                                    dict(id="two",offset=17,frames=43)])
        info = cc._video(x,y,28,result)
        self.assertEqual(info["weakest_1s"]["sample_range"],[7,35])
        self.assertEqual(info["weakest_1s"]["mean"],0.)
        self.assertEqual([s["samples"] for s in info["segments"]],[16,40])
        self.assertEqual(info["mean"],.5)
        self.assertEqual(info["below_085"],28)
        self.assertEqual(info["below_085_ratio"],.5)

    def test_diagnostics_never_shift_fixed_score(self):
        x = np.eye(20,dtype=np.float32)
        y = np.roll(x,1,axis=0)[:-2]
        result = dict(canvas=[1920,1080,24],segments=[dict(id="all",offset=0,frames=18)])
        data = cc._video(x,y,24,result,True)
        self.assertEqual(data["unpaired_reference"],2)
        self.assertEqual(data["mean"],0.)
        self.assertIsNone(data["weakest_1s"])
        self.assertEqual(data["diagnostics"]["movie_one_sample_later"]["mean"],1.)

    def test_signed_lag_is_separate(self):
        x = np.random.default_rng(12).normal(0,.3,16000).astype("float32")
        info = cc._audio(x,0,np.roll(x,80),0,len(x))
        self.assertLess(abs(info["pearson_same_time"]),.04)
        self.assertEqual(info["lag_diagnostic"]["movie_delay_ms"],20.)
        aligned = cc._audio(x,0,x[80:],80,len(x))
        self.assertEqual(aligned["pearson_same_time"],1.)
        self.assertEqual(aligned["program_s"],[.02,4.])
        self.assertEqual(aligned["compared_samples"],15920)

    def test_silent_or_unpaired_is_unknown(self):
        x = np.zeros(4000,dtype=np.float32)
        self.assertIsNone(cc._audio(x,0,x,0,len(x))["pearson_same_time"])
        self.assertEqual(cc._audio(x,0,x,4100,len(x))["status"],"no_overlap")
        self.assertIsNone(cc._gaps({"conform":{}},1.)["seconds"])
        with self.assertRaises(ValueError):
            cc._gaps({"conform":{"timing":{"gaps":[[0,.7],[.2,.8]]}}},1.)

    def test_stereo_peak_not_downmixed_or_integer_clamped(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"signal.wav"
            samples = np.tile(np.array([1.25,-1.25],dtype="<f4"),480)
            sp.run(["ffmpeg","-nostdin","-n","-v","error","-f","f32le","-ac","2","-ar","48000",
                    "-i","pipe:0","-c:a","pcm_f32le",str(path)],input=samples.tobytes(),check=True)
            stats = cc._sample_peak(path)
            self.assertFalse(stats["true_peak"])
            self.assertEqual(stats["linear"],1.25)
            self.assertGreater(stats["dbfs"],0.)
            self.assertEqual(stats["above_full_scale_samples"],960)


class CompareFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = root = Path(tmp.name).resolve()
        cls.folder = folder = root/"projects"/"synthetic"
        folder.mkdir(parents=True)
        cls.path = root/"input.mp4"
        sp.run(["ffmpeg","-nostdin","-n","-v","error","-f","lavfi","-i",
                "testsrc2=size=320x180:rate=24:duration=2","-f","lavfi","-i",
                "anoisesrc=color=white:seed=847:sample_rate=48000:amplitude=0.15:duration=2",
                "-c:v","libx264","-bf","0","-c:a","aac",str(cls.path)],check=True)
        # Independent container, same synthetic elementary streams.
        src = folder/"source.mp4"
        sp.run(["ffmpeg","-nostdin","-n","-v","error","-i",str(cls.path),
                "-c","copy","-metadata","title=synthetic",str(src)],check=True)
        project = dict(schema=1,type="tutorial",project_id="synthetic",title="测试",canvas=[1920,1080,24],
                       accent="#c7f0ce",assets={"main":dict(role="source",confirmed=True,path="source.mp4")},
                       conform=dict(reference_sha256=cc.digest(cls.path),timing=dict(gaps=[[.5,.75]])),
                       segments=[dict(id="one",frames=24,layers=[dict(kind="media",src="main")],
                                      sound=[dict(track="original",src="main",at=[0,12]),
                                             dict(track="original",src="main",at=[18,24],start=.75)]),
                                 dict(id="two",frames=24,layers=[dict(kind="media",src="main",start=1)],
                                      sound=[dict(track="original",src="main",start=1)])])
        pipeline.bind(folder,project)
        # Reconstruct a historic, intentionally broken movie. New renders must refuse it.
        with unittest.TestCase().assertRaisesRegex(ValueError,"连续性"):
            pipeline.render(folder,project)
        with patch("soundguard.require",return_value=None),redirect_stdout(StringIO()):
            pipeline.render(folder,project)
        cls.snapshot = next((folder/"versions").iterdir())
        cls.version = cls.snapshot.name
        # The mutable draft must never be used to validate or score a named version.
        pipeline.save(folder/"project.json",dict(conform=dict(reference_sha256="0"*64)))

    def setUp(self):
        p = patch.object(cc,"ROOT",self.root)
        p.start()
        self.addCleanup(p.stop)

    def test_compare_cli_with_real_verify(self):
        with redirect_stdout(StringIO()) as stream:
            code = cc.cli(["synthetic",self.version,str(self.path),"--out","tech.json","--neighbors"])
        self.assertEqual(code,0,stream.getvalue())
        info = json.loads(stream.getvalue())
        self.assertEqual(info,cc.read(self.root/".local"/"comparisons"/"tech.json"))
        self.assertNotIn(str(self.root),stream.getvalue())
        self.assertNotIn(self.root.as_posix(),stream.getvalue())
        self.assertEqual(info["report"],".local/comparisons/tech.json")
        self.assertEqual(info["human_review"],"not_performed")
        self.assertEqual(info["video"]["hz"],24)
        self.assertEqual(info["video"]["samples"],48)
        self.assertEqual(len(info["video"]["segments"]),2)
        self.assertGreater(info["video"]["mean"],.95)
        self.assertEqual(info["audio"]["planned_gaps"]["program_s"],[[.5,.75]])
        self.assertEqual(info["audio"]["planned_gaps"]["seconds"],.25)
        self.assertGreater(info["audio"]["pearson_same_time"],.8)
        self.assertLess(info["audio"]["pearson_same_time"],.99)
        self.assertGreater(info["audio"]["movie_sample_peak"]["linear"],0)
        with self.assertRaises(ValueError):
            cc.compare("synthetic",self.version,self.path,out="tech.json")

    def test_wrong_hash_and_unsafe_output_blocked(self):
        with self.assertRaises(ValueError):
            cc.compare("synthetic",self.version,self.folder/"source.mp4",out="wrong.json")
        self.assertFalse((self.root/".local"/"comparisons"/"wrong.json").exists())
        with self.assertRaises(ValueError):
            cc.compare("synthetic",self.version,self.path,out="../escape.json")

    def test_verify_rejection_blocks_measurement(self):
        with patch.object(cc.delivery,"verify",side_effect=ValueError("unverified")), \
             patch.object(cc.conform,"lum",side_effect=AssertionError("comparison started")):
            with self.assertRaises(ValueError):
                cc.compare("synthetic",self.version,self.path,out="tamper.json")
        self.assertFalse((self.root/".local"/"comparisons"/"tamper.json").exists())


if __name__=="__main__":
    unittest.main()
