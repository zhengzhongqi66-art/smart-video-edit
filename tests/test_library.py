"""Exercise the preset library in an isolated catalog, using only synthetic media."""
from contextlib import closing, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import ImageColor

import inventory
import library
import motion
import pipeline
import studio


BUILTINS={"shop":"commerce","fast":"commerce","story":"commerce","show":"intro",
          "tech":"intro","demo":"tutorial","lesson":"tutorial"}


def run_cli(*args):
    buf=StringIO()
    with redirect_stdout(buf):
        library.cli(list(args))
    return json.loads(buf.getvalue())


class Presets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.media=Path(tmp.name).resolve()
        sp.run(["ffmpeg","-nostdin","-v","error","-n","-f","lavfi","-i",
                "testsrc2=size=160x90:rate=25:duration=1","-f","lavfi","-i",
                "sine=frequency=417:sample_rate=48000:duration=1","-c:v","libx264","-bf","0",
                "-c:a","aac",str(cls.media/"signal.mp4")],check=True)
        cls.inventory=inventory.scan(cls.media)

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        (self.home/"library").mkdir()
        for group in library.SETS:
            name=group+".json"
            shutil.copyfile(Path(library.__file__).resolve().parents[1]/"library"/name,self.home/"library"/name)
        self.enterContext(patch.object(library,"ROOT",self.home))
        self.book=library.catalog()

    def brief(self,kind="intro",size=(1920,1080)):
        first=dict(id="start",src="signal.mp4",range=[0,.48],heading="看细节",detail="原始画面")
        locked=dict(id="action",src="signal.mp4",range=[.48,1],protect=True)
        brief=dict(type=kind,title="合成演示",canvas=[*size,25],approved=["signal.mp4"],shots=[first,locked])
        if kind=="commerce":
            brief["product"]=dict(id="synthetic",facts={})
        return brief

    def check_sample(self,project):
        locks=pipeline.bind(self.home,project)
        rows,audio,assets,n=pipeline.plan(self.home,project,snapshot_locks=locks)
        self.assertIsNotNone(audio)
        self.assertEqual(n,25)
        self.assertEqual([(r["offset"],r["seg"]["frames"]) for r in rows],[(0,12),(12,13)])
        seg=rows[0]["seg"]
        style=project["kit"]["style"]
        moves=project["kit"]["motion"]
        self.assertEqual(any(x["kind"]=="ruler" for x in seg["layers"]),moves["ruler"])
        hero=next(x for x in seg["layers"] if x.get("name")=="hero")
        detail=next(x for x in seg["layers"] if x.get("name")=="detail_start")
        self.assertEqual((hero["text"],detail["text"]),("看细节","原始画面"))
        self.assertEqual((hero["color"],detail["color"]),(style["fg"],"accent"))
        for layer,effect in ((hero,"headline"),(detail,"detail")):
            self.assertEqual(layer["kind"],moves[effect])
            self.assertEqual(layer.get("curve"),moves.get("curve"))
            self.assertEqual(layer["weight"],style["weight"])
            a,b=layer.get("at",[0,12])
            self.assertEqual(layer["rise"],min((b-a)//2,round(25*moves["rise_s"])))
        picture=seg["layers"][0]
        self.assertEqual(picture["radius"],style["radius"])
        self.assertEqual(picture["fit"],"contain")
        self.assertEqual(picture.get("enter"),{"side":[48,0],"up":[0,36]}.get(moves["picture"]))
        self.assertEqual(bool(picture.get("fade")),moves["picture"]=="fade")
        # Sample the real composited title, not just the JSON or changing source video.
        def ink(frame,layer,color):
            x,y,w,h=layer["box"]
            pixels=np.asarray(frame)[y:y+h,x:x+w]
            return np.count_nonzero(np.all(pixels==ImageColor.getrgb(color),axis=2))
        with closing(motion.compose(project["canvas"],seg,assets,project["accent"])) as frames:
            for i,frame in enumerate(frames):
                if i==0:
                    self.assertEqual(ink(frame,hero,style["fg"]),0)
                if i==11:
                    self.assertEqual(frame.size,tuple(project["canvas"][:2]))
                    self.assertGreater(ink(frame,hero,style["fg"]),60)
                    self.assertGreater(ink(frame,detail,style["accent"]),60)
        self.assertEqual(i,11)

    def test_measured_animation_curves_change_real_frames_without_moving_the_caption(self):
        from PIL import Image
        def sample(curve, t):
            layer=dict(text="原文", kind="reveal", size=55, box=[20,10,265,80], curve=curve, rise=20)
            image=Image.new("RGB",(320,100))
            motion.paint(image,layer,t,30,"#abcdef",None)
            return image.tobytes()
        self.assertEqual(len({sample(c,5) for c in motion.CURVES}),4)
        self.assertEqual(len({sample(c,20) for c in motion.CURVES}),1)
        token=motion._BASIC.set(True)
        try:
            with patch.object(motion,"ease_table",side_effect=AssertionError("应为线性")):
                self.assertEqual(len({sample(c,5) for c in motion.CURVES}),1)
        finally:
            motion._BASIC.reset(token)

    def test_builtins_both_aspects_and_rendered_titles(self):
        self.assertEqual({k:v["type"] for k,v in self.book["recipes"].items()},BUILTINS)
        for name,kind in BUILTINS.items():
            for size in ((1920,1080),(1080,1920)):
                with self.subTest(recipe=name,size=size):
                    brief=self.brief(kind,size)
                    baseline=studio.pack(self.inventory,self.media,brief)
                    kit=library.choose(kind,name)
                    project=studio.pack(self.inventory,self.media,dict(brief,kit=kit))
                    self.assertEqual(project["kit"],kit)
                    self.assertEqual(project["accent"],kit["style"]["accent"])
                    seg,protected=project["segments"]
                    original,untouched=baseline["segments"]
                    self.assertTrue(protected["protect"])
                    self.assertEqual(protected,untouched)
                    self.assertEqual(seg["clean_layers"],original["clean_layers"])
                    self.assertEqual(seg["sound"],original["sound"])
                    self.assertEqual(seg["bg"],kit["style"]["bg"])
                    self.check_sample(project)

    def test_no_reflow_for_coordinate_sensitive_shots_or_manual_graphics(self):
        kit=library.choose("intro","show")
        overlay=dict(kind="reveal",box=[80,620,300,70],text="手工注释",color="#dcdcdc",weight=650)
        for opt in (dict(panel=[680,75,1190,920]),dict(avoid=[dict(box=[900,500,64,32])]),
                    dict(focus=[.3,.4,.2,.1]),dict(overlays=[overlay]),dict(lock_picture=True)):
            with self.subTest(option=opt):
                brief=self.brief()
                brief["shots"][0].update(opt)
                old=studio.pack(self.inventory,self.media,brief)["segments"][0]["layers"]
                new=studio.pack(self.inventory,self.media,dict(brief,kit=kit))["segments"][0]["layers"]
                self.assertEqual([l["box"] for l in old],[l["box"] for l in new])
                if "overlays" in opt:self.assertEqual(new[-1],overlay)
                if "lock_picture" in opt:self.assertEqual(new[0],old[0])
                if "focus" in opt:self.assertFalse(new[-1]["pulse"])

    def test_locks_and_full_frame_skip_restyling(self):
        for shot in ("locks","full"):
            with self.subTest(mode=shot):
                brief=self.brief()
                if shot=="full":brief["shots"][0]["layout"]="full"
                project=studio.pack(self.inventory,self.media,brief)
                if shot=="locks":project["segments"][0]["locks"]=["layers"]
                baseline=deepcopy(project["segments"])
                library.apply(project,library.choose("intro"),{s["id"]:s for s in brief["shots"]})
                self.assertEqual(project["segments"],baseline)

    def test_private_add_save_list_and_immutable_snapshot(self):
        for group,base,tag in (("styles","ink","custom1"),("motions","lift","custom2")):
            spec=dict(self.book[group][base],label="私有参数")
            file=self.home/(group+".json")
            pipeline.save(file,spec)
            record=run_cli("add",group,tag,"--spec",str(file))
            target=self.home/".local"/"library"/group/(tag+".json")
            self.assertEqual(Path(record["path"]),target)
            self.assertEqual(pipeline.read(target),spec)
            self.assertEqual(record["sha256"],pipeline.key(spec))
            with self.assertRaises(ValueError):
                library.install(group,tag,dict(spec,label="不可覆盖"))
            self.assertEqual(pipeline.read(target),spec)
        pair=run_cli("save","paired","--type","intro","--style","custom1","--motion","custom2","--label","组合")
        listing=run_cli("list")
        self.assertEqual(pair["sha256"],pipeline.key(listing["recipes"]["paired"]))
        self.assertEqual(listing["components"],motion.KINDS)
        kit=library.choose("intro","paired")
        self.assertEqual((kit["style_id"],kit["motion_id"]),("custom1","custom2"))
        project=studio.pack(self.inventory,self.media,dict(self.brief(),kit=kit))
        kit["style"]["weight"]=450
        self.assertNotEqual(project["kit"],kit)
        with self.assertRaises(ValueError):
            studio.pack(self.inventory,self.media,dict(self.brief(),kit=kit))
        with self.assertRaises(ValueError):
            studio.pack(self.inventory,self.media,dict(self.brief(),kit=library.choose("commerce")))

    def test_reject_unsafe_or_unreadable_presets_before_install(self):
        style=self.book["styles"]["paper"]
        moves=self.book["motions"]["lift"]
        cases=[("styles","paper",{}),("styles","../other",{}),("styles","bad",{"script":"not-allowed"}),
               ("styles","bad",{"bg":"#111111","fg":"#444444"}),("styles","bad",{"accent":"#gggggg"}),
               ("styles","bad",{"weight":True}),("styles","bad",{"layout":"arbitrary"}),
               ("motions","bad",{"picture":"unregistered"}),("motions","bad",{"rise_s":float("nan")}),
               ("motions","bad",{"curve":"script"}),("motions","bad",{"rise_s":0}),("motions","bad",{"pulse":1}),
               ("recipes","bad",{"motion":"missing"}),("recipes","bad",{"type":"unknown"})]
        for group,name,changes in cases:
            with self.subTest(group=group,name=name,changes=changes):
                original={"styles":style,"motions":moves,"recipes":self.book["recipes"]["shop"]}[group]
                with self.assertRaises(ValueError):
                    library.install(group,name,dict(original,**changes))
        self.assertEqual(library.catalog(),self.book)
        self.assertFalse((self.home/".local").exists())
        for args in (("commerce","demo"),("intro","unavailable"),("intro","show","missing")):
            with self.assertRaises(ValueError):library.choose(*args)

    def test_revalidate_private_files_on_read(self):
        directory=self.home/".local"/"library"/"styles"
        directory.mkdir(parents=True)
        for name,spec in (("paper",self.book["styles"]["paper"]),("invalid",{"label":"缺字段"}),
                          ("oversized",{"label":"x"*5000})):
            with self.subTest(name=name):
                target=directory/(name+".json")
                pipeline.save(target,spec)
                with self.assertRaises(ValueError):library.catalog()
                target.unlink()


if __name__=="__main__":
    unittest.main()
