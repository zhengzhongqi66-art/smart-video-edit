"""Depth, exposure and deterministic lights use the ordinary local plan and renderer."""
import hashlib
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import motion
import pipeline as p
from components import optics
from components.scene import Scene, bounds
from components.scene_paint import apply_effects
from tests.test_batch import LocalBatch

CANVAS=[320,200,24]
A="#f8b543"


def sample(**opts):
    layer=dict(kind="vector",name="tile",box=[120,60,80,80],viewBox=[0,0,80,80],
               d="M0 0 H80 V80 H0 Z",fill="#ffffff")
    return dict(id="demo",frames=5,layers=[layer],scene=dict(nodes=dict(tile=opts)))


def point(mat,x,y):
    q=mat@[x,y,1]
    return q[:2]/q[2]


class Camera(unittest.TestCase):
    def test_projection_identity_and_parent_translation(self):
        s=sample(plane={},parent="parent")
        s["scene"]["groups"]=dict(parent=dict(x=21,y=-13))
        m=Scene(s,CANVAS).state(2)["tile"][0]
        np.testing.assert_allclose(point(m,160,100),[181,87])
        np.testing.assert_allclose(point(m,120,60),[141,47])

    def test_parallax_and_fixed_titles(self):
        s=sample(plane=dict(z=200))
        s["scene"]["camera"]=dict(x=36,focal=400)
        s["layers"].extend(dict(s["layers"][0],name=k) for k in ("near","flat"))
        s["scene"]["nodes"].update(near=dict(plane=dict(z=-100)),flat={})
        state=Scene(s,CANVAS).state(2)
        for name,expected in (("near",112),("tile",136),("flat",160)):
            self.assertAlmostEqual(point(state[name][0],160,100)[0],expected)

    def test_focus_rack_and_tilt(self):
        s=sample(plane=dict(z=150,yaw=42,pitch=14))
        s["scene"]["camera"]=dict(focus=[[0,150],[4,-100]],aperture=47)
        sc=Scene(s,CANVAS)
        self.assertFalse(sc.state(0)["tile"][2])
        self.assertTrue(sc.state(4)["tile"][2][-1]["depth_of_field"])
        m=sc.state(1)["tile"][0]
        pts=np.array([point(m,x,y) for x,y in ((120,60),(120,140),(200,60),(200,140))])
        self.assertGreater(abs(np.linalg.norm(pts[0]-pts[1])-np.linalg.norm(pts[2]-pts[3])),1)
        self.assertEqual(sc.inspect(2)["camera"]["focus"],25)
        self.assertEqual(len(sc.inspect(1)["nodes"]["tile"]["matrix"]),3)

    def test_guard_camera_edges_and_physical_limits(self):
        for plane,camera in ((dict(yaw=88),{}),(dict(z=-500),dict(focal=150)),
                             (dict(yaw=75,z=-65),dict(focal=100)),({},dict(aperture=-1))):
            s=sample(plane=plane)
            s["scene"]["camera"]=camera
            with self.assertRaises(ValueError):p.validate(s,CANVAS,{})
        with self.assertRaises(ValueError):bounds([0,0,10,10],np.diag([1,1,-1]))

    def test_defocus_guard_and_shutter_extent(self):
        s=sample(plane=dict(z=0))
        s["scene"]["camera"]=dict(focus=400,aperture=72)
        s["avoid"]=[dict(box=[230,50,12,20])]
        with self.assertRaisesRegex(ValueError,"避让"):p.validate(s,CANVAS,{})
        s=sample(x=[[0,-100],[1,85]],shutter=dict(angle=360,samples=4))
        s["avoid"]=[dict(box=[160,70,10,10],at=[1,2])]
        with self.assertRaisesRegex(ValueError,"第 1 帧"):p.validate(s,CANVAS,{})
        s["scene"]["nodes"]["tile"].pop("shutter")
        p.validate(s,CANVAS,{})


