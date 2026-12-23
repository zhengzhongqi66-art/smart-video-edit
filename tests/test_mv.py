from components.typefaces import configured
"""Music-video decisions must reach real timed layers, not just a planning report."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image
import motion
from components import mv, mv_layout as layouts, mv_score as score, type_pair
import pipeline
from tests import test_batch


def line(text,**fields):
    item = dict(at=[0,72],id="cue1",text=text,mood="open",role="chorus",onsets=[8],
                energy=.45,occurrence=1)
    item.update(fields)
    item["parts"] = score.phrase(item)
    return item


def proposals(item,color=12,style="editorial",avoid=None):
    field = layouts.Picture(np.full((1,135,240,3),color,dtype=np.uint8),[0,0,1920,1080])
    return layouts.candidates(item,[("sample",[0],field)],[1920,1080,24],avoid or [],
                              type_pair.system([item],style))


class Song(unittest.TestCase):
    def test_sections_repeat_markers_and_gaps(self):
        lyrics = [dict(id="a",at=[24,72],text="有风吹来"),
                  dict(id="b",at=[72,120],text="一起，向前"),
                  dict(id="c",at=[180,228],text="一起，向前！")]
        drive = np.ones(252)*.25
        drive[180:228] = .98
        spans = score.describe(lyrics,drive,[60,73,184],24)
        self.assertEqual([x["role"] for x in spans],["intro","verse","chorus","interlude","peak","outro"])
        self.assertEqual(lyrics[-1]["onsets"],[184])
        self.assertEqual(lyrics[-1]["mood"],"tense")
        self.assertEqual(lyrics[1]["parts"],["一起，","向前"])
        lyrics[1]["section"]="bridge"
        score.describe(lyrics,drive,[],24)
        self.assertEqual(lyrics[-1]["role"],"bridge")

    def test_music_changes_actual_edits_with_fixed_footage(self):
        for f in (41,55):
            cuts,events = score.allocate([78,76],96,[],[f],np.zeros(96),24)
            self.assertEqual(cuts,[0,f,96])
            self.assertTrue(events[0]["onset"])
        with self.assertRaises(ValueError):score.allocate([44,50],96,[],[],np.zeros(96),24)

    def test_audio_longer_than_old_driver_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"long.wav"
            sp.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=330:sample_rate=48000:duration=172",
                    "-af","volume=0.24:enable='lt(t,100)'",str(path)],check=True)
            drive,_ = score.listen(path,4128,24)
            self.assertGreater(drive[3600],drive[800]+.5)

    def test_same_words_different_field_and_pacing(self):
        c = line("一声，回响")
        p = proposals(c)[0]
        self.assertTrue(p["pairing"]["mixed"])
        self.assertNotEqual(p["layers"][0]["font"],p["layers"][1]["font"])
        self.assertGreater(p["pairing"]["ink_ratio"],1)
        low = proposals(c,color=125)[0]
        self.assertFalse(low["pairing"]["mixed"])
        self.assertTrue(low["reinforced"])
        self.assertGreaterEqual(low["layers"][0]["weight"],500)
        short = line("一声，回响",at=[0,18])
        quick = proposals(short)[0]
        self.assertFalse(quick["pairing"]["mixed"])
        layouts.timing(short,quick,24)
        self.assertEqual(short["motion"]["mode"],"cut")
        self.assertTrue(short["motion"]["tight"])
        self.assertFalse(proposals(c,avoid=[[0,0,1920,1080]]))

    def test_script_baseline_and_optical_compensation(self):
        c = line("再见 NIGHT",mood="story",role="verse")
        q = proposals(c)[0]
        self.assertTrue(c["script_runs"])
        self.assertEqual(q["form"],"inline-pair")
        self.assertEqual(q["pairing"]["faces"],["notosanssc","inter" if configured("inter") else "wenkai"])
        baselines = [l["box"][1]+type_pair.baseline(l,m)
                     for l,m in zip(q["layers"],q["pairing"]["optics"],strict=True)]
        self.assertEqual(len(set(baselines)),1)
        self.assertEqual(layouts.timing(c,q,24),[0,0])
        self.assertTrue(all(m["stroke_px"]>1 for m in q["pairing"]["optics"]))

    def test_accent_preserves_order_and_locks(self):
        c = line("风从远方吹来",focus="远方")
        q = next(r for r in proposals(c) if r["form"]=="inline-trio")
        self.assertEqual("".join(l["text"] for l in q["layers"]),c["text"])
        self.assertEqual(q["pairing"]["lead"],1)
        self.assertGreater(q["layers"][1]["size"],q["layers"][0]["size"])
        timed = line("等到黎明",sync=[2,35])
        self.assertEqual(layouts.timing(timed,proposals(timed)[0],24),[0,35])

    def test_wrong_focus_overlap_or_missing_mark_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"lyrics.srt"
            f.write_text("1\n00:00:00,000 --> 00:00:02,000\n等到黎明\n",encoding="utf8")
            for a in [dict(focus=["cue1:远方"]),dict(sync=["cue1:2:2"]),dict(rest=["cue2"]),
                      dict(section=["cue1:drop"]),dict(sync=["cue1:2:.7"],focus=["cue1:到黎"])]:
                with self.assertRaises(ValueError):
                    lines = score.parse(f,48,24,SimpleNamespace(**a))
                    score.describe(lines,np.ones(48),[],24)
            f.write_text(f.read_text("utf8")+"\n2\n00:00:01,500 --> 00:00:02,000\n天亮\n",encoding="utf8")
            with self.assertRaises(ValueError):score.parse(f,48,24,SimpleNamespace())

    def test_contour_clearance_and_tall_field(self):
        rgb = np.zeros((2,160,300,3),np.uint8)
        rgb[:,:,20:95]=255
        field = layouts.Picture(rgb,[0,0,1920,1080])
        self.assertLess(field.read([614,230,210,130])["clearance_px"],
                        field.read([1240,230,210,130])["clearance_px"])
        c = line("星河入梦",mood="quiet",role="verse")
        choices = proposals(c,style="ink",avoid=[[0,0,1660,1080]])
        self.assertEqual(choices[0]["form"],"column")
        self.assertGreater(choices[0]["box"][0],1660)

    def test_no_replay_across_a_cut(self):
        c = line("风起",at=[0,60],mood="quiet",role="verse")
        choice = proposals(c)[0]
        layer = choice["layers"][0]
        def pixels(offset,k):
            frame = Image.new("RGB",(1920,1080))
            phase = dict(offset=offset,duration=60,attack=12,release=8,mode="fade")
            motion._plain(frame,(0,60-offset,dict(layer,mv_phase=phase,color="#ffffff"),None),k,"#abcdef")
            return np.asarray(frame)
        for i in (0,3,22,51,54):
            np.testing.assert_array_equal(pixels(5,i),pixels(0,i+5))
        self.assertGreater(pixels(5,0).sum(),0)


class MVEntry(test_batch.LocalBatch):
    def setUp(self):
        super().setUp()
        self.folder=self.jobs/"music"
        self.folder.mkdir()
        self.audio=self.folder/"master.wav"
        self.lyrics=self.folder/"words.srt"
        sp.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=duration=4:frequency=440:sample_rate=48000",
                str(self.audio)],check=True)
        self.lyrics.write_text("1\n00:00:00,250 --> 00:00:03,750\n等到黎明\n",encoding="utf8")
        self.pic=self.folder/"dark.png"
        Image.new("RGB",(320,180),"#121c2a").save(self.pic)

    def test_folder_entry_guards_new_build_and_fingerprint(self):
        base=["skill","plan",self.folder,"--type","mv"]
        denied=self.cmd(*base,"--avoid","all:0,0,1920,1080",code=2)
        self.assertEqual(denied["blocked"],["cue1"])
        self.cmd("skill","mv","build",denied["ticket"],"bad","--approved-sources",code=2)
        ok=self.cmd(*base,"--focus","cue1:黎明")
        self.assertEqual(self.cmd(*base,"--focus","cue1:黎明")["ticket"],ok["ticket"])
        self.assertNotEqual(self.cmd(*base,"--style","ink")["ticket"],ok["ticket"])
        self.assertFalse((self.app/"projects").exists())
        build=["skill","mv","build",ok["ticket"],"trial"]
        self.cmd(*build,code=2)
        self.lyrics.write_text(self.lyrics.read_text("utf8").replace("黎明","日出"),encoding="utf8")
        self.cmd(*build,"--approved-sources",code=2)
        self.assertFalse((self.app/"projects/trial").exists())

    def test_song_to_approved_partial_clean_and_audited_version(self):
        second=self.folder/"light.png"
        Image.new("RGB",(320,180),"#faf0e6").save(second)
        cmd=["skill","mv","plan","--music",self.audio,"--lyrics",self.lyrics,"--video",self.pic,
             "--video",second,"--auto-cuts","--section","cue1:chorus","--sync","cue1:2:1"]
        prep=self.cmd(*cmd)
        ticket=prep["ticket"]
        self.assertTrue(prep["lines"][0]["pairing"]["mixed"])
        self.cmd("skill","mv","build",ticket,"example","--approved-sources")
        self.cmd("skill","mv","build",ticket,"example","--approved-sources",code=2)
        root=self.app/"projects/example"
        project=pipeline.read(root/"project.json")
        mv.check(project)
        first,second=project["segments"]
        self.assertNotEqual(first["layers"][-1]["color"],second["layers"][-1]["color"])
        self.assertGreater(second["layers"][-1]["mv_phase"]["offset"],0)
        self.assertEqual(first["layers"][-1]["box"],second["layers"][-1]["box"])
        for field in ("audio","box","line"):
            changed=deepcopy(project)
            if field=="audio":changed["audio"]["start"]=.2
            elif field=="box":changed["segments"][1]["layers"][1]["box"][0]+=1
            else:changed["mv"]["lines"][0]["role"]="verse"
            with self.assertRaises(ValueError):mv.check(changed)
        def render(*flags):
            run=sp.run([__import__("os").environ["COMSPEC"],"/d","/c","director.cmd","render","example",
                        "--only","shot002",*flags],cwd=self.app,env=self.env,capture_output=True,timeout=90)
            self.assertEqual(run.returncode,0,run.stderr[-700:])
            result=json.loads(run.stdout.splitlines()[-1])
            audit=self.cmd("skill","mv","audit","example",result["version"])
            self.assertTrue(audit["integrated"])
            self.assertEqual(audit["technical"],"pass")
            return self.cmd("skill","locate","example",result["version"],"--at","0")
        design=render()
        self.assertEqual(design["mv"]["song_frame"],first["frames"])
        self.assertEqual(design["mv"]["cue"]["active"],["mv_cue1_0","mv_cue1_1"])
        self.assertGreater(design["mv"]["cue"]["phases"]["mv_cue1_0"],0)
        clean=render("--clean")
        self.assertEqual(clean["mv"]["applied"],0)
        self.assertNotIn("cue",clean["mv"])
        self.assertEqual(clean["frames"],design["frames"])
