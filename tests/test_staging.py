"""Synthetic input only: verify timing, protection, visual layout and the actual skill path."""
from copy import deepcopy
import unittest

import direction
import editclock
import library
import pipeline
from tests import test_batch
from components import staging


def fixture(tall=False, fixed=False, fps=30):
    canvas = [1080,1920,fps] if tall else [1920,1080,fps]
    items, segments = {}, []
    for sid in ("one","two","three"):
        items[sid] = dict(heading="声波唱片", detail="光与律动", lock_picture=fixed)
        segments.append(dict(id=sid, frames=2*fps, layers=[dict(kind="media",src="disc",start=3)],
                             sound=[dict(track="original",src="disc",start=3,locked=True)],
                             markers=[dict(layer=0,source_s=3.5,label="测试点")]))
    project = dict(canvas=canvas,type="intro",segments=segments)
    return direction.apply(project,dict(title="演示"),items), items


class Staging(unittest.TestCase):
    def test_same_shot_clocks_and_independent_titles(self):
        for tall in (False,True):
            for fixed in (False,True):
                for fps in (24,25,30):
                    original, items = fixture(tall,fixed,fps)
                    kit = library.choose("intro",style="ink",motion="lift",staging="sequence")
                    project = library.apply(deepcopy(original),kit,items)
                    self.assertEqual([s["staging"]["name"] for s in project["segments"]],["press","scope","folio"])
                    for i,(a,b) in enumerate(zip(original["segments"],project["segments"])):
                        for k in ("frames","sound","clean_layers","markers"):
                            self.assertEqual(a[k],b[k])
                        self.assertEqual(b["layers"][0]["src"],"disc")
                        if fixed:self.assertEqual(a["layers"][0],b["layers"][0])
                        self.assertEqual(a["layers"][0]["start"],b["layers"][0]["start"])
                        editclock.layout(b,project["canvas"],False)
                        pipeline.validate(b,project["canvas"],{"disc":dict(dims=[300,300],duration=7)})
                        self.assertEqual(b["markers"][0]["frame"],round(.5*fps))
                        title, = [x for x in b["layers"] if x.get("name")==("title_"+b["id"] if i else "hero")]
                        self.assertEqual(title["text"],"声波唱片")
                        for layer in b["layers"][1:]:
                            if layer.get("text"):
                                self.assertLessEqual(layer["at"][0]+layer["rise"],b["frames"]//2)
                                self.assertFalse(editclock.hits(layer["box"],b["layers"][0]["box"]))

    def test_skip_and_snapshot(self):
        kit=library.choose("intro",staging="press")
        for sentry in ("avoid","focus","panel","overlays","protect","locks","short"):
            project,items=fixture()
            target=project["segments"][0]
            if sentry=="short":target["frames"]=23
            elif sentry in ("protect","locks"):target[sentry]=True
            else:items["one"][sentry]=[1]
            original=deepcopy(target)
            library.apply(project,kit,items)
            self.assertEqual(original,target)
        with self.assertRaises(ValueError):library.choose("intro",staging="../unsafe")
        self.assertNotIn("staging",library.choose("intro"))
        kit["staging"]["compiler"]="stale"
        kit["sha256"]=pipeline.key({k:v for k,v in kit.items() if k!="sha256"})
        project,items=fixture()
        with self.assertRaisesRegex(ValueError,"编排版本"):library.apply(project,kit,items)

    def test_order_is_explicit_and_does_not_slide_over_a_protected_shot(self):
        for bad in ("press/folio","sequence/press/scope","press//press","press/scope/xxx"):
            with self.assertRaises(ValueError):library.choose("intro",staging=bad)
        project,items=fixture()
        items["two"]["protect"]=True
        original=deepcopy(project["segments"][1])
        kit=library.choose("intro",staging="folio/press/scope")
        a,b,c=library.apply(project,kit,items)["segments"]
        self.assertEqual(a["staging"]["name"],"folio")
        self.assertEqual(original,b)
        self.assertEqual(c["staging"]["name"],"scope")


class StagingSkill(test_batch.LocalBatch):
    def test_plan_resume_locate_and_clean(self):
        src=self.jobs/"系列"
        self.pictures(src,["effect","demo","work"])
        def plan(name):
            return self.cmd("skill","plan",src,"--type","intro","--staging",name)
        first=plan("press")
        second=plan("scope")
        a,b=first["jobs"][0],second["jobs"][0]
        self.assertNotEqual(a["project"],b["project"])
        self.assertEqual(a["shot_map"],b["shot_map"])
        self.assertEqual([s["staging"]["applied"] for s in a["sections"]],[True,False,False])
        self.assertFalse((self.app/"projects").exists())
        args=("skill","resume",second["ticket"],"--only","effect","--approved-sources","--preview")
        out=self.cmd(*args)["jobs"][0]
        self.assertEqual(out["staging"]["effect"]["name"],"scope")
        self.assertEqual(out["technical"],"pass")
        report=self.cmd("skill","locate",b["project"],out["version"],"--at","1.6")
        self.assertEqual(report["position"]["segment"],"effect")
        self.assertEqual(report["staging"],out["staging"])
        prior=self.cmd(*args)["jobs"][0]
        self.assertEqual(prior["status"],"reused")
        self.assertEqual(prior["sections"][0]["staging"],report["staging"]["effect"])
        clean=self.cmd(*args,"--clean")["jobs"][0]
        self.assertEqual(clean["staging"],{})
        self.assertFalse(clean["sections"][0]["staging"]["applied"])
        self.assertNotEqual(out["sha256"],clean["sha256"])
        self.assertEqual(out["frames"],clean["frames"])
