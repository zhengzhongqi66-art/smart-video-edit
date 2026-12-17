"""Exercise planning, protected overlays, precise time windows and clean delivery."""
from copy import deepcopy
import unittest
from types import SimpleNamespace

from PIL import Image,ImageChops
import motion
import pipeline
from tests import test_batch
from components import layer_policy as rules


def make(overlay,keep=(),avoid=()):
    args=SimpleNamespace(type="intro",overlay=list(overlay),keep=list(keep),avoid_box=list(avoid))
    brief=dict(canvas=[1920,1080,30],shots=[
        dict(id="demo",range=[4,7],protect=True),dict(id="work",range=[0,3],protect=True)])
    rules.prepare(brief,rules.request(args))
    project=dict(canvas=brief["canvas"],segments=[
        dict(id=s["id"],frames=90,protect=True,layers=[dict(kind="media",src="a",start=4,fit="contain")],
             sound=[dict(src="a",start=4,locked=True)],markers=[dict(layer=0,source_s=4.3,label="操作")],
             avoid=s.get("avoid",[])) for s in brief["shots"]])
    rules.install(project,{s["id"]:s for s in brief["shots"]})
    return project["segments"]


class Scope(unittest.TestCase):
    def test_fail_closed(self):
        for value in ("bad:orbit","demo:guess","demo:focus:1:4","demo:focus:2:1",
                      "demo:focus:0:2:1820,23,101,110","demo:focus:0:2:0,0,11,11",
                      "demo:focus:0.003:2","demo:label","demo:focus:0:1:full:abc"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                make([value])
        with self.assertRaisesRegex(ValueError,"同时要求"):make(["demo:focus"],keep=["demo"])
        with self.assertRaisesRegex(ValueError,"避让区冲突"):
            make(["demo:focus:0:1:20,20,300,200"],avoid=["demo:0,0,125,126"])
        with self.assertRaises(ValueError):make(["demo:orbit"],avoid=["work:0,0,125,126"])

    def test_only_named_layers_and_original_base(self):
        s,w=make(["demo:focus:0.5:2.5:80,40,280,140","demo:label:1:2:80,220,450,120:关键步骤"],["work"])
        self.assertEqual(w["layers"],w["clean_layers"])
        self.assertEqual(s["layers"][1]["at"],[15,75])
        self.assertEqual(s["clean_layers"],s["layers"][:1])
        self.assertEqual(s["sound"],[dict(src="a",start=4,locked=True)])
        def validate(seg):
            pipeline.validate(seg,[1920,1080,30],dict(a=dict(duration=9,dims=[1920,1080])))
        validate(s)
        self.assertEqual(s["markers"][0]["frame"],9)
        for change in ("layer","base","no_policy","timing","avoid"):
            bad=deepcopy(s)
            if change=="layer":bad["layers"].append(dict(kind="sweep"))
            if change=="base":bad["layers"][0]["start"]=3
            if change=="no_policy":bad.pop("layer_policy")
            if change=="timing":bad["layers"][1]["at"]=[14,74]
            if change=="avoid":bad["avoid"]=[dict(box=[100,100,220,100])]
            with self.subTest(change=change),self.assertRaises(ValueError):validate(bad)

    def test_effects_stay_in_box(self):
        for mode in rules.KINDS:
            if mode in rules.LIGHTS and "lightfield" not in motion.KINDS:continue
            seg,_=make(["demo:"+mode+":0:2:70,50,320,160"+(":标题" if mode=="label" else "")])
            base=Image.new("RGB",(500,300),"#192635")
            im=base.copy()
            motion.paint(im,seg["layers"][1],28,60,"#ffa32b",None)
            box=ImageChops.difference(base,im).getbbox()
            self.assertIsNotNone(box,mode)
            x,y,u,v=box
            self.assertTrue(70<=x<u<=390 and 50<=y<v<=210,mode)


class PolicyCLI(test_batch.LocalBatch):
    def test_scoped_preview_reuse_and_clean_receipt(self):
        src=self.jobs/"图鉴"
        import subprocess
        self.pictures(src/"素材",["effect","work"])
        self.movie(src/"素材"/"demo.mp4")
        (src/"音频").mkdir()
        subprocess.run(["ffmpeg","-v","error","-n","-f","lavfi","-i","sine=frequency=410:duration=15",
                        str(src/"音频"/"完整混音.wav")],check=True)
        plan=("skill","plan",src,"--type","intro","--staging","adaptive","--approved-audio")
        plain=self.cmd(*plan)["jobs"][0]
        opts=("--keep","effect","--overlay","demo:focus:0.5:2.5:150,200,340,180",
              "--avoid-box","demo:0,0,100,160")
        result=self.cmd(*plan,*opts)
        job=result["jobs"][0]
        self.assertNotEqual(plain["project"],job["project"])
        self.assertEqual(plain["shot_map"],job["shot_map"])
        self.assertEqual(job["sections"][0]["layer_policy"]["mode"],"keep")
        self.assertNotIn("layer_policy",job["sections"][2])
        self.assertFalse((self.app/"projects").exists())
        args=("skill","resume",result["ticket"],"--preview","--approved-sources","--only","demo")
        first=self.cmd(*args)["jobs"][0]
        self.assertEqual(first["technical"],"pass")
        self.assertEqual(set(first["layer_policies"]),{"demo"})
        for sec,count in [("0.4",0),("0.5",1),("2.5",0)]:
            rec=self.cmd("skill","locate",job["project"],first["version"],"--at",sec)
            self.assertEqual(len(rec["active_overlays"]),count)
        cached=self.cmd(*args)["jobs"][0]
        self.assertEqual(cached["status"],"reused")
        self.assertEqual(cached["sections"][0]["layer_policy"],first["layer_policies"]["demo"])
        clean=self.cmd(*args,"--clean")["jobs"][0]
        self.assertEqual(clean["layer_policies"]["demo"]["effects"],[])
        self.assertEqual(first["frames"],clean["frames"])
        self.assertNotEqual(first["sha256"],clean["sha256"])
        root=self.app/"projects"/job["project"]/"versions"
        a,b=[pipeline.read(root/r["version"]/"result.json") for r in (first,clean)]
        self.assertTrue(a["audio_cache"])
        self.assertEqual(a["audio_cache"],b["audio_cache"])
