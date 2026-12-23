"""Synthetic, local checks: no creator media or model needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import director as d
import receipt
import pipeline as p

class DirectorTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.spec=dict(schema=1,title="test",type="intro",canvas=[1920,1080,30],
          accent="#c1fa4e",assets={"image":dict(path="a.png",role="source",confirmed=True)},audio=None,
          segments=[dict(id="a",frames=6,layers=[dict(kind="media",src="image"),
          dict(kind="reveal",name="hero",text="测试",box=[0,0,500,90],rise=2)]),
          dict(id="b",frames=6,layers=[dict(kind="media",src="image")])])
        p.motion.Image.new("RGB",(128,72),"#202230").save(self.root/"a.png")
        p.save(self.root/"project.json",self.spec)
    def test_new_templates(self):
        for t in p.TYPES:
            with patch.object(d,"project_folder",return_value=self.root/t):
                d.new(t,t)
                with self.assertRaises(FileExistsError):d.new(t,t)
            cfg=p.read(self.root/t/"project.json")
            self.assertEqual(cfg["type"],t)
            self.assertTrue(all(a["confirmed"] is False for a in cfg["assets"].values()))
            with self.assertRaises(ValueError):p.bind(self.root/t,cfg)
    def test_media_gates(self):
        for invalid in ("https://example.invalid/film.mp4","//host/share/film.mp4",r"\\host\share\film.mp4"):
            with self.assertRaises(ValueError):p.local(self.root,invalid)
        a=self.spec["assets"]["image"];a["role"]="reference"
        with self.assertRaises(ValueError):p.bind(self.root,self.spec)
        a["role"]="source";p.bind(self.root,self.spec)
        (self.root/"a.png").write_bytes(b"changed")
        with self.assertRaises(ValueError):p.get_assets(self.root,self.spec)
        with self.assertRaises(ValueError):p.bind(self.root,self.spec)
    def test_protected_and_removed_anchor(self):
        p.bind(self.root,self.spec)
        self.spec["segments"][0]["protect"]=True
        with self.assertRaises(ValueError):p.plan(self.root,self.spec)
        self.spec["segments"][0]["protect"]=False
        self.spec["segments"][0]["markers"]=[dict(source_s=1.0,layer=0,label="deleted")]
        with self.assertRaises(ValueError):p.plan(self.root,self.spec)
    def test_no_audio_revise_restore_and_reuse(self):
        p.bind(self.root,self.spec)
        p.render(self.root,self.spec)
        v=next((self.root/"versions").iterdir())
        meta=p.read(v/"result.json")
        self.assertEqual((meta["frames"],len(meta["streams"])),(12,1))
        d.revise(self.root,v.name,["hero=更换"])
        new=p.read(self.root/"project.json")
        rows,*_=p.plan(self.root,new)
        self.assertEqual([r["hit"] for r in rows],[False,True])
        p.render(self.root,new,only="a")
        v2=next(x for x in (self.root/"versions").iterdir() if x!=v)
        self.assertEqual(p.read(v2/"result.json")["frames"],6)
        report=receipt.describe(self.root,v2.name,"0.1")
        self.assertEqual(report["position"]["segment_frame"],3)
        self.assertIsNone(report["usage"]["tokens"])
        self.assertIsNone(report["usage"]["actual_cost"])
        self.assertEqual(len(receipt.completed(self.root)),2)
        self.assertEqual(p.digest(v/"movie.mp4"),meta["sha256"])
        d.revise(self.root,v.name,[])
        restored=p.read(self.root/"project.json")
        self.assertEqual(restored["segments"],self.spec["segments"])
        rows,*_=p.plan(self.root,restored)
        self.assertTrue(all(r["hit"] for r in rows))
        rows[1]["file"].write_bytes(b"corrupt")
        rows,*_=p.plan(self.root,restored)
        self.assertEqual([r["hit"] for r in rows],[True,False])
    def test_feedback_time(self):
        r=dict(canvas=[1920,1080,30],frames=297,segments=[
            dict(id="a",label="开场",offset=0,frames=150),
            dict(id="b",label="作品",offset=150,frames=147,protect=True)])
        self.assertEqual(receipt.timeline_position(r,"4.999")["segment"],"a")
        self.assertEqual(receipt.timeline_position(r,"5")["segment_frame"],0)
        self.assertTrue(receipt.timeline_position(r,"5.15")["protect"])
        with self.assertRaises(ValueError):receipt.timeline_position(r,"9.9")
        with self.assertRaises(ValueError):receipt.timeline_position(r,"-0.1")
    def test_components(self):
        p.bind(self.root,self.spec)
        assets=p.get_assets(self.root,self.spec)
        for kind in p.motion.KINDS:
            layer=dict(kind=kind,box=[15,15,280,140],rise=2)
            if kind in ("media","seam"):layer["src"]="image"
            if kind=="gather":layer.update(text="轮廓",font="zcoolxiaowei")
            if kind=="column":layer.update(text="落款",font="notosanssc",weight=300)
            if kind=="printtone":layer.update(vignette=.65)
            if kind=="scoreflow":layer["events"]=[[1,71,3]]
            if kind=="chart":
                from components.charts import dataset
                layer.update(data=dataset([["甲",1],["乙",2]],"fixture"),title="比较",unit="秒",note="测试")
            if kind=="vector":
                layer.update(viewBox=[0,0,280,140],d="M10 70 Q80 10 270 72",stroke="accent")
            if kind=="shot":layer=dict(kind=kind,shot="blur-slide",text="镜头库")
            if kind in ("reveal","type","end","metric","chapter"):
                layer["text"]="长中文文案适配测试与对照"
            frames=list(p.motion.compose([320,180,30],dict(frames=5,layers=[layer]),assets,"#fcaf42"))
            self.assertEqual(len(frames),5)
            self.assertEqual(frames[-1].size,(320,180))
            self.assertNotEqual(frames[2].tobytes(),p.motion.atmosphere(320,180,"#0d1011","#fcaf42").tobytes(),kind)

if __name__=="__main__":
    unittest.main()
