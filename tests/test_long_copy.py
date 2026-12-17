"""A05: compare actual ink, decoded exports, protected regions and the clean cut."""
from contextlib import closing, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageChops, ImageDraw

import direction
import editclock
import library
import motion
import pipeline
import receipt


LONG = "按下保存后核对按钮旁的状态，确认操作已生效再继续下一步"
KINDS = ("reveal", "type", "metric", "chapter", "end")


def label(kind, text, y=40):
    return dict(kind=kind, name=kind, box=[50, y, 575, 147], text=text,
                align=1, size=118, min_size=30, rise=4, color="#ff0000")


class LongCopy(unittest.TestCase):
    def test_glyphs_and_stroke_bounds_on_every_frame(self):
        for text in ("看效果", LONG, LONG.replace("操作已", " 12.25% ")):
            for kind in KINDS:
                with self.subTest(kind=kind, text=text):
                    layer = label(kind, text)
                    x,y,w,h = layer["box"]
                    lines,size,weight,k,gap = motion.copy_layout(layer,w,h)
                    self.assertGreaterEqual(size*k, 30)
                    if text=="看效果":
                        self.assertEqual(lines,(text,))
                    else:
                        self.assertEqual(lines,(text.split("确认")[0],"确认"+text.split("确认")[1]))
                    # Compare the complete final letters against non-animated reference glyphs.
                    # The green cursor and dividers must not erase or add red ink.
                    expected = Image.new("L",(700,235))
                    badge = min(h,w//5) if kind=="chapter" else 0
                    images = []
                    for line in lines:
                        g = motion.c.glyph(line,size,weight,"#ff0000")
                        images.append(motion.c.re(g,g.width*k,g.height*k))
                    height = sum(m.height for m in images)+gap*(len(lines)-1)
                    cell = badge if badge and len(lines)==1 else h
                    top = round(y+(cell-height)/2)
                    for m in images:
                        left = x+badge+24 if badge else x+w-m.width-(10 if kind=="type" else 0)
                        expected.paste(m.getchannel("R"),(left,top),m.getchannel("A"))
                        top += m.height+gap
                    self.assertIsNotNone(expected.getbbox())
                    for i,n in [*((i,8) for i in range(8)), (0,1)]:
                        im = Image.new("RGB",expected.size)
                        motion.paint(im,layer,i,n,"#00ff00",None)
                        if kind=="chapter":
                            # Badge and divider have an additional 18 px layout margin.
                            ImageDraw.Draw(im).rectangle((x,y,x+badge,y+badge),fill="black")
                            ImageDraw.Draw(im).rectangle((x,y+h+14,x+w,y+h+17),fill="black")
                        if kind=="end":
                            ImageDraw.Draw(im).rectangle((x,y+h-1,x+w,y+h+2),fill="black")
                        roi = im.getbbox()
                        if roi:
                            self.assertTrue(roi[0]>=x and roi[1]>=y and roi[2]<=x+w and roi[3]<=y+h,roi)
                        if i==n-1:
                            self.assertIsNone(ImageChops.difference(im.getchannel("R"),expected).getbbox())

    def test_catalogs_keep_original_labels_and_picture_clear(self):
        for name in ("shop","fast","story","show","tech","demo","lesson"):
            kind = library.catalog()["recipes"][name]["type"]
            for w,h in ((1920,1080),(1080,1920)):
                with self.subTest(name=name,w=w):
                    item = dict(heading=LONG,detail=LONG)
                    shot = dict(id="one", frames=12, layers=[dict(kind="media",src="picture")])
                    p = dict(type=kind,canvas=[w,h,25],segments=[shot])
                    direction.apply(p,dict(title=LONG),{"one":item})
                    library.apply(p,library.choose(kind,name),{"one":item})
                    editclock.layout(shot,p["canvas"],False)
                    titles = [l for l in shot["layers"] if l.get("name") in ("hero","detail_one")]
                    self.assertEqual([l["text"] for l in titles],[LONG,LONG])
                    picture = shot["layers"][0]["box"]
                    self.assertFalse(any(editclock.hits(l["box"],picture) for l in titles))

    def test_preserves_avoidance_and_refuses_impossible_text(self):
        layer = label("reveal",LONG)
        alternate = [50,300,575,147]
        layer["alternatives"] = [alternate]
        shot = dict(id="one",frames=10,avoid=[dict(box=layer["box"])],layers=[layer])
        editclock.layout(shot,[1920,1080,30],False)
        self.assertEqual(layer["box"],alternate)
        self.assertEqual(layer["text"],LONG)
        for changes in (dict(text="字"*100),dict(text="上行\n下行"),dict(text="A"*90),dict(align=1.1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                editclock.layout(dict(shot,layers=[dict(layer,**changes)]),[1920,1080,30],False)
        for kind in ("seam","sweep"):
            # A small cell cannot hide an overlapping seam handle or a full-screen sweep.
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError,"保护区"):
                editclock.layout(dict(id="one",frames=10,avoid=[dict(box=[96,180,4,40])],
                    layers=[dict(kind=kind,box=[100,100,200,200])]),[1920,1080,30],False)

    def test_decode_designed_and_clean_with_same_protected_pixels(self):
        for canvas in ([1920,1080,30],[1080,1920,25]):
            with self.subTest(canvas=canvas), TemporaryDirectory() as d:
                folder = Path(d)
                w,h,fps = canvas
                source = Image.new("RGB",(w,h),"#181818")
                ImageDraw.Draw(source).rectangle((776,560,928,640),fill="#cccccc")
                source.save(folder/"base.png")
                Image.new("RGB",(300,190),"white").save(folder/"other.png")
                picture = dict(kind="media",src="base")
                layers = [picture]+[label(kind,"看效果",40+175*i) for i,kind in enumerate(KINDS)]
                layers += [dict(kind="seam",src="other",box=[705,130,300,190]),
                           dict(kind="focus",box=[705,510,300,190],pulse=True,rise=3)]
                shot = dict(id="one",frames=7,layers=layers,avoid=[dict(box=[800,580,100,42]),
                                                                dict(box=[645,50,10,900])])
                assets = {s:dict(path=s+".png",role="source",confirmed=True) for s in ("base","other")}
                project = dict(schema=1,type="intro",title="对照",accent="#00ff00",
                               canvas=canvas,assets=assets,segments=[shot])
                pipeline.bind(folder,project)
                for text in ("看效果",LONG,None):
                    case = deepcopy(project)
                    for l in case["segments"][0]["layers"]:
                        if "text" in l:l["text"]=text or LONG
                    with redirect_stdout(StringIO()):
                        pipeline.render(folder,case,clean=text is None)
                    version = receipt.completed(folder)[0]
                    result = receipt.describe(folder,version,"0.16")
                    self.assertEqual((result["technical"],result["frames"]),("decoded",7))
                    self.assertEqual(result["position"]["segment_frame"],int(.16*fps))
                    video = Path(result["movie"])
                    timeline = pipeline.read(video.parent/"timeline.json")
                    section, = timeline["sections"]
                    self.assertEqual(section["captions"],[])
                    self.assertEqual([l["text"] for l in section["labels"]], [text]*5 if text else [])
                    with closing(motion.frames(video,0,fps,7,(w,h))) as frames:
                        for i,frame in enumerate(frames):
                            diff = ImageChops.difference(frame,source)
                            # The middle of the control and the title guard band stay clear.
                            for zone in ((800,580,900,622),(645,50,655,950),(0,h-80,w,h)):
                                self.assertLess(max(high for _,high in diff.crop(zone).getextrema()),8)
                            if text is None:
                                self.assertLess(max(high for _,high in diff.getextrema()),8)
                            elif i==6:
                                for l in layers[1:]:
                                    x,y,p,q=l["box"]
                                    self.assertGreater(max(high for _,high in diff.crop((x,y,x+p,y+q)).getextrema()),100)
                    self.assertEqual(i,6)


if __name__=="__main__":
    unittest.main()
