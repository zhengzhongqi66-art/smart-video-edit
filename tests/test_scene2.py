"""Second-stage contract tests. No online sources, samples or third-party executable imports."""
from copy import deepcopy
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import editclock
import motion
import pipeline as p
from components import bridge, vector
from components.orbit_preset import BACK, FRONT, FLIGHT
from components.scene import Scene, Spring, _response
from components.scene_fx import composite, mask_patch, clusters, BLENDS
from tests.test_batch import LocalBatch


SIZE=[320,200,24]
ACCENT="#ff6600"


def icon(**node):
    layer=dict(kind="vector",name="tip",d="M0 0 L40 20 L0 40 Z",viewBox=[0,0,40,40],
               box=[0,0,40,40],fill="#ffffff",stroke=ACCENT,width=1)
    return dict(id="vector",frames=49,layers=[layer],scene=dict(nodes={"tip":node}))


class Physics(unittest.TestCase):
    def test_mit_extracts_unchanged(self):
        js=(Path(bridge.__file__).parent/"numeric.cjs").read_text("utf8")
        for start,end,expected in (
            ("L10,171-181,183-186 (unchanged)","// Motionsmith: motion-math.js L252",
             "644ec5e6a02e2233d910d73e7ce32d4b8333a67a7a48553e7836dd57810f6583"),
            ("L252-265,429-433,435-448 (unchanged)","// Motionsmith: motion-math.js L268",
             "c5f6822354392354cd82cb3a614283df7a137110dd959c3d5c1cad55504eedbe")):
            data=js.split(start+"\n")[1].split("\n\n"+end)[0]
            self.assertEqual(hashlib.sha256(data.encode()).hexdigest(),expected)

    def test_batch_and_time_invariance(self):
        _response.cache_clear()
        cfg=dict(spring=dict(start=4,stiffness=144,mass=1,damping=9))
        with patch.object(bridge,"_batch",wraps=bridge._batch) as call:
            a=Spring(cfg,53,24)
            b=Spring(cfg,53,24)
            self.assertEqual(call.call_count,1)
        self.assertEqual(a.values[:5],[0]*5)
        self.assertEqual(a.values,b.values)
        self.assertGreater(max(a.values),1.2)
        d=Spring(cfg,65,30)
        self.assertAlmostEqual(a.at(16),d.at(19))
        self.assertAlmostEqual(a.at(52),1,places=3)

    def test_critical_overdamped_and_overshoot_guard(self):
        for damping in (24,40):
            t=Spring(dict(spring=dict(stiffness=144,mass=1,damping=damping)),40,24)
            self.assertEqual(t.values,sorted(t.values))
            self.assertLessEqual(t.at(39),1)
        s=icon(opacity=dict(bind="pulse"))
        s["scene"]["controls"]=dict(pulse=dict(spring={}))
        with self.assertRaises(ValueError):Scene(s,SIZE)
        for params in (dict(mass=0),dict(damping=-1),dict(start=-2),dict(start=50),dict(code="x")):
            with self.assertRaises(ValueError):Spring({"spring":params},49,24)


