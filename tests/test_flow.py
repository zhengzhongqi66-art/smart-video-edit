"""Routing, data boundaries and cache regression tests. No performance files required."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from components import flow_cli as cli, flowfx, music_sync, scoreflow


class FlowTest(unittest.TestCase):
    def test_geometry_and_seek(self):
        self.assertTrue(np.allclose(flowfx.axis(np.array([.25,.5,.75]),.1),[-.1,0,.1]))
        self.assertEqual(list(flowfx.envelope(np.array([0,.5,1]))),[0,1,0])
        mask=np.full((48,90),255,np.uint8)
        a=flowfx.shape_dust(mask,.6,.7)
        self.assertTrue(a.any())
        self.assertTrue(np.array_equal(a,flowfx.shape_dust(mask,.6,.7)))
        self.assertFalse(flowfx.shape_dust(mask,0,.7).any())

    def test_right_only(self):
        layer=dict(kind="scoreflow",events=[[n*4,70+n%6,4] for n in range(48)])
        normal=scoreflow.strip(layer,90,960,160)
        plain=scoreflow.strip(dict(layer,dust=0),90,960,160)
        self.assertTrue(np.array_equal(normal[:,:480],plain[:,:480]))
        self.assertFalse(np.array_equal(normal[:,600:],plain[:,600:]))

    def test_score_range(self):
        layer=dict(kind="scoreflow",box=[0,0,280,90],events=[[2,60,2],[2,62,3]])
        with self.assertRaises(ValueError):
            flowfx.validate(layer,6)
        with self.assertRaises(ValueError):
            flowfx.validate(dict(layer,events=[[6,70,2]]),6)

    def test_order(self):
        notes=[(0,61,1,1),(1,64,2,1),(2,69,3,1)]
        rows=music_sync.play_order(notes,[(0,1),(2,3),(0,1)])
        self.assertEqual([(r[0],r[1]) for r in rows],[(0,61),(1,69),(2,61)])
        with self.assertRaises(ValueError):
            music_sync.play_order(notes,[(2,4)])

    def test_feature_alignment(self):
        a=np.zeros((40,69))
        a[:20,30]=1
        a[20:,36]=1
        events,similarity=music_sync.follow(a,[(0,60,1,1),(1,66,2,1)],1,3.0)
        self.assertEqual(events[0],[3.,60])
        self.assertAlmostEqual(events[1][0],4.,delta=.1)
        self.assertGreater(similarity,.6)

    def test_cache_scope(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(cli,"cache",return_value=Path(tmp)):
            path=Path(tmp)/"markers.csv"
            path.write_text("0,1.5,60\n1,2,62\n",encoding="utf8")
            a=argparse.Namespace(calibrated=str(path),midi=None,start=1.,seconds=3.,
                                 track=None,span=None)
            def run():
                return cli.align(a,None,"abc",{"audio":9})
            token=run()["sync"]
            with patch.object(music_sync,"calibrated",side_effect=AssertionError):
                self.assertTrue(run()["cache_hit"])
            events=cli.event_layer(token,"abc",1.,48,24)
            self.assertEqual(events,[[12.,60,12.],[24.,62,12.]])
            for sha,start in (("abd",1.),("abc",3.)):
                with self.assertRaises(ValueError):
                    cli.event_layer(token,sha,start,48,24)
            f=Path(tmp)/(token+".json")
            data=json.loads(f.read_text())
            data["events"][0][0]=2
            f.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                run()
            path.write_text("0,1.5,65\n",encoding="utf8")
            self.assertNotEqual(run()["sync"],token)

    def test_midi_tracks(self):
        try:
            import mido
        except ImportError:
            self.skipTest("optional mido")
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"input.mid"
            midi=mido.MidiFile(type=0,ticks_per_beat=96)
            tr=midi.add_track()
            tr.append(mido.Message("note_on",note=67,velocity=60))
            tr.append(mido.Message("note_off",note=67,time=96))
            midi.save(f)
            self.assertEqual(music_sync.melody(f),([(0.,67,1.,0)],0))

    def test_route_isolation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(cli,"ROOT",Path(tmp)),\
            patch.object(cli,"event_layer",side_effect=AssertionError),\
            patch.object(cli,"plan"),patch.object(cli,"bind"):
            for mode in ("title","trail","tone"):
                a=argparse.Namespace(project=mode,mode=mode,frames=96,fps=24,start=0,
                    title="示例",type="intro",ink="#ffffff",halo="#336699",bend=.05,
                    dust=.5,font="zcoolxiaowei")
                result=cli.build(a,"local.mp4","a",dict(dims=[1080,1920],duration=5,audio=None))
                self.assertFalse(result["analysis_run"])
                p=json.loads((Path(tmp)/"projects"/mode/"project.json").read_text(encoding="utf8"))
                self.assertIsNone(p["audio"])
                self.assertEqual(len(p["segments"][0]["layers"]),2)
                with self.assertRaises(ValueError):
                    cli.build(a,"local.mp4","a",dict(dims=[1080,1920],duration=5,audio=None))
