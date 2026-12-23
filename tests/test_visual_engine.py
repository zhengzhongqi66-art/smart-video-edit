from components.typefaces import configured
"""Cross-format contracts: use the real engine without a song or its plug-in."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import library
import motion
import pipeline
from tests import test_batch
from components import (edit_rhythm, layer_policy, picture_field, responsive,
                        type_pair, visual_clock, visual_layout)


class SharedLayout(unittest.TestCase):
    def request(self):
        return dict(carry=["a:b"],keep=[],overlay=[],avoid=[],
                    typeset=[[sid,"auto","0","3","full","清晨 DAWN","-"] for sid in ("a","b")])

    def project(self,request,genre="intro",value=12):
        shots=[dict(id=sid,range=[0,3],dims=[320,180]) for sid in ("a","b")]
        brief=dict(canvas=[1920,1080,30],shots=shots)
        layer_policy.prepare(brief,request)
        items={s["id"]:s for s in shots}
        project=dict(canvas=brief["canvas"],type=genre,assets={"source":dict(path=Path(__file__).resolve().as_posix())},
                     segments=[dict(id=s["id"],frames=90,protect=True,avoid=s.get("avoid",[]),
                                    layers=[dict(kind="media",fit="contain",src="source")]) for s in shots])
        frames=[([0],np.full((1,180,320,3),v,np.uint8)) for v in (value,244)]
        with patch.object(picture_field,"samples",side_effect=frames):
            kit=library.choose(genre,staging="responsive")
            library.apply(project,kit,items)
        layer_policy.install(project,items)
        for seg in project["segments"]:layer_policy.validate(seg,project["canvas"])
        visual_clock.check(project)
        return project

    def test_identical_shared_code_and_distinct_intent(self):
        engine=visual_layout.compiler()
        for genre in ("intro","commerce","tutorial"):
            result=self.project(self.request(),genre)
            self.assertEqual(engine,result["visual_engine"])
            self.assertNotIn("mv",result)
            a,b=result["segments"]
            first,second=a["layers"][1:],b["layers"][1:]
            self.assertEqual(len(first),2)
            self.assertEqual([l["font"] for l in first],["notosanssc","inter" if configured("inter") else "wenkai"])
            self.assertEqual([l["box"] for l in first],[l["box"] for l in second])
            self.assertEqual([first[0]["color"],second[0]["color"]],["#ffffff","#000000"])
            self.assertEqual([l["visual_phase"]["offset"] for l in second],[90,90])
            state=result["staging_decisions"]["a"]
            self.assertEqual(state["role"],"instruction" if genre=="tutorial" else "title")
            baselines=[l["box"][1]+type_pair.baseline(l,m)
                       for l,m in zip(first,state["pairing"]["optics"],strict=True)]
            self.assertEqual(len(set(baselines)),1)

    def test_carry_grants_nothing_and_obeys_all_exclusions(self):
        for mutation in ("missing","different","gap","reversed","repeat","different_focus"):
            req=self.request()
            if mutation=="missing":req["typeset"].pop()
            if mutation=="different":req["typeset"][0][5]="另一句"
            if mutation=="gap":req["typeset"][1][2]="0.5"
            if mutation=="reversed":req["carry"]=["b:a"]
            if mutation=="repeat":req["carry"]*=2
            if mutation=="different_focus":req["type_focus"]=["b:清晨"]
            with self.assertRaises(ValueError):self.project(req)
        for req in [dict(self.request(),avoid=["b:0,0,1920,1080"]),self.request()]:
            if not req["avoid"]:
                req["typeset"][0][4]="0,0,800,1080"
                req["typeset"][1][4]="1100,0,800,1080"
            result=self.project(req)
            self.assertTrue(all(len(s["layers"])==1 for s in result["segments"]))

    def test_focus_and_authored_words_cannot_be_replaced(self):
        req=self.request()
        for row in req["typeset"]:row[5]="把声音留下"
        req["type_focus"]=["a:声音","b:声音"]
        project=self.project(req)
        a,b=project["segments"]
        self.assertTrue(project["staging_decisions"]["a"]["focus"]["applied"])
        self.assertEqual([l["text"] for l in a["layers"][1:]],["把","声音","留下"])
        policy=deepcopy(b["layer_policy"])
        policy["effects"][1]["text"]="另写"
        with self.assertRaises(ValueError):layer_policy.layers(policy,project["canvas"],90)
        b["layers"][1]["visual_phase"]["offset"]=0
        with self.assertRaises(ValueError):visual_clock.check(project)
        req["type_focus"]=["a:没有"]
        with self.assertRaises(ValueError):self.project(req)

    def test_risk_reverts_to_one_family_and_no_implicit_carry(self):
        project=self.project(dict(self.request(),carry=[]),value=125)
        a,b=project["segments"]
        self.assertEqual(len(a["layers"]),2)
        self.assertEqual(a["layers"][1]["text"],"清晨 DAWN")
        self.assertEqual(b["layers"][1]["visual_phase"]["offset"],0)
        self.assertTrue(project["staging_decisions"]["a"]["reinforced"])

    def test_an_entrance_can_cross_a_cut_without_restarting(self):
        req=self.request()
        req["typeset"][0][2]="2.9"
        result=self.project(req)
        a,b=result["segments"]
        initial=a["layers"][1]
        resumed=b["layers"][1]
        self.assertGreater(initial["visual_phase"]["attack"],3)
        self.assertEqual(resumed["visual_phase"]["offset"],3)
        def draw(layer,at):
            frame=Image.new("RGB",(1920,1080),"#000000")
            motion._plain(frame,(0,90,dict(layer,color="#ffffff"),None),at,"#cc8800")
            return np.asarray(frame)
        self.assertTrue(draw(resumed,0).any())
        np.testing.assert_array_equal(draw(initial,3),draw(resumed,0))

    def test_neutral_rhythm_knows_only_windows_and_markers(self):
        cuts,evidence=edit_rhythm.allocate([78,76],96,[[0,51]],[51],np.zeros(96),24,[51])
        self.assertEqual(cuts,[0,51,96])
        self.assertEqual(evidence,[dict(frame=51,onset=True,boundary=True,mark=True,energy=0.)])


class WithoutSongAdapter(test_batch.LocalBatch):
    def test_ordinary_skill_exports_after_omitting_all_song_modules(self):
        # Only the isolated private distribution is changed, never the repository.
        for name in ("mv.py","mv_layout.py","mv_score.py"):
            module=self.app/"components"/name
            module.rename(self.base/name)
        src=self.jobs/"片头"
        self.pictures(src,["effect","demo","work"])
        for name,color in [("effect",18),("demo",245)]:
            Image.new("RGB",(320,180),(color,)*3).save(src/(name+".png"))
        args=["skill","plan",src,"--type","intro","--carry-type","effect:demo"]
        for sid in ("effect","demo"):
            args.extend(["--typeset",sid,"auto","0","3","full","清晨 DAWN","-"])
        plan=self.cmd(*args)
        project=plan["jobs"][0]["project"]
        out=self.cmd("skill","resume",plan["ticket"],"--approved-sources","--preview","--only","demo")["jobs"][0]
        self.assertEqual(out["technical"],"pass")
        pos=self.cmd("skill","locate",project,out["version"],"--at","0.1")
        self.assertEqual(pos["visual_engine"],visual_layout.compiler())
        self.assertNotIn("mv",pos)
        self.assertEqual([l["visual_phase"]["offset"] for l in pos["position"]["typography"]],[90,90])
        self.assertEqual(self.cmd("delivery","verify",project,out["version"])["technical"],"pass")
        frozen=pipeline.read(self.app/"projects"/project/"versions"/out["version"]/"project.json")
        self.assertEqual(frozen["visual_engine"],pos["visual_engine"])
