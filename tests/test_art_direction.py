"""Style is evidence about an approved design, never a sequence of copied placements."""
from copy import deepcopy
import unittest

import numpy as np
from PIL import Image

from components import (art_direction as art, picture_field, type_pair, visual_clock,
                        visual_layout, visual_text, ink_paint, mv_score)
import motion
from tests import test_batch


def sample():
    def row(face,px,hex_rgb,text):
        return dict(kind="column",font=face,size=px,weight=400,color=hex_rgb,
                    at=[7,80],text=text,box=[330,404,100,120])
    return dict(canvas=[1920,1080,24],segments=[dict(frames=96,layers=[
        row("wenkai",72,"#172033","春"),row("wenkai",72,"#fff2d5","春"),
        row("mashanzheng",58,"#fff2d5","潮"),row("zcoolxiaowei",47,"#fffff4","晚"),
        dict(kind="vector",box=[100,90,11,34],stroke="#df512b",decor=True,d="not transferable")])])


def event(text,mood="story",**extra):
    line=dict(id="mark",text=text,at=[0,90],mood=mood,scale=.06,role="phrase",
              energy=.23,onsets=[],**extra)
    line["parts"]=visual_text.parts(line)
    return line


def choose(line,profile=True,pixels=None,avoid=()):
    palette=type_pair.system([line],"editorial")
    if profile:palette["reference"]=art.study(sample())
    if pixels is None:pixels=np.full((1,90,160,3),24,np.uint8)
    space=picture_field.Picture(pixels,[0,0,1920,1080])
    return visual_layout.candidates(line,[("s",[0],space)],[1920,1080,24],avoid,palette)


