"""Use synthetic frames and isolated CLI projects. No creator footage or downloads."""
import json
import os
import subprocess as sp
import unittest
from pathlib import Path
from copy import deepcopy
from PIL import Image
import motion
import pipeline as p
import editclock
from tests import test_batch
from components import shotlib as lib


class ShotRecipes(unittest.TestCase):
    def test_catalog(self):
        records=lib.catalog()
        self.assertEqual([s["number"] for s in records],list(range(1,151)))
        self.assertEqual(len({s["id"] for s in records}),150)
        self.assertEqual(len({s["card"] for s in records}),124)
        self.assertEqual([c["count"] for c in lib.categories()],[11,13,19,25,22,13,9,23,8,7])
        self.assertTrue(all("tier" not in s for s in records))
        self.assertEqual(lib.catalog(category="转场"),lib.catalog(category="transition"))
        self.assertEqual(len(lib.catalog("转场")),19)
        self.assertEqual(lib.lookup("111")["id"],"cursor-flyover")
        self.assertEqual(lib.catalog("041"),[lib.lookup("41")])
        self.assertEqual(lib.lookup("041"),lib.lookup("山海视差"))
        self.assertEqual(lib.catalog("10"),[lib.lookup("10")])
        for cat in lib.categories():
            both=lib.catalog(category=cat["name"])
            self.assertEqual(cat["numbers"],[s["number"] for s in both])
        for s in records:
            self.assertEqual(lib.lookup(s["label"]),s)
            lib.segment(s["id"],demo=True)
        rows=records[:40]
        self.assertEqual([s["number"] for s in rows],list(range(1,41)))
        self.assertEqual(len({s["id"] for s in rows}),40)
        self.assertEqual(len({s["card"] for s in rows}),39)
        self.assertEqual(len({s["category"] for s in rows}),9)
        self.assertEqual([len(lib.catalog(group=k)) for k in lib.GROUPS],[11,10,10,9,10,10,10,10,10,10,11,8,8,10,9,4])
        self.assertEqual(len(lib.catalog("light-play-moves")),2)
        with self.assertRaises(ValueError):lib.lookup("light-play-moves")
        for bad in ("../shot","http://host","151",""):
            with self.assertRaises(ValueError):lib.lookup(bad)

    def test_all_150_production_paths_both_orientations(self):
        # No demo, no number rails. Changes must be in the actual image.
        for size in [(1920,1080),(1080,1920)]:
            a=Image.new("RGB",size,"#442271")
            a.paste("#73abcd",(130,120,700,890))
            b=Image.new("RGB",size,"#e29142")
            hashes=set()
            for s in lib.catalog():
                with self.subTest(name=s["id"],size=size):
                    req=s["inputs"]
                    many=2 if "pair" in req else int("media" in req)
                    count=next((int(k[-1]) for k in req if k.startswith("items")),0)
                    seg=lib.segment(s["id"],media=["a","b"][:many],fps=24,
                        text="编排实验" if "text" in req else None,
                        items=[f"样本{j}" for j in range(count)],value=52 if "number" in req else None)
                    assets={k:dict(sha256=k,dims=size,duration=9) for k in ["a","b"]}
                    editclock.layout(seg,[*size,24],False)
                    p.validate(seg,[*size,24],assets)
                    layer=seg["layers"][-1]
                    self.assertNotIn("demo",layer)
                    def frame(t):
                        im=a.copy()
                        j=int(t*(seg["frames"]-1))
                        motion.paint(im,layer,j,seg["frames"],"#ccf96c",lambda _:b)
                        return im.resize((140,90)).tobytes()
                    sig=tuple(frame(t) for t in (0,.25,.48,.74,1))
                    self.assertGreater(len(set(sig)),1)
                    self.assertEqual(sig[2],frame(.48))
                    hashes.add(sig)
            self.assertEqual(len(hashes),150)

    def test_reject_bad_inputs(self):
        for slug,params in [
            ("error-retype",dict(text="无前文")),("brace-expand",dict(text=" ")),
            ("list-reveal",dict(items=["一"])),("circle-match-iris",dict(media=["one"])),
            ("scan-bracket-sweep",dict()),("tape-scroll-fixed-pointer",dict(value=-3)),
            ("glow-orb-ambient",dict(media=["a"],anchor=[0,2])),
            ("flash-cut",dict(demo=True,media=["a","b"]))]:
            with self.subTest(slug=slug), self.assertRaises(ValueError):lib.segment(slug,**params)
        seg=lib.segment("blur-slide",text="标题")
        for flag in ("protect","locks","avoid"):
            with self.assertRaises(ValueError):p.validate(dict(seg,**{flag:True}),[1920,1080,30],{})
        bad=deepcopy(seg)
        bad["layers"][0]["command"]="unsafe"
        with self.assertRaises(ValueError):p.validate(bad,[1920,1080,30],{})

    def test_freeze_is_mapped_to_real_frames(self):
        seg=lib.segment("freeze-annotate",media=["film"],starts=[2],text="细节")
        first,still,last,_=seg["layers"]
        fps=30
        self.assertEqual(still["still"],2+first["at"][1]/fps)
        self.assertAlmostEqual(last["start"],still["still"]+1/fps)
        with self.assertRaises(ValueError):
            p.validate(dict(seg,sound=[{"track":"original","src":"film"}]),[1920,1080,fps],{})


