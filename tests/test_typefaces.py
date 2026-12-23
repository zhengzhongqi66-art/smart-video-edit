import unittest
from unittest.mock import patch
from PIL import Image
import motion
from components import canvas, scene_fx, typefaces as tf


class FontShelf(unittest.TestCase):
    def test_no_paths_or_missing_silently(self):
        for face in ("../other", "C:/example.ttf", "", None, ["id"]):
            with self.assertRaises(ValueError):
                tf.preflight(dict(font=face,kind="reveal",text="字"))
        with self.assertRaisesRegex(ValueError, "预制图案"):
            tf.preflight(dict(font="longcang",kind="reveal",motif="01",text="字"))

    def test_existing_default_unchanged(self):
        self.assertEqual(canvas.glyph("测试",54,680,"white").tobytes(),
                         canvas.glyph("测试",54,680,"white",None).tobytes())
        self.assertEqual(tf.fingerprints([dict(kind="media")]),{})

    @unittest.skipUnless((tf.LIB/"fonts").exists(),"未配本机字体原件")
    def test_library_and_cache_guard(self):
        with patch.object(tf,"SYSTEM_FONT",tf.LIB/"not-present.ttf"):
            self.assertEqual(tf.default_font().read_bytes(),tf.checked("notosanssc"))
            self.assertNotEqual(canvas.glyph("字幕",53,300,"white","notosanssc").tobytes(),
                                canvas.glyph("字幕",53,850,"white","notosanssc").tobytes())
        for name, item in tf.catalogue().items():
            if not tf.configured(name):
                continue
            sample={"sc":"等你下课教室里的灯还亮着你没走","latin":"After Rain 23"}.get(item["script"],"風過青山月落長橋")
            self.assertEqual(tf.missing(name,sample),"",name)
            layer = dict(font=name,kind="reveal",text=sample)
            self.assertEqual(tf.fingerprints([layer])[name],item["sha256"])
            with patch.dict(item,license_sha256="0"*64), self.assertRaisesRegex(ValueError,"摘要"):
                tf.fingerprints([layer])
            with patch.dict(item,sha256="0"*64), self.assertRaisesRegex(ValueError,"摘要"):
                tf.fingerprints([layer])
        with self.assertRaisesRegex(ValueError,"缺字"):
            tf.preflight(dict(kind="type",font="longcang",text="字"+chr(0x10fffd)))

    @unittest.skipUnless((tf.LIB/"fonts").exists(),"未配本机字体原件")
    def test_measure_paint_and_letters_agree(self):
        size = (600,146)
        layer = dict(kind="reveal",box=[0,0,*size],text="等你下课",size=88,align=.5,rise=3,color="#ffffff")
        images = []
        for face in ("longcang","zhimangxing","wenkai"):
            layer["font"]=face
            style=dict(progress=1,order="forward",stagger=.5,lift=22,scale=.8,turn=0)
            alpha=scene_fx.letter_sprite(layer,size,"#ffcc00",style).getchannel(3)
            im=Image.new("RGB",size)
            motion.paint(im,layer,4,6,"#ffcc00",None)
            self.assertEqual(alpha.tobytes(),im.getchannel(0).tobytes())
            images.append(alpha.tobytes())
            for kind in ("reveal","type","metric","chapter","end"):
                frame=Image.new("RGB",(700,230))
                motion.paint(frame,dict(layer,kind=kind,box=[25,25,*size]),2,6,"#ffcc00",None)
                self.assertIsNotNone(frame.getbbox())
        self.assertEqual(len(set(images)),3)
