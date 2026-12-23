from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image
from components import canvas, font_selection as fs, typefaces as tf, vertical
from components.font_ranking import positions
import editclock
import motion
import pipeline
import receipt


class Ranking(unittest.TestCase):
    def test_ties_unavailable_and_languages(self):
        def entry(name,n,cat="Serif",scripts=("latin",)):
            return dict(family=name,popularity=n,category=cat,subsets=list(scripts))
        rows=[entry("absent",1),entry("B",2),entry("C",2),entry("D",6,scripts=("latin","chinese-simplified")),
              entry("E",6,"Display")]
        table=positions(dict(familyMetadataList=rows))
        self.assertEqual([table["latin",k]["rank"] for k in "BCDE"],[2,2,4,1])
        self.assertEqual(table["sc","D"]["total"],1)
        with self.assertRaises(ValueError):
            positions(dict(familyMetadataList=rows+rows))

    def test_optional_faces_are_not_required_or_silently_substituted(self):
        tf.catalogue()
        with TemporaryDirectory() as d, patch.object(tf,"LIB",Path(d)):
            self.assertTrue(tf.configured("notosanssc"))
            self.assertFalse(tf.configured("notoserifsc"))
            result=fs.select("晴天",faces=["notoserifsc"])
            self.assertFalse(result["available"])
            self.assertIn("缺少",result["excluded"]["notoserifsc"])
            (Path(d)/"fonts"/"notoserifsc").mkdir(parents=True)
            self.assertTrue(tf.configured("notoserifsc"))
            with self.assertRaisesRegex(ValueError,"缺少"):
                tf.checked("notoserifsc")

    def test_builtin_vertical_receipt(self):
        result=fs.select("山川",faces=["notosanssc"],weight=300,vertical=True,tracking=6)
        setting=result["available"][0]["settings"]
        layer=dict(setting,text="山川",box=[0,0,160,300])
        vertical.validate(layer,48)
        self.assertEqual(tf.evidence(layer,48)["weight"],300)

    def test_inventory(self):
        items=list(tf.catalogue().values())
        self.assertEqual(len({v["sha256"] for v in items}),len(items))
        for item in items:
            self.assertEqual(item["license"],"OFL-1.1")
            self.assertTrue(set(item["roles"]) <= set(fs.ROLES))
            self.assertIn(item["script"],fs.SCRIPTS)
            self.assertIn(item["category"],fs.TYPES)
            rank=item.get("ranking")
            if rank:
                self.assertTrue(1 <= rank["rank"] <= rank["total"])


@unittest.skipUnless(all(tf.configured(k) for k in ("notoserifsc","notosanstc","yozai",
                                                     "inter","fraunces","ibmplexsanssc",
                                                     "wenkai-light","wdxllubrifontsc")),
                     "需要扩充字库原件")