class ShotSkill(test_batch.LocalBatch):
    def render(self,pid):
        call=sp.run([os.environ["COMSPEC"],"/d","/c","director.cmd","render",pid],cwd=self.app,
                    env=self.env,capture_output=True,timeout=90)
        self.assertEqual(call.returncode,0,call.stderr)
        return json.loads(call.stdout.decode("utf8").splitlines()[-1])

    def test_cli_two_sources_reuse_and_version_binding(self):
        path=self.jobs/"input"
        self.pictures(path,["left","right"])
        base=["skill","shots","--project","two","--shot","对开门","--portrait","--media",path/"left.png"]
        self.cmd(*base,"--approved-sources",code=2)
        self.cmd(*base,"--media",path/"right.png",code=2)
        self.cmd(*base,"--media",path/"left.png","--approved-sources",code=2)
        self.assertFalse((self.app/"projects"/"two").exists())
        chosen=self.cmd(*base,"--media",path/"right.png","--approved-sources")
        self.assertFalse(chosen["rendered"])
        self.cmd(*base,"--media",path/"right.png","--approved-sources",code=2)
        out=self.render("two")
        rec=self.cmd("skill","locate","two",out["version"],"--at",".9")
        self.assertEqual(len(rec["position"]["sources"]),2)
        self.assertEqual(out["canvas"],[1080,1920,30])
        self.assertEqual(self.render("two")["reused"],["barn-door-split"])

    def test_freeze_video_render_and_source_clock(self):
        video=self.jobs/"source.mp4"
        self.movie(video)
        args=("skill","shots","--project","ice","--shot","16","--text","细节",
              "--fps","25","--seconds","2","--media",video,"--approved-sources")
        self.cmd(*args,"--start","5.8",code=2)
        self.cmd(*args,"--start","1")
        out=self.render("ice")
        self.assertEqual(self.cmd("delivery","verify","ice",out["version"])["technical"],"pass")
        for index,expected in [(15,1.60),(16,1.64),(31,1.64),(32,1.68)]:
            r=self.cmd("skill","locate","ice",out["version"],"--at",str(index/25))
            self.assertFalse(r["shot_demo"])
            self.assertTrue(r["visual_only"])
            self.assertAlmostEqual(r["position"]["sources"][0]["source_s"],expected)

    def test_category_spans_reels(self):
        out=self.cmd("skill","shots","--category","转场")
        self.assertEqual(out["count"],19)
        self.assertEqual(sum(s["number"]<=40 for s in out["shots"]),4)
        args=("skill","shots","--project","reel","--demo")
        self.cmd(*args,"--reel","2","--category","转场",code=2)
        result=self.cmd(*args,"--reel","2")
        self.assertEqual(len(result["shots"]),71)
        self.assertEqual(result["shots"][-1]["id"],"cursor-flyover")
        self.assertEqual(len(self.cmd("skill","shots","--demo","--project","legacy")["shots"]),40)
        output=self.cmd("skill","shots","--demo","--project","cuts","--category","转场")
        self.assertEqual(len(output["shots"]),19)
        third=self.cmd("skill","shots","--demo","--project","finalreel","--reel","3")
        self.assertEqual([r["id"] for r in third["shots"]],[s["id"] for s in lib.catalog()[111:]])
        self.assertEqual(third["frames"],3696)

    def test_final_reel_real_transition(self):
        video=self.jobs/"scene.mp4"
        self.movie(video)
        self.pictures(self.jobs,["destination"])
        self.cmd("skill","shots","--project","ink","--shot","144","--fps","25",
                 "--media",video,"--media",self.jobs/"destination.png","--approved-sources")
        result=self.render("ink")
        version=result["version"]
        receipt=self.cmd("skill","locate","ink",version,"--at","1.4")
        self.assertEqual(receipt["position"]["segment"],"ink-bleed-reveal")
        self.assertEqual(len(receipt["position"]["sources"]),2)
        self.assertFalse(receipt["shot_demo"])
        self.assertEqual(self.cmd("delivery","verify","ink",version)["technical"],"pass")
        self.assertEqual(self.render("ink")["reused"],["ink-bleed-reveal"])

    def test_change_named_title(self):
        args=("skill","shots","--project","single","--shot","02","--text","旧标题")
        self.cmd(*args)
        version=self.render("single")["version"]
        plan=self.cmd("skill","change","single",version,"--find","旧标题","--replace","新标题")
        self.assertFalse(plan["draft_changed"])
        self.assertEqual(plan["impact"]["changes"][0]["segment"],"brace-expand")
        next_version=self.cmd("skill","preview-change",plan["change"],"--preview")["preview"]["version"]
        self.assertNotEqual(version,next_version)
        self.assertEqual(self.cmd("delivery","verify","single",next_version)["technical"],"pass")
        self.assertEqual(p.read(self.app/"projects/single/project.json")["segments"][0]["layers"][0]["text"],"旧标题")
