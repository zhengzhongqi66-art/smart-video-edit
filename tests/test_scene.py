"""Real scene/legacy compositors and isolated planning, no real user media."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import editclock
import motion
import pipeline as p
from components.scene import Scene, Track
from components.scene_paint import apply_effects
from components.scene_preset import title_segment
from tests.test_batch import LocalBatch


SIZE = [300,200,24]
A = "#ff512d"


def simple(**props):
    layer = dict(kind="reveal",name="a",box=[20,30,84,48],text="A",rise=0,size=36)
    return dict(id="scene",frames=5,layers=[layer],scene=dict(nodes=dict(a=props)))


class Tracks(unittest.TestCase):
    def test_interval_hold_and_clamp(self):
        t = Track([[1,0,"hold"],[3,2],[5,10]],8,{})
        self.assertEqual([t.at(i) for i in range(8)],[0,0,0,2,6,10,10,10])

    def test_uses_existing_curves(self):
        for curve in motion.CURVES:
            t = Track([[0,-10,curve],[4,10]],5,{})
            self.assertAlmostEqual(t.at(1),20*motion.ease(.25,curve)-10)

    def test_two_ancestors_and_one_driver(self):
        s = simple(parent="inner",x=dict(bind="beat",mul=10),opacity=dict(bind="beat",mul=-1,add=1))
        s["scene"].update(controls={"beat":[[0,0],[4,1]]},groups=dict(
            outer=dict(x=30),inner=dict(parent="outer",rotate=90,pivot=[0,0])))
        sc = Scene(s,SIZE)
        d = sc.inspect(2)
        self.assertEqual(d["controls"]["beat"],.5)
        self.assertEqual(d["nodes"]["a"]["opacity"],.5)
        np.testing.assert_allclose(d["nodes"]["a"]["matrix"],[[0,-1,30],[1,0,5]],atol=1e-6)
        sc.inspect(4)
        self.assertEqual(d,sc.inspect(2))

    def test_invalid_tracks_and_bindings(self):
        cases=[dict(x=v) for v in (True,float("nan"),[[-1,0]],[[5,2]],[[2,1],[2,2]],
                [[0,1,"magic"]],"eval()",dict(bind="absent"),[],dict(bind="p",exec="x"))]
        cases.extend([dict(sx=0),dict(opacity=dict(bind="p",mul=2)),dict(bad=1),
                      dict(effects=[dict(kind="glow",radius=-.2)]),dict(effects=[dict(kind="code")])])
        for props in cases:
            with self.subTest(props=props), self.assertRaises(ValueError):
                s = simple(**props)
                s["scene"]["controls"] = {"p":[[0,0],[4,1]]}
                Scene(s,SIZE)

    def test_group_cycle_missing_duplicate_and_z_order(self):
        s = simple(parent="g")
        for groups in ({},{"g":dict(parent="g")},{"g":dict(parent="h"),"h":dict(parent="g")}):
            s["scene"]["groups"]=groups
            with self.assertRaises(ValueError):Scene(s,SIZE)
        s["scene"]["groups"]={"g":{}}
        s["layers"] *= 2
        with self.assertRaisesRegex(ValueError,"重复"):Scene(s,SIZE)
        s["layers"][1]=dict(s["layers"][0],name="b")
        s["layers"].append(dict(s["layers"][0],name="c"))
        s["scene"]["nodes"]["c"]=dict(parent="g")
        with self.assertRaisesRegex(ValueError,"相邻"):Scene(s,SIZE)

    def test_follow_avoid_across_intermediate_frames_and_effects(self):
        s = simple(parent="g")
        s["scene"]["groups"] = {"g":dict(x=[[0,0],[4,190]])}
        s["avoid"]=[dict(box=[130,30,10,10])]
        with self.assertRaisesRegex(ValueError,"第 1 帧"):p.validate(s,SIZE,{})
        s["avoid"][0]["at"]=[0,1]
        p.validate(s,SIZE,{})
        s["scene"]["groups"]["g"]["effects"]=[dict(kind="glow",radius=10)]
        with self.assertRaisesRegex(ValueError,"第 0 帧"):p.validate(s,SIZE,{})

    def test_protected_segments(self):
        for flag in (dict(protect=True), dict(layer_policy={})):
            with self.assertRaisesRegex(ValueError,"锁定"):
                p.validate(dict(simple(),**flag),SIZE,{})

    def test_both_orientations_and_recipe_uses_real_parameters(self):
        for portrait in (True,False):
            canvas=[1080,1920,24] if portrait else [1920,1080,24]
            s=title_segment("同频","整组联动",portrait)
            editclock.layout(s,canvas,False)
            p.validate(s,canvas,{k:dict(dims=[32,32],duration=None) for k in ("hot","ink","disc","paper")})
            sc=Scene(s,canvas)
            peak=sc.inspect(90)
            self.assertEqual(peak["controls"]["beat"],1)
            self.assertGreater(peak["nodes"]["pin"]["effects"][1]["amount"],1)
            self.assertGreater(peak["nodes"]["bar0"]["matrix"][1][1],
                               sc.inspect(80)["nodes"]["bar0"]["matrix"][1][1])


class Pixels(unittest.TestCase):
    def test_transparent_edges_and_effect_order(self):
        im=Image.new("RGBA",(55,55))
        im.paste("white",(20,20,35,35))
        stack=[dict(kind="tint",amount=1,color="#ff0000"),
               dict(kind="shadow",radius=0,amount=1,x=0,y=12,color="#0000ff")]
        self.assertEqual(apply_effects(im,stack,1,A).getpixel((25,40)),(0,0,255,255))
        self.assertEqual(apply_effects(im,stack[::-1],1,A).getpixel((25,40)),(255,0,0,255))
        blurred=apply_effects(im,[dict(kind="blur",color=A,radius=3)],1,A)
        self.assertEqual(blurred.getpixel((18,25))[:3],(255,255,255))
        self.assertEqual(blurred.getpixel((0,0))[3],0)

    def test_parent_opacity_applied_after_overlap(self):
        s=simple(parent="g")
        s["layers"]=[dict(name=k,kind="panel",box=[26,30,170,80],color=col)
                     for k,col in [("a","#00ff00"),("b","#ff0000")]]
        s["scene"].update(groups=dict(g=dict(opacity=.5)),nodes={k:dict(parent="g") for k in ("a","b")})
        im=next(motion.compose(SIZE,s,{},A))
        bg=motion.atmosphere(300,200,"#0d1011",A).getpixel((120,75))
        np.testing.assert_allclose(im.getpixel((120,75)),(np.array(bg)+[255,0,0])/2,atol=1)

    def test_hidden_source_advances_once_and_only_in_window(self):
        s=simple(x=[[0,-500],[4,0]],opacity=[[0,0],[4,1]])
        s["layers"]=[dict(name="a",kind="media",src="one",at=[1,5],box=[10,10,70,70])]
        calls=[]
        def read(i):
            calls.append(i)
            return Image.new("RGB",(20,20),(i*50,20,10))
        with patch("motion.source",return_value=read):
            images=list(motion.compose(SIZE,s,{},A))
        self.assertEqual(calls,[0,1,2,3])
        self.assertEqual(images[-1].getpixel((30,30)),(150,20,10))

    def test_no_scene_matches_direct_paint_and_intensity(self):
        s=simple()
        s.pop("scene")
        s["layers"][0]["intensity"]=.55
        base=motion.atmosphere(300,200,"#0d1011",A)
        expected=base.copy()
        motion.paint(expected,s["layers"][0],0,5,A,None)
        self.assertEqual(next(motion.compose(SIZE,s,{},A)).tobytes(),
                         Image.blend(base,expected,.55).tobytes())

    def test_thin_source_and_clean(self):
        img=Image.new("RGB",(32,32),"#123456")
        self.assertEqual(motion.c.fit(img,740,3).size,(740,3))
        s=simple(x=120)
        s["layers"]=[dict(kind="media",name="a",src="one")]
        editclock.layout(s,SIZE,True)
        self.assertNotIn("scene",s)
        with patch("motion.source",return_value=lambda i:img):
            frame=next(motion.compose(SIZE,s,{},A))
        self.assertEqual(frame.tobytes(),Image.new("RGB",(300,200),"#123456").tobytes())


class Lifecycle(unittest.TestCase):
    def test_cache_changes_only_target_and_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            s=simple(x=12)
            s["locks"]=["picture"]
            project=dict(schema=1,assets={},type="intro",accent=A,canvas=[1920,1080,24],
                         segments=[s,dict(simple(),id="next")])
            p.bind(folder,project)
            def keys():
                return [r["key"] for r in p.plan(folder,project)[0]]
            first=keys()
            old=deepcopy(project)
            s["scene"]["nodes"]["a"]["x"]=24
            second=keys()
            self.assertNotEqual(first[0],second[0])
            self.assertEqual(first[1],second[1])
            version=folder/"versions"/"test"
            version.mkdir(parents=True)
            for name,data in (("project",old),("sources.lock",{}),("result",{})):
                p.save(version/(name+".json"),data)
            project["parent"]="test"
            with self.assertRaisesRegex(ValueError,"画面已锁"):keys()


class SceneSkill(LocalBatch):
    def test_discover_build_and_no_overwrite(self):
        self.assertIn("shadow",self.cmd("skill","scene")["effects"])
        result=self.cmd("skill","scene","--project","kinetic","--title","联动","--portrait")
        self.assertEqual(result["canvas"],[1080,1920,24])
        self.assertFalse(result["rendered"])
        self.cmd("skill","scene","--project","kinetic",code=2)
        folder=self.app/"projects"/"kinetic"
        project=p.read(folder/"project.json")
        rows,_,assets,_=p.plan(folder,project)
        image=next(motion.compose(project["canvas"],rows[0]["seg"],assets,project["accent"]))
        self.assertEqual(image.size,(1080,1920))
        self.assertFalse((folder/"versions").exists())
