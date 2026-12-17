import unittest
from PIL import Image
from components.lightfield import MODES, composite, validate_tracks, sample
from pipeline import validate


class LightTest(unittest.TestCase):
    def test_ribbon_guide_and_ink_release(self):
        track = dict(mode="ribbon",keys=[[0,30,80,210,80,1],[4,30,80,210,80,1]],
                     guide=[[0,30,10,210,10,1],[4,30,150,210,150,1]])
        layer = dict(kind="lightfield",space=[240,160],tracks=[track])
        validate_tracks(layer,5)
        def render(frame):
            image = Image.new("RGB",(240,160))
            composite(image,layer,frame,5,"#00ddff",1)
            return image
        self.assertGreater(render(0).getpixel((120,28))[2],70)
        self.assertGreater(render(4).getpixel((120,132))[2],70)
        self.assertEqual(render(0).getpixel((120,132))[2],0)
        track["guide"][0][0] = 1
        with self.assertRaises(ValueError):
            validate_tracks(layer,5)
        layer["tracks"] = [dict(mode="inkburst",keys=[[1,120,80,30,30,1],[3,120,80,30,30,0]])]
        self.assertIsNone(render(0).getbbox())
        self.assertIsNotNone(render(1).getbbox())
        self.assertIsNone(render(3).getbbox())

    def test_key_clock(self):
        keys = [[1,0,0,20,4,0],[3,10,6,30,4,1]]
        self.assertIsNone(sample(keys,0))
        self.assertEqual(sample(keys,2),[5,3,25,4,.5])
        self.assertIsNone(sample(keys,4))
        for invalid in [keys[::-1], keys*2, [[4,2,3,1,1,1]], [[0,0,0,0,float("nan"),1]]]:
            layer = dict(kind="lightfield",tracks=[dict(mode="bolt",keys=invalid)])
            with self.assertRaises(ValueError):
                validate(dict(id="s",frames=4,layers=[layer]),[320,180,24],{})

    def test_seek_and_bounds(self):
        for mode in MODES:
            layer = dict(kind="lightfield",box=[10,10,240,135],
                         tracks=[dict(mode=mode,keys=[[0,210,116,83,30,1]])])
            validate_tracks(layer,9)
            source = Image.new("RGB",(320,180),"#082020")
            def paint(i):
                im = source.copy()
                composite(im,layer,i,9,"#ff7b33",1)
                return im
            shot = paint(5)
            self.assertNotEqual(shot.tobytes(),source.tobytes(),mode)
            self.assertEqual(shot.crop((250,0,320,180)).tobytes(),source.crop((250,0,320,180)).tobytes())
            paint(1)
            self.assertEqual(shot.tobytes(),paint(5).tobytes(),mode)