class Geometry(unittest.TestCase):
    def test_uneven_cubic_arc_length(self):
        path,=vector.paths("M0 0 C0 400 60 10 500 100")
        pts=[path.sample(t)[0] for t in np.linspace(0,1,61)]
        steps=np.linalg.norm(np.diff(pts,axis=0),axis=1)
        self.assertLess(steps.max()/steps.min(),1.02)
        self.assertAlmostEqual(vector.paths(BACK)[0].length,vector.paths(FRONT)[0].length,places=6)

    def test_tip_and_orbit_stay_together(self):
        s=icon(follow=dict(d=FLIGHT,progress=[[0,0],[48,1]],orient=True))
        sc=Scene(s,SIZE)
        for i in range(49):
            world=sc.state(i)["tip"][0]
            pos=world@[20,20,1]
            ref=vector.paths(BACK if i<=24 else FRONT)[0]
            point,_,_=ref.sample(i/24 if i<=24 else (i-24)/24)
            np.testing.assert_allclose(pos[:2],point,atol=.01)
        self.assertTrue(sc.inspect(12)["nodes"]["tip"]["follow"]["orient"])

    def test_orient_and_avoid(self):
        s=icon(follow=dict(d="M20 20 V170",orient=True,progress=[[0,0],[48,1]]))
        m=Scene(s,SIZE).state(24)["tip"][0]
        np.testing.assert_allclose(m[:2,:2],[[0,-1],[1,0]],atol=1e-7)
        s["avoid"]=[dict(at=[20,30],box=[14,90,5,6])]
        with self.assertRaisesRegex(ValueError,"避让"):p.validate(s,SIZE,{})

    def test_arc_quadratic_and_no_pen_lift_connector(self):
        layer=icon()["layers"][0]
        layer.update(d="M2 12 q4 -8 8 0 M30 12 A4 4 0 0 1 38 12",fill=None)
        vector.validate(layer)
        image=vector.raster(layer,40,40,ACCENT)
        self.assertIsNone(image.crop((13,0,27,40)).getbbox())
        self.assertIsNotNone(image.crop((27,0,40,40)).getbbox())
        self.assertIsNone(vector.raster(layer,40,40,ACCENT,0).getbbox())
        partial=vector.raster(layer,40,40,ACCENT,.3)
        self.assertLess(partial.getbbox()[2],14)
        tight,l,t=vector.raster(layer,40,40,ACCENT,.3,tight=True)
        self.assertEqual(partial.crop((l,t,l+tight.width,t+tight.height)).tobytes(),tight.tobytes())

    def test_morph_winding_and_endpoints(self):
        layer=icon()["layers"][0]
        target="M0 0 V40 H40 V0 Z"
        for t in (0,.5,1):
            a=vector.raster(layer,60,60,ACCENT,morph=(target,t))
            self.assertTrue(a.getpixel((10,30))[3])
            if t!=.5:
                data=layer if t==0 else dict(layer,d=target)
                self.assertEqual(a.tobytes(),vector.raster(data,60,60,ACCENT).tobytes())
        with self.assertRaises(ValueError):vector.align(layer["d"],"M0 0 L25 25")
        with self.assertRaises(ValueError):vector.align(layer["d"],target+" M0 0 L10 10 V20 Z")

    def test_local_svg_subset(self):
        xml='<svg viewBox="0 0 40 40"><path d="M1 1 H39 V39 H1 Z M10 10 H30 V30 H10 Z" fill="#123456"/></svg>'
        layer,=vector.from_svg(xml,"logo",[0,0,40,40])
        im=vector.raster(layer,40,40,ACCENT)
        self.assertEqual(im.getpixel((3,3)),(18,52,86,255))
        self.assertEqual(im.getpixel((20,20))[3],0)
        for bad in ('<script/>','<use href="logo.svg"/>','<path d="M0 0 L1 1" transform="rotate(50)"/>',
                    '<path d="M0 0 X2 2"/>','<image/>'):
            with self.assertRaises(ValueError):
                vector.from_svg('<svg viewBox="0 0 4 4">'+bad+'</svg>',"bad",[0,0,20,20])

    def test_invalid_node_options(self):
        for bad in (dict(blend="whatever"),dict(draw=2),dict(letters=dict(progress=.5)),
                    dict(follow=dict(d="M0 0 H20 M10 10 H80",progress=.5)),
                    dict(mask=dict(kind="rect",w=-1)),dict(mask=dict(kind="ellipse",invert="yes"))):
            with self.subTest(bad=bad),self.assertRaises(ValueError):p.validate(icon(**bad),SIZE,{})