class Typography(unittest.TestCase):
    def test_reference_discards_all_payload_and_geometry(self):
        a=sample()
        before=art.study(a)
        for layer in a["segments"][0]["layers"]:
            layer["box"][:2]=[50,10]
            if "text" in layer:layer["text"]="风"
        self.assertEqual(before,art.study(a))
        self.assertNotIn("not transferable",str(before))
        self.assertEqual(before["voices"]["han"]["support"]["font"],"zcoolxiaowei")
        self.assertEqual(before["voices"]["han"]["display"]["font"],"wenkai")
        self.assertEqual(before["edge"],"#172033")
        self.assertIsNone(art.voice(before,"ON AIR","body"))
        self.assertRaises(ValueError,art.reference,"../not-a-project","a")

    def test_address_has_its_own_time_and_explicit_anchor_wins(self):
        line=event("咦 你来了")
        choice=choose(line)[0]
        self.assertEqual([l["text"] for l in choice["layers"]],["咦","你来了"])
        starts=visual_clock.timing(line,choice,24)
        self.assertGreaterEqual(starts[1],12)
        self.assertGreaterEqual(line["motion"]["hold"],line["motion"]["requested_hold"])
        line.update(anchor=27)
        self.assertEqual(visual_clock.timing(line,choice,24),[0,27])
        self.assertEqual(visual_text.parts(dict(text="版本 2026")),["版本","2026"])
        self.assertFalse(art.intent(event("晚风 轻声吹"),None,24)["call"])

    def test_motion_compensation_not_a_full_picture_filter(self):
        pixels=np.full((2,90,160,3),24,np.uint8)
        pixels[1]=94
        for directed in (False,True):
            line=event("海边的风")
            choice=choose(line,directed,pixels)[0]
            self.assertFalse(choice["reinforced"])
            self.assertTrue(choice["signals"]["s"]["guard"])
            visual_clock.timing(line,choice,24)
            shots=[(0,dict(id="s",frames=4)),(4,dict(id="s",frames=86))]
            (_,a),(_,b)=list(visual_clock.slices(line,choice,shots))
            self.assertEqual(b["visual_phase"]["offset"],4)
            ink_paint.validate(a)
            def draw(l,k):
                frame=Image.new("RGB",(1920,1080),"#868686")
                motion._plain(frame,(0,90,l,None),k,"#aa7733")
                return np.asarray(frame)
            np.testing.assert_array_equal(draw(a,4),draw(b,0))
            image=draw(b,16)
            changed=np.any(image!=134,axis=2)
            x,y,w,h=b["box"]
            self.assertTrue(changed.any())
            changed[y:y+h,x:x+w]=False
            self.assertFalse(changed.any())
            invalid=deepcopy(b)
            invalid["finish"]["edge"]=b["color"]
            self.assertRaises(ValueError,ink_paint.validate,invalid)
        self.assertFalse(choose(event("海边的风"),True,pixels,[[0,0,1920,1080]]))
        pixels[1]=255
        self.assertFalse(choose(event("雷声"),True,pixels))

    def test_size_limit_aside_and_aesthetic_regression(self):
        line=event("今天出发 明天相见","open",accent=True)
        choice=choose(line)[0]
        self.assertLessEqual(choice["box"][3],1080*.55)
        short=dict(id="c",text="好么",at=[0,60])
        mv_score.describe([short],np.full(60,.12),[],24)
        self.assertEqual(short["mood"],"quiet")
        old=event("喂 你好吗")
        old.update(status="placed",signals={},layers=[dict(font="notosanssc")],intent=dict(call=True,matched=True),
                   box=[50,50,180,890],motion=dict(starts=[0],mode="fade",tight=False),reinforced=True)
        result=art.judge([old]*10,[1920,1080,24])
        self.assertEqual(result["status"],"review")
        self.assertGreaterEqual(len({r["reason"] for r in result["risks"]}),5)

    def test_narration_breath_echo_and_repetition_review(self):
        line=event("山那边 灯都亮了")
        line["energy"]=.08
        choice=choose(line)[0]
        self.assertTrue(line["intent"]["flow"])
        self.assertEqual(choice["form"],"column")
        self.assertEqual(choice["layers"][0]["text"],line["text"])
        self.assertFalse(art.intent(dict(line,closing=True),None,24)["flow"])
        locked=event(line["text"],anchor=26)
        group=choose(locked)[0]
        self.assertFalse(locked["intent"]["flow"])
        self.assertEqual(visual_clock.timing(locked,group,24),[0,26])
        echo=event("等风再起 再起","open",accent=True)
        group=choose(echo)[0]
        lead,reply=(l["box"] for l in group["layers"])
        self.assertGreater(reply[1]-lead[1],lead[3]*.4)
        visual_clock.timing(echo,group,24)
        echo.update(group,status="placed")
        result=art.judge([dict(echo,role=str(i//6)) for i in range(12)],[1920,1080,24])
        self.assertTrue(any("跨段版式" in r["reason"] for r in result["risks"]))
        self.assertFalse(any("跨段版式" in r["reason"] for r in art.judge([echo]*12,[1920,1080,24])["risks"]))


class SharedEntry(test_batch.LocalBatch):
    def test_verified_ordinary_design_as_reference_and_clean_rejection(self):
        src=self.jobs/"独立样本"
        self.pictures(src,["effect","demo","work"])
        Image.new("RGB",(320,180),(18,28,38)).save(src/"demo.png")
        args=["skill","plan",src,"--type","intro","--typeset","demo","title","0","3","full","手作时光","-"]
        first=self.cmd(*args)
        pid=first["jobs"][0]["project"]
        run=["skill","resume",first["ticket"],"--approved-sources","--preview"]
        version=self.cmd(*run)["jobs"][0]["version"]
        second=self.cmd(*args[:-2],"晨间画报","-","--art-from",pid,version)
        state=second["jobs"][0]["sections"][1]["staging"]
        self.assertTrue(state["art_applied"])
        self.assertEqual(state["art_from"]["version"],version)
        self.assertEqual(state["hierarchy"][0]["text"],"晨间画报")
        approved=self.cmd("skill","resume",second["ticket"],"--approved-sources","--preview","--only","demo")
        self.assertEqual(approved["jobs"][0]["technical"],"pass")
        clean=self.cmd(*run,"--clean")["jobs"][0]["version"]
        self.cmd(*args,"--art-from",pid,clean,code=2)