class FontProof(unittest.TestCase):
    def test_coverage_and_rank_before_filtering(self):
        rows=fs.select("书",script="sc",category="handwriting",top=2)["available"]
        self.assertEqual([r["id"] for r in rows],["mashanzheng","longcang"])
        self.assertEqual(rows[1]["ranking"]["total"],4)
        result=fs.select("过",faces=["notosanstc","notoserifsc","wenkai","yozai"],thin=True)
        self.assertEqual([r["weight"] for r in result["available"]],[200,300])
        self.assertIn("缺字",result["excluded"]["notosanstc"])
        self.assertIn("字重",result["excluded"]["wenkai"])
        self.assertFalse(fs.select("山",faces=["notoserifsc"],weight=100)["available"])
        self.assertFalse(fs.select("山",faces=["yozai"],top=3)["available"])
        with self.assertRaises(ValueError):
            fs.select("山",faces=["../outside"])

    def test_named_axes_change_pixels_and_match_layout(self):
        for face,text in [("notoserifsc","春山"),("inter","After"),("fraunces","Rain")]:
            with self.subTest(face):
                def mask(weight):
                    return canvas.glyph(text,62,weight,"white",face).getchannel("A")
                self.assertGreater(sum(mask(700).tobytes()),sum(mask(200).tobytes()))
                r=fs.select(text,size=62,faces=[face],weight=200)["available"][0]
                w,h=r["bounds"]
                layer=dict(r["settings"],kind="reveal",text=text,min_size=62)
                self.assertEqual(motion.copy_layout(layer,w,h)[2:4],(200,1))
                self.assertFalse(fs.select(text,size=62,faces=[face],weight=200,box=[w-1,h])["available"])
        with self.assertRaisesRegex(ValueError,"字重"):
            tf.preflight(dict(kind="end",font="notoserifsc",text="春",weight=100))
        self.assertEqual(tf.weight_for(dict(kind="chapter",font="notosanssc",weight=220)),220)

    def test_sheet_paging_and_tamper_after_cache(self):
        report=fs.select("旧巷",script="sc")
        with TemporaryDirectory() as tmp,patch.object(tf,"ROOT",Path(tmp).resolve()):
            paths=fs.specimens(report)
            self.assertGreater(len(paths),1)
            for path in paths:
                with Image.open(path) as art:
                    art.verify()
        with patch.dict(tf.catalogue()["wenkai"],license_sha256="0"*64):
            self.assertIn("摘要",fs.select("旧巷",faces=["wenkai"])["excluded"]["wenkai"])

    def column(self):
        return dict(kind="column",box=[20,12,110,340],size=40,tracking=10,offsets=[0,0,16,16],
                    text="落日 归舟",font="notoserifsc",weight=300,color="#ffffff",color_keys=[[5,"#000000"]],
                    rise=2,fall=2,name="title")

    def test_column_recolor_and_seek(self):
        layer=self.column()
        vertical.validate(layer,10)
        def frame(index,bg):
            im=Image.new("RGB",(200,370),bg)
            motion.paint(im,layer,index,10,"#aaaaaa",None)
            return im.getchannel(0)
        self.assertIsNone(frame(0,"black").getbbox())
        self.assertIsNone(frame(9,"black").getbbox())
        before=frame(4,"black")
        self.assertTrue(before.getbbox())
        self.assertEqual(before.tobytes(),bytes(255-v for v in frame(5,"white").tobytes()))
        self.assertEqual(before.tobytes(),frame(4,"black").tobytes())
        x,y,r,b=before.getbbox()
        self.assertTrue(20<=x<r<=130 and 12<=y<b<=352)
        w,h,cells=vertical.measure(layer)
        self.assertGreater(cells[2][2]-cells[1][2],cells[1][2]-cells[0][2])
        self.assertLessEqual(h,340)
        self.assertLessEqual(w,110)
        for bad in (dict(offsets=[12]),dict(box=[0,0,100,20]),dict(rise=9),dict(tracking=-1),
                    dict(color_keys=[[4,"accent"],[3,"accent"]]),dict(color_keys=[[10,"#123456"]]),
                    dict(font="wenkai",weight=200)):
            with self.assertRaises(ValueError):
                vertical.validate(dict(layer,**bad),10)

    def test_vertical_proof_layout_alternative_and_locks(self):
        r=fs.select("落日 归舟",faces=["notoserifsc"],size=40,vertical=True,tracking=10,weight=300)
        settings=r["available"][0]["settings"]
        self.assertEqual(tuple(r["available"][0]["bounds"]),vertical.measure(dict(settings,text=r["text"]))[:2])
        self.assertFalse(fs.select("落日",vertical=True,size=50,faces=["notoserifsc"],box=[30,15])["available"])
        seg=dict(id="c",frames=10,avoid=[dict(box=[0,0,150,380])],
                 layers=[dict(self.column(),alternatives=[[160,0,90,60],[250,0,100,340]])])
        canvas_size=[1080,1920,24]
        editclock.layout(seg,canvas_size,False)
        self.assertEqual(seg["layers"][0]["box"],[250,0,100,340])
        pipeline.validate(seg,canvas_size,{})
        with self.assertRaisesRegex(ValueError,"保护段"):
            pipeline.validate(dict(seg,protect=True),canvas_size,{})
        with self.assertRaisesRegex(ValueError,"净版"):
            editclock.layout(seg,canvas_size,True)

    def test_time_receipt_uses_frozen_weight(self):
        row=tf.evidence(dict(self.column(),at=[1,8]),12)
        meta=dict(canvas=[1920,1080,24],frames=12,segments=[dict(id="x",label="x",offset=0,frames=12,typography=[row])])
        with patch.object(tf,"catalogue",side_effect=AssertionError):
            at=lambda f:receipt.timeline_position(meta,f"{f}/24")["typography"]
            self.assertEqual(at(0),[])
            self.assertEqual(at(1)[0]["weight"],300)
            self.assertEqual(at(7)[0]["font"],"notoserifsc")
            self.assertEqual(at(8),[])
