"""Full-band checks on transient synthetic PCM/AAC fixtures only."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np

import bedcheck as bc


class BedTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        t=self.t=np.arange(6*bc.RATE)/bc.RATE
        # Formant-like foreground with variable pitch and changing level. It stays
        # present during music omissions. These are deterministic tones, not speech.
        phase=2*np.pi*np.cumsum(187+26*np.sin(2*np.pi*1.1*t))/bc.RATE
        self.foreground=(.32*np.sin(phase)+.13*np.sin(phase*2))*(.75+.21*np.cos(2*np.pi*2.2*t))
        self.background=.020*np.sin(2*np.pi*732*t)+.014*np.sin(2*np.pi*1240*t)
        self.middle=(t>=2)&(t<4)

    def pcm(self,name,x):
        path=self.root/(name+".wav")
        if x.ndim==1:
            x=np.column_stack([x,x])
        self.assertLess(np.abs(x).max(),1)
        with wave.open(str(path),"wb") as f:
            f.setparams((2,2,bc.RATE,len(x),"NONE","not compressed"))
            f.writeframes(np.rint(x*32767).astype("<i2").tobytes())
        return path

    def compare(self,x,y):
        result=bc.compare_bed(self.pcm("a",x),self.pcm("b",y))
        raw=json.dumps(result,allow_nan=False,ensure_ascii=False)
        self.assertNotIn(self.root.name,raw)
        self.assertEqual(result["rate"],48000)
        return result

    def middle_flag(self,info,kind):
        self.assertTrue(info["risks"],info)
        row=next((r for r in info["risks"] if r["kind"]==kind),None)
        self.assertIsNotNone(row,info["risks"])
        a,b=row["program"]
        self.assertLess(abs(a-2),.31)
        self.assertLess(abs(b-4),.31)
        return row

    def test_sustained_background_drops_under_unchanged_foreground(self):
        x=self.foreground+self.background
        y=self.foreground+self.background*(~self.middle)
        self.assertGreater(np.corrcoef(x,y)[0,1],.995)
        info=self.compare(x,y)
        row=self.middle_flag(info,"mid_band_loss")
        self.assertLess(abs(row["reference_mix_dbfs"]-row["output_mix_dbfs"]),.3)
        self.assertGreater(row["output_mix_dbfs"],-25)
        self.assertLess(row["band_delta_db"],-18)

    def test_equal_level_frequency_switch(self):
        x=self.foreground+self.background
        new=.020*np.sin(2*np.pi*968*self.t)+.014*np.sin(2*np.pi*1650*self.t)
        y=self.foreground+np.where(self.middle,new,self.background)
        self.middle_flag(self.compare(x,y),"spectral_change")

    def test_side_only_loss(self):
        def stereo(side):
            return np.column_stack([self.foreground+side,self.foreground-side])
        info=self.compare(stereo(self.background),stereo(self.background*(~self.middle)))
        row=self.middle_flag(info,"side_loss")
        self.assertEqual(row["channel"],"side")
        self.assertLess(row["side_delta_db"],-20)

    def test_treble_above_narrow_waveform_band(self):
        high=.020*np.sin(2*np.pi*14600*self.t)
        info=self.compare(self.foreground+high,self.foreground+high*(~self.middle))
        row=self.middle_flag(info,"mid_band_loss")
        self.assertGreater(row["band_hz"][0],12000)

    def test_natural_silence_and_synchronized_short_effect(self):
        x=self.foreground+self.background
        x[self.middle]=0
        x[(self.t>=2.02)&(self.t<2.045)]=.23
        self.assertEqual(self.compare(x,x.copy())["risks"],[])
        self.assertEqual(self.compare(x,np.where(self.middle,0,x))["risks"],[])
        quiet=np.zeros_like(x)
        info=self.compare(quiet,quiet)
        self.assertEqual(info["risks"],[])
        self.assertIsNone(info["median_mix_delta_db"])

    def test_uniform_level_change_and_minor_delay_not_a_drop(self):
        x=self.foreground+self.background
        x[(self.t>=1.7)&(self.t<2.5)]=0
        for gain in (-1.,-2.):
            y=x*10**(gain/20)
            info=self.compare(x,y)
            self.assertEqual(info["risks"],[])
            self.assertAlmostEqual(info["comparison_gain_db"],gain,places=2)
        shift=round(.032*bc.RATE)
        delayed=np.r_[np.zeros(shift),x[:-shift]]
        self.assertEqual(self.compare(x,delayed)["risks"],[])

    def test_mute_vs_missing_track(self):
        x=self.foreground+self.background
        self.middle_flag(self.compare(x,x*(~self.middle)),"output_silence")
        silent_video=self.root/"silent.mp4"
        subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-f","lavfi","-i",
                        "color=size=64x36:rate=12:duration=6","-an","-c:v","libx264",
                        str(silent_video)],check=True)
        info=bc.compare_bed(self.pcm("a",x),silent_video)
        self.assertFalse(info["output"]["sound"])
        self.assertEqual(info["risks"][0]["kind"],"missing_output_audio")
        self.assertEqual(bc.compare_bed(silent_video,silent_video)["risks"],[])

    def test_encoded_video_with_aac(self):
        def video(name,signal):
            path=self.root/(name+".mp4")
            subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-f","lavfi","-i",
                            "color=size=96x54:rate=24:duration=6","-i",str(self.pcm(name,signal)),
                            "-c:v","libx264","-c:a","aac","-b:a","192k",str(path)],check=True)
            return path
        x=video("a",self.foreground+self.background)
        y=video("b",self.foreground+self.background*(~self.middle))
        info=bc.compare_bed(x,y)
        self.middle_flag(info,"mid_band_loss")
        self.assertEqual(bc.compare_bed(x,x)["risks"],[])


if __name__=="__main__":
    unittest.main()