class Pixels(unittest.TestCase):
    def test_blend_transparent_and_partial(self):
        for mode in BLENDS:
            src=Image.new("RGBA",(3,3),(230,120,10,144))
            dst=Image.new("RGBA",(6,6))
            composite(dst,src,2,1,mode)
            self.assertEqual(dst.getpixel((3,2)),src.getpixel((1,1)))
            composite(dst,src,2,1,mode)
            self.assertEqual(dst.getpixel((3,2))[3],207)
            self.assertEqual(dst.getpixel((0,0))[3],0)
        for mode,expected in (("multiply",64),("screen",192),("dodge",255),("normal",128)):
            dst=Image.new("RGB",(1,1),(128,128,128))
            composite(dst,Image.new("RGBA",(1,1),(128,128,128,255)),0,0,mode)
            self.assertLessEqual(abs(dst.getpixel((0,0))[0]-expected),1)

    def test_matte_keeps_existing_alpha_and_screen_coordinates(self):
        mask=dict(x=15,y=10,w=10,h=10,feather=0,invert=False,kind="rect")
        base=Image.new("RGBA",(40,40),(7,8,9,115))
        for kind in ("rect","ellipse"):
            m=dict(mask,kind=kind)
            im=base.copy()
            mask_patch(im,10,5,m)
            self.assertEqual(im.getpixel((10,10))[3],115)
            self.assertEqual(im.getpixel((20,10))[3],0)
            mask_patch(base2:=base.copy(),10,5,dict(m,invert=True))
            self.assertEqual(base2.getpixel((10,10))[3],0)
            self.assertEqual(base2.getpixel((20,10))[3],115)
        mask_patch(base,10,5,dict(mask,feather=2))
        self.assertTrue(0<base.getpixel((5,8))[3]<115)

    def test_group_mask_after_glow_and_clean(self):
        s=icon(parent="g")
        s["scene"]["groups"]=dict(g=dict(mask=dict(kind="rect",w=[[0,0],[48,45]]),
                                          effects=[dict(kind="glow",radius=6,amount=4)]))
        frames=list(motion.compose(SIZE,s,{},ACCENT))
        bg=motion.atmosphere(320,200,"#0d1011",ACCENT)
        self.assertEqual(frames[0].tobytes(),bg.tobytes())
        self.assertNotEqual(frames[24].tobytes(),bg.tobytes())
        self.assertEqual(frames[24].crop((24,0,320,200)).tobytes(),bg.crop((24,0,320,200)).tobytes())
        clean=deepcopy(s)
        clean["layers"]=[dict(kind="media",src="hero")]
        editclock.layout(clean,SIZE,True)
        self.assertNotIn("scene",clean)

    def test_grapheme_clusters_and_reverse_arrival(self):
        self.assertEqual(clusters("字e\u0301👩\u200d💻"),(1,3,6))
        s=dict(id="chars",frames=3,layers=[dict(kind="reveal",name="title",text="逐光",rise=0,
               box=[20,10,240,120],size=95)],scene=dict(nodes=dict(title=dict(
               letters=dict(progress=[[0,0],[2,1]],stagger=.8,order="reverse",lift=0)))))
        frames=list(motion.compose(SIZE,s,{},ACCENT))
        left=(0,0,112,150)
        self.assertEqual(frames[1].crop(left).tobytes(),frames[0].crop(left).tobytes())
        self.assertNotEqual(frames[1].tobytes(),frames[0].tobytes())
        self.assertNotEqual(frames[2].crop(left).tobytes(),frames[0].crop(left).tobytes())


class Skill(LocalBatch):
    def test_scene_orbit_plan(self):
        info=self.cmd("skill","scene")
        self.assertIn("morph",info["animation"])
        self.assertIn("orbit",info["presets"])
        result=self.cmd("skill","scene","--project","orbit2","--preset","orbit","--portrait")
        self.assertFalse(result["rendered"])
        folder=self.app/"projects"/"orbit2"
        project=p.read(folder/"project.json")
        rows,_,_,n=p.plan(folder,project)
        clean,_,_,n2=p.plan(folder,project,clean=True)
        self.assertEqual(n,n2)
        self.assertEqual([l["src"] for l in clean[0]["seg"]["layers"]],["sky"])
        sc=Scene(rows[0]["seg"],project["canvas"])
        self.assertEqual(sc.inspect(155)["nodes"]["craft-0"]["morph"],1)
        self.assertEqual(sc.inspect(108)["nodes"]["flight"]["mask"]["w"],0)
        self.assertEqual(sc.inspect(72)["nodes"]["flight"]["follow"]["progress"],.5)
