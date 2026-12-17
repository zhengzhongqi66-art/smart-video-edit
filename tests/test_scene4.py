"""Frame-clock, frozen driver and chart regressions on isolated local inputs."""
from copy import deepcopy
import unittest

import numpy as np
from PIL import Image

from components import charts, drivers
from components.drive_fixture import center
from editclock import locate, project_timeline
import pipeline as p
from tests.test_batch import LocalBatch


class PictureClock(unittest.TestCase):
    def test_sample_repeat_and_seek_by_partial_clock(self):
        layer=dict(kind="media",src="v",start=.5,at=[1,6],time_map=[[0,0],[2,4],[3,4],[4,7]])
        table=drivers.indices(layer,5)
        self.assertEqual(list(drivers.remapped(iter(range(8)),table)),[0,2,4,4,7])
        seg=dict(id="take",frames=6,layers=[layer])
        assets=dict(v=dict(sha256="x",duration=1,dims=[10,10]))
        p.validate(seg,[1920,1080,24],assets)
        timeline,_=project_timeline([dict(seg=seg,offset=48)],[1920,1080,24],assets)
        self.assertFalse(locate(timeline,0)["sources"])
        for i,src in enumerate(table):
            at=locate(timeline,i+1)
            self.assertEqual(at["global_frame"],49+i)
            self.assertAlmostEqual(at["sources"][0]["source_s"],.5+src/24)

    def test_conflicting_clocks_and_overrun(self):
        layer=dict(kind="media",src="v",time_map=[[0,0],[4,4]])
        def check(l=layer,sound=None,**seg):
            p.validate(dict(id="x",layers=[l],frames=5,**seg),[1920,1080,24],
                       dict(v=dict(duration=.5,dims=[10,10],audio=sound)))
        for field in [dict(protect=True),dict(markers=[dict(layer=0)]),dict(layer_policy={}),
                      dict(sound=1),dict(l=dict(layer,speed=1)),dict(l=dict(layer,still=0)),
                      dict(l=dict(layer,time_map=[[0,0],[4,12]]))]:
            with self.assertRaises(ValueError):
                check(**field)
        for keys in [[[0,0],[2,4],[4,2]],[[1,0],[4,4]],[[0,0],[3,3]],[[0,0],[4,1.2]],[[0,0,"hold"],[4,0]]]:
            with self.assertRaises(ValueError):
                drivers.indices(dict(time_map=keys),5)

    def test_audio_silence_antiphase_and_band_changes(self):
        for fps in (24,25,30):
            t=np.arange(48000//fps)/48000
            x=np.concatenate([np.zeros_like(t)]+[.4*np.sin(t*2*np.pi*f) for f in (100,800,5600)])
            features=drivers.sound_features(np.stack([x,-x],axis=1),fps)
            self.assertTrue(all(values[0]==0 for values in features.values()))
            for i,name in enumerate(("bass","mid","air"),1):
                self.assertEqual(features[name].argmax(),i)
            self.assertGreater(features["level"][1],.9)
            self.assertGreater(features["onset"].sum(),0)
            self.assertFalse(any(v.any() for v in drivers.sound_features(x*0,fps).values()))

    def test_tracking_stops_on_occlusion_or_empty_patch(self):
        image=Image.fromarray(np.random.default_rng(42).integers(0,255,(96,96,3),dtype=np.uint8))
        blank=Image.new("RGB",image.size)
        for images in [[blank],[image,blank]]:
            with self.assertRaises(ValueError):
                list(drivers.track(images,[16,16,64,64]))

    def test_chart_reveal_is_not_a_fake_reading(self):
        for style in ("bars","line"):
            layer=dict(style=style,title="读数",unit="秒",note="实测",digits=1,
                       data=charts.dataset([["x",0],["y",24.673]],"fixture"))
            charts.validate(layer)
            self.assertIsNone(charts.state(layer,1,60)["points"][1]["display"])
            self.assertEqual(charts.state(layer,59,60)["points"][1]["display"],"24.7秒")
            image=charts.raster(layer,59,60,360,540,"#dd8833")
            self.assertEqual(image.size,(360,540))
            layer["data"]["rows"][0][1]=42
            with self.assertRaises(ValueError):
                charts.validate(layer)

    def test_invalid_data(self):
        for labels in [[["x",1],["x",2]],[["x",True],["y",1]],[["x",-1],["y",0]],[["x",float("nan")]]]:
            with self.assertRaises(ValueError):
                charts.validate(dict(title="v",unit="s",note="n",data=charts.dataset(labels,"test")))


class DriveSkill(LocalBatch):
    def test_frozen_controls_follow_the_decoded_picture_and_reject_stale_inputs(self):
        r=self.cmd("skill","drive","demo","--project","probe")
        self.assertEqual(len(r["controls"]),8)
        folder=self.app/"projects"/"probe"
        proj=p.read(folder/"project.json")
        seg=proj["segments"][0]
        ctrl=seg["scene"]["controls"]
        times=drivers.indices(seg["layers"][0],144)
        for k,index in enumerate(times):
            target=2*(np.array(center(index))-center(0))
            point=np.array([ctrl[name][k][1] for name in ["dx","dy"]])
            self.assertLess(np.linalg.norm(target-point),4.0)
        self.assertEqual(times[72:85],[84]*13)
        self.assertGreater(np.ptp([v for _,v in ctrl["mid"][72:85]]),.5)
        clean,audio,_,_=p.plan(folder,proj,clean=True)
        self.assertNotIn("scene",clean[0]["seg"])
        self.assertEqual(clean[0]["seg"]["layers"],seg["layers"][:1])
        self.assertIsNotNone(audio)
        for mutate in ("music","picture","control"):
            q=deepcopy(proj)
            scene=q["segments"][0]
            if mutate=="music":q["audio"]["start"]=.001
            if mutate=="picture":scene["layers"][0]["time_map"][1][1]=59
            if mutate=="control":scene["scene"]["controls"]["dx"][1][1]+=1
            with self.assertRaisesRegex(ValueError,"重新提取"):
                p.plan(folder,q)
        self.cmd("skill","drive","demo","--project","probe",code=2)

    def test_real_clip_entry_preserves_original_sound(self):
        source=self.jobs/"tone.mp4"
        self.movie(source,True)
        args=["skill","drive","clip","--project","tone","--frames",12,"--fps",25,"--video",source]
        self.cmd(*args,"--ramp","0:0,11:20",code=2)
        self.cmd(*args,"--music",source,code=2)
        result=self.cmd(*args,"--react")
        self.assertFalse(result["visual_only"])
        folder=self.app/"projects"/"tone"
        spec=p.read(folder/"project.json")
        self.assertEqual(spec["audio"],dict(src="video"))
        self.assertEqual(spec["segments"][0]["scene"]["controls"]["mid"][0][0],0)

    def test_csv_is_snapshotted_not_a_live_dependency(self):
        path=self.jobs/"source.csv"
        path.write_text("label,value\n甲,3\n乙,4\n",encoding="utf-8-sig")
        args=["skill","drive","chart","--project","bars","--title","时间","--csv",path,
              "--unit","秒","--note","模拟样本","--style","line","--portrait"]
        self.cmd(*args)
        folder=self.app/"projects"/"bars"
        spec=p.read(folder/"project.json")
        path.write_text("label,value\n甲,91\n乙,2\n",encoding="utf-8-sig")
        rows,_,_,_=p.plan(folder,spec)
        self.assertEqual(rows[0]["seg"]["layers"][-1]["data"]["rows"][0][1],3)
        self.cmd(*args,code=2)
