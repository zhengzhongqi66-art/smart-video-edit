"""Synthetic fields and the actual skill -> version -> receipt path."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import numpy as np
from PIL import Image

import editclock
import library
import pipeline
from tests import test_batch
from components import responsive as r, picture_field, layer_policy


class Layout(unittest.TestCase):
    def setUp(self):
        self.kit = library.choose("intro",staging="responsive")
        self.dark = np.full((1,180,320,3),18,np.uint8)

    def solve(self, pixels, title="漫游星河", detail="ORBIT", role="auto", at=(0,90),
              region=None, avoid=None, canvas=(1920,1080,30), previous=None):
        w,h,_ = canvas
        project = dict(type="intro",canvas=canvas,assets={"a":{"path":Path(__file__).resolve().as_posix()}})
        seg = dict(id="test",frames=90,layers=[dict(kind="media",src="a",fit="contain")],
                   avoid=[dict(box=z) for z in avoid or []])
        item = dict(dims=[pixels.shape[2],pixels.shape[1]],typeset=dict(role=role,at=list(at),
                    box=region or [0,0,w,h],title=title,detail=detail))
        copy = [("lead",title,"lead")]
        if detail:copy.append(("support",detail,"support"))
        with patch.object(picture_field,"samples",return_value=(list(range(len(pixels))),pixels)):
            layers,state = r.solve(project,seg,item,self.kit,copy,previous)
        policy = dict(scope=item["typeset"],effects=[dict(effect="typeset",**l) for l in layers],
                      mode="overlay" if layers else "keep")
        self.assertEqual(layer_policy.layers(policy,canvas,90),layers)
        if layers:
            self.assertGreaterEqual(state["hold_frames"],state["read_frames"])
            editclock.layout(dict(seg,layers=seg["layers"]+layers),canvas,False)
        return layers,state

    def test_same_copy_changes_side_and_polarity(self):
        image = self.dark.copy()
        image[:,:,160:,:] = np.random.default_rng(5).integers(0,256,(1,180,160,3),dtype=np.uint8)
        a,s = self.solve(image)
        b,t = self.solve(255-image[:,:,::-1,:],previous=s)
        self.assertLess(s["box"][0]+s["box"][2],960)
        self.assertGreater(t["box"][0],960)
        self.assertEqual([a[0]["color"],b[0]["color"]],["#ffffff","#000000"])
        self.assertEqual([l["font"] for l in a],[l["font"] for l in b])
        self.assertGreater(a[0]["size"],a[1]["size"])
        self.assertLess(a[0]["at"][0],a[1]["at"][0])
        self.assertLess(t["settled_by_frame"],s["settled_by_frame"])

    def test_different_meaning_same_picture(self):
        tests = [("点击保存","instruction","notosanssc"),("摄影 林川","credit","notoserifsc"),
                 ("672 mm","metric","robotomono"),("漫游星河","title","notoserifsc")]
        if not r.typefaces.configured("notoserifsc"):
            tests[-1] = ("漫游星河","title","wenkai")
            tests[1] = ("摄影 林川","credit","wenkai-light" if r.typefaces.configured("wenkai-light") else "notosanssc")
        if not r.typefaces.configured("robotomono"):
            tests[2] = ("672 mm","metric","inter" if r.typefaces.configured("inter") else "notosanssc")
        results = [self.solve(self.dark,title,"") for title,_,_ in tests]
        for (_,role,face),(layers,state) in zip(tests,results,strict=True):
            self.assertEqual((state["role"],layers[0]["font"]),(role,face))
        self.assertLess(results[0][1]["box"][1],results[1][1]["box"][1])
        self.assertLess(results[1][0][0]["weight"],results[3][0][0]["weight"])

    def test_timing_budget_and_moving_field(self):
        normal,_ = self.solve(self.dark)
        _,state = self.solve(self.dark,at=(0,9))
        self.assertIn("阅读",state["reason"])
        cut = np.repeat(self.dark,3,0)
        cut[1,:,:145,:] = 247
        moving,measured = self.solve(cut)
        self.assertTrue(measured["picture"]["large_changes"])
        self.assertEqual(moving[0]["rise"],0)
        self.assertGreater(normal[0]["rise"],moving[0]["rise"])
        self.assertGreater(moving[0]["weight"],normal[0]["weight"])
        cut[1] = 247
        layers,empty = self.solve(cut)
        self.assertEqual(layers,[])
        self.assertGreater(empty["rejected"]["contrast"],0)

    def test_condensed_face_and_contrast_guard(self):
        wide,_ = self.solve(self.dark,detail="")
        narrow,choice = self.solve(self.dark,detail="",region=[90,140,380,150])
        if r.typefaces.configured("wdxllubrifontsc") and r.typefaces.configured("notoserifsc"):
            self.assertTrue(choice["condensed"])
            self.assertNotEqual(wide[0]["font"],narrow[0]["font"])
            self.assertEqual(wide[0]["size"],narrow[0]["size"])
        else:
            self.assertLessEqual(narrow[0]["box"][2],380)
            self.assertTrue(r.typefaces.configured(narrow[0]["font"]))
            self.assertLessEqual(narrow[0]["size"],wide[0]["size"])
        light,_ = self.solve(self.dark,role="lyric")
        robust,state = self.solve(np.full_like(self.dark,125),role="lyric")
        self.assertTrue(state["reinforced"])
        self.assertLess(state["signal"]["contrast"],7)
        self.assertGreater(robust[0]["weight"],light[0]["weight"])
        self.assertGreater(robust[1]["weight"],light[1]["weight"])

    def test_rejects_dense_texture_even_with_legible_luminance(self):
        stripes = self.dark.copy()
        stripes[:,:,::2] = 100
        layers,state = self.solve(stripes)
        self.assertFalse(layers)
        self.assertGreater(state["rejected"]["texture"],0)
        self.assertEqual(state["rejected"]["contrast"],0)

    def test_bounds_portrait_and_columns(self):
        v = np.transpose(self.dark,(0,2,1,3))
        layers,chosen = self.solve(v,"云深不知处","","lyric",region=[785,125,105,1200],
                                 canvas=(1080,1920,30))
        self.assertTrue(chosen["upright"])
        self.assertEqual(layers[0]["kind"],"column")
        self.assertEqual(layers[0]["weight"],300 if r.typefaces.configured("wenkai-light") else 320)
        self.assertFalse(self.solve(self.dark,canvas=(1080,1920,30),region=[0,0,1080,600])[0])
        _,alt = self.solve(self.dark,avoid=[[0,0,1150,1080]])
        self.assertGreaterEqual(alt["box"][0],1150)
        self.assertFalse(self.solve(self.dark,avoid=[[0,0,1920,1080]])[0])
        self.assertFalse(self.solve(self.dark,region=[0,0,72,72])[0])
        self.assertFalse(self.solve(self.dark,title="缺字\U0010f123")[0])

    def test_original_scope_and_tamper_checks(self):
        brief = dict(canvas=[1920,1080,30],shots=[dict(id="demo",range=[2,5])])
        req = dict(keep=[],overlay=[],avoid=[],typeset=[["demo","auto","0","3","full","漫游星河","-"]])
        for change in (dict(keep=["demo"]),dict(overlay=["demo:focus"]),dict(typeset=req["typeset"]*2)):
            with self.assertRaises(ValueError):
                layer_policy.prepare(deepcopy(brief),dict(req,**change))
        bad = deepcopy(req)
        bad["typeset"][0][-1] = "仅售99元"
        with self.assertRaises(ValueError):
            layer_policy.prepare(dict(deepcopy(brief),product=dict(id="A")),bad)
        layer_policy.prepare(brief,req)
        layers,_ = self.solve(self.dark,detail="")
        policy = dict(scope=brief["shots"][0]["typeset"],mode="overlay",
                      effects=[dict(effect="typeset",**l) for l in layers])
        for change in (dict(enter=[8,1]),dict(text="未确认"),dict(at=[0,91]),dict(box=[-1,30,400,100])):
            mutated = deepcopy(policy)
            mutated["effects"][0].update(change)
            with self.assertRaises(ValueError):
                layer_policy.layers(mutated,brief["canvas"],90)

    def test_picture_samples_use_the_render_clock(self):
        from motion import frames
        from contextlib import closing
        with TemporaryDirectory() as temp:
            path = Path(temp)/"signal.mp4"
            test_batch.LocalBatch.movie(path)
            indices,rgb = picture_field.samples(path,.4,30,[8,57],[320,180])
            self.assertEqual((indices[0],indices[-1],len(indices)),(8,56,13))
            with closing(frames(path,.4,30,57,[320,180])) as stream:
                for i,frame in enumerate(stream):
                    if i in indices:
                        np.testing.assert_array_equal(rgb[indices.index(i)],np.asarray(frame))


class ResponsiveCLI(test_batch.LocalBatch):
    def test_portrait_exclusions_and_frozen_plan(self):
        src = self.jobs/"品类"
        self.pictures(src,["hook","product","demo","result"])
        Image.new("RGB",(180,320),(246,236,226)).save(src/"hook.png")
        plan = ["skill","plan",src,"--type","commerce","--product","QA","--staging","responsive",
                "--typeset","hook","auto","0","3","full","光影实验","-",
                "--avoid-box","hook:0,0,846,1920","--typeset","demo","auto","0","0.4","full","点击开关","-",
                "--typeset","result","auto","0","3","full","光影实验","-","--avoid-box","result:0,0,1080,1920"]
        result = self.cmd(*plan)
        job = result["jobs"][0]
        hook,product,demo,end = job["sections"]
        self.assertTrue(hook["staging"]["upright"])
        self.assertGreaterEqual(hook["staging"]["box"][0],846)
        self.assertNotIn("layer_policy",product)
        self.assertIn("阅读",demo["staging"]["reason"])
        self.assertEqual(end["layer_policy"]["mode"],"keep")
        self.assertGreater(end["staging"]["rejected"]["avoid"],0)
        # A ticket bound to a different measured decision must stop before project creation.
        tickets = self.app/".local/skill/tickets"
        data = pipeline.read(tickets/(result["ticket"]+".json"))
        data["members"][job["task_key"]]["layout_key"] = "0"*64
        token = pipeline.key(data)[:32]
        pipeline.save(tickets/(token+".json"),data)
        info = self.cmd("skill","resume",token,"--approved-sources","--inspect",code=2)
        self.assertIn("排字与原计划不符",info["jobs"][0]["reasons"][0])
        self.assertFalse((self.app/"projects").exists())

    def test_scoped_verified_render_clean_and_reuse(self):
        src = self.jobs/"试验"
        self.pictures(src,["effect","demo","work"])
        Image.new("RGB",(320,180),(242,239,232)).save(src/"demo.png")
        plan = ["skill","plan",src,"--type","intro","--staging","responsive"]
        result = self.cmd(*plan,"--typeset","demo","auto","0.5","2.5","full","打开设置","SYNC",
                          "--avoid-box","demo:0,0,750,1080")
        job = result["jobs"][0]
        self.assertFalse((self.app/"projects").exists())
        first,state,untouched = [s["staging"] for s in job["sections"]]
        self.assertEqual(first["mode"],"exterior")
        self.assertTrue(first["applied"])
        self.assertFalse(untouched["applied"])
        self.assertEqual(state["role"],"instruction")
        self.assertGreaterEqual(state["box"][0],750)
        self.assertEqual(len(job["layout_key"]),64)
        args = ["skill","resume",result["ticket"],"--preview","--approved-sources","--only","demo"]
        out = self.cmd(*args)["jobs"][0]
        self.assertEqual(out["technical"],"pass")
        self.assertEqual(out["staging"],{"demo":state})
        root = self.app/"projects"/job["project"]
        draft = pipeline.read(root/"project.json")
        self.assertEqual(draft["segments"][1]["layers"][:1],draft["segments"][1]["clean_layers"])
        self.assertEqual(len(draft["segments"][2]["layers"]),1)
        for sec,count in [("0.4",0),("0.5",1),("1.0",2),("2.5",0)]:
            rec = self.cmd("skill","locate",job["project"],out["version"],"--at",sec)
            self.assertEqual(len(rec["active_overlays"]),count)
            self.assertEqual(len(rec["position"]["typography"]),count)
        self.assertEqual(self.cmd(*args)["jobs"][0]["status"],"reused")
        clean = self.cmd(*args,"--clean")["jobs"][0]
        self.assertFalse(clean["staging"])
        self.assertEqual(clean["layer_policies"]["demo"]["effects"],[])
        self.assertNotEqual(clean["sha256"],out["sha256"])
        self.assertEqual(clean["frames"],out["frames"])