class Exposure(unittest.TestCase):
    def test_extracted_lines_and_weights(self):
        js=(p.ROOT/"components/numeric.cjs").read_text("utf8")
        data=js.split("L268-272,385,388-395,422-425 (unchanged)\n")[1].split("\n\nconst input")[0]
        self.assertEqual(hashlib.sha256(data.encode()).hexdigest(),
            "1c75a5c9b50e8f9ac98c32a3ee8a7a846ab61ad42a78af17d20d2b6927ec9fd7")
        samples=optics.shutter(dict(angle=270,samples=10))
        self.assertAlmostEqual(sum(w for _,w in samples),1)
        self.assertAlmostEqual(sum(t*w for t,w in samples),0)
        self.assertEqual(optics.shutter(dict(angle=0)),((0.,1.),))
        for bad in (dict(samples=1),dict(angle=361),dict(samples=True)):
            with self.assertRaises(ValueError):optics.shutter(bad)

    def test_no_double_decode_even_when_offscreen(self):
        s=sample(x=[[0,-360],[4,0]],plane=dict(yaw=10),shutter=dict(angle=240,samples=8))
        s["layers"]=[dict(kind="media",name="tile",src="one",box=[120,60,80,80],at=[1,5])]
        calls=[]
        def read(i):
            calls.append(i)
            return Image.new("RGB",(80,80),"white")
        with patch("motion.source",return_value=read):
            frames=list(motion.compose(CANVAS,s,{},A))
        self.assertEqual(calls,[0,1,2,3])
        self.assertEqual(len(frames),5)

    def test_transform_trail_and_static_sharpness(self):
        s=sample(x=[[0,-100],[4,100]])
        raw=list(motion.compose(CANVAS,s,{},A))
        s["scene"]["nodes"]["tile"]["shutter"]=dict(angle=360,samples=10)
        blur=list(motion.compose(CANVAS,s,{},A))
        self.assertGreater(blur[2].getpixel((110,94))[0],raw[2].getpixel((110,94))[0])
        self.assertLess(blur[2].getpixel((125,94))[0],raw[2].getpixel((125,94))[0])
        del s["scene"]["nodes"]["tile"]["x"]
        self.assertEqual(next(motion.compose(CANVAS,s,{},A)).tobytes(),raw[2].tobytes())

    def test_shutter_handles_fractional_spring_and_layer_boundary(self):
        s=sample(x=dict(bind="bounce",mul=40),shutter=dict(angle=360,samples=6))
        s["layers"][0]["at"]=[2,4]
        s["scene"]["controls"]=dict(bounce=dict(spring=dict(start=1)))
        sc=Scene(s,CANVAS)
        m=sc.state(2)["tile"][0]
        matrices=list(sc.exposures("tile",2,m))
        np.testing.assert_allclose(matrices[0][0],m)
        self.assertGreater(matrices[-1][0][0,2],m[0,2])
        self.assertFalse(sc.state(4))

    def test_premultiplied_exposure_empty_sample(self):
        im=Image.new("RGBA",(1,1),(255,0,0,255))
        out,x,y=optics.integrate([((im,10,20),.25)])
        self.assertEqual((x,y),(10,20))
        self.assertEqual(out.getpixel((0,0)),(255,0,0,64))
        self.assertIsNone(optics.integrate([]))


class LightAndParticles(unittest.TestCase):
    def test_sweep_uses_global_position_without_adding_alpha(self):
        im=Image.new("RGBA",(100,40),(0,0,0,161))
        fx=dict(kind="light",x=150,y=40,width=6,height=80,angle=0,color="#ffffff",amount=1)
        out=apply_effects(im,[fx],1,A,(100,20))
        self.assertEqual(out.getpixel((50,20)),(255,255,255,161))
        self.assertEqual(out.getpixel((2,20)),(0,0,0,161))

    def test_bloom_only_on_visible_highlights(self):
        src=Image.new("RGBA",(120,120),(255,255,255,0))
        fx=dict(kind="bloom",radius=8,amount=2,threshold=170,color="#ffffff")
        self.assertIsNone(apply_effects(src,[fx],1,A).getbbox())
        src.paste((25,25,25,255),(10,10,20,20))
        src.paste((255,255,255,255),(60,60,75,75))
        out=apply_effects(src,[fx],1,A)
        self.assertEqual(out.getpixel((22,15))[3],0)
        self.assertGreater(out.getpixel((78,70))[3],0)

    def test_repeatable_emitter_and_burst_expiration(self):
        for kind in ("dust","jet","burst"):
            def draw(t,seed):
                return optics.particles(dict(emitter=dict(mode=kind,seed=seed,life=1)),200,140,t,A)
            first=draw(.32,1)
            self.assertIsNotNone(first.getbbox())
            self.assertNotEqual(first.tobytes(),draw(.32,2).tobytes())
            end=draw(1.2,1)
            self.assertEqual(first.tobytes(),draw(.32,1).tobytes())
            self.assertEqual(end.getbbox() is None,kind=="burst")

    def test_emitter_validation_and_fps(self):
        for bad in (dict(count=0),dict(seed=-1),dict(mode="script"),dict(life=0),dict(origin=[0,1,2])):
            with self.assertRaises(ValueError):optics.emitter(dict(emitter=bad))
        s=dict(frames=6,layers=[dict(kind="particles",emitter=dict(count=16,seed=8))])
        frames=list(motion.compose(CANVAS,s,{},A))
        s["scene"]=dict(nodes=dict(stars={}))
        s["layers"][0]["name"]="stars"
        named=list(motion.compose(CANVAS,s,{},A))
        np.testing.assert_allclose(np.asarray(frames[5]),np.asarray(named[5]),atol=1)


class OpticsSkill(LocalBatch):
    def test_plan_clean_and_no_overwrite(self):
        self.assertIn("amber",self.cmd("skill","scene")["presets"])
        self.cmd("skill","scene","--project","a3","--preset","amber")
        folder=self.app/"projects"/"a3"
        project=p.read(folder/"project.json")
        rows,_,_,n=p.plan(folder,project)
        clean,_,_,m=p.plan(folder,project,True)
        self.assertEqual(m,n)
        self.assertNotIn("scene",clean[0]["seg"])
        self.assertEqual([l["src"] for l in clean[0]["seg"]["layers"]],["studio"])
        sc=Scene(rows[0]["seg"],project["canvas"])
        self.assertEqual(sc.inspect(63)["camera"]["focus"],0)
        self.assertEqual(sc.inspect(75)["nodes"]["sparks"]["emitter"]["mode"],"burst")
        self.cmd("skill","scene","--project","a3","--preset","amber",code=2)
