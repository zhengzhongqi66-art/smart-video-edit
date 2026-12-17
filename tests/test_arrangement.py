"""Synthetic fixtures: the planner may choose no animation at all."""
import unittest
from copy import deepcopy
from PIL import Image, ImageChops

import editclock
import library
import motion
import pipeline
from tests import test_batch
from tests.test_staging import fixture
from components.arrangement import decide


class Routing(unittest.TestCase):
    def test_budget_and_unknown(self):
        kit=library.choose("intro",staging="adaptive")
        def row(role,seconds=2,**extra):
            return (dict(id=role,**extra),seconds*30,"记录光线")
        states=decide(kit,[1920,1080,30],[
            row("effect"),row("open"),row("effect"),row("work"),row("effect"),
            row("chapter",1),row("product"),row("unknown"),row("closing")])
        self.assertEqual([s.get("number") for s in states],[1,None,9,None,None,None,None,None,1])
        self.assertIn("阅读",states[5]["reason"])
        self.assertIn("九秒",states[4]["reason"])
        self.assertFalse(decide(kit,[1920,1080,30],[row("effect")],True)[0]["applied"])
        with self.assertRaises(ValueError):library.choose("intro",staging="adaptive/press/folio")

    def test_protected_content_is_unchanged(self):
        for flag in ("protect","locks","focus","overlays","avoid","captions","action","pauses","panel"):
            with self.subTest(flag=flag):
                p,items=fixture()
                items["one"].update(staging_role="open")
                items["one"][flag]=True
                original=deepcopy(p)
                library.apply(p,library.choose("intro",staging="adaptive"),items)
                self.assertEqual(p["segments"],original["segments"])
                self.assertEqual(p["accent"],original["accent"])
        p,items=fixture()
        items["one"]["staging_role"]="open"
        p["segments"][0]["locks"]=["read"]
        before=deepcopy(p["segments"][0])
        library.apply(p,library.choose("intro",staging="adaptive"),items)
        self.assertEqual(before,p["segments"][0])

    def test_native_adapters_are_clipped_and_frozen(self):
        for tall in (False,True):
            for recipe,kind,number in [("tech","intro",2),("show","intro",1),
                                        ("shop","commerce",6),("fast","commerce",9)]:
                p,items=fixture(tall,True,25)
                p["type"]=kind
                items["one"]["staging_role"]="open"
                before=deepcopy(p)
                kit=library.choose(kind,recipe=recipe,staging="adaptive")
                library.apply(p,kit,items)
                seg=p["segments"][0]
                self.assertEqual(seg["staging"]["number"],number)
                old=before["segments"][0]
                for key in ("frames","markers","sound","clean_layers"):
                    self.assertEqual(seg[key],old[key])
                self.assertEqual(seg["layers"][0],old["layers"][0])
                editclock.layout(seg,p["canvas"],False)
                title,=[l for l in seg["layers"] if "motif" in l]
                self.assertFalse(editclock.hits(title["box"],seg["layers"][0]["box"]))
                base=Image.new("RGB",p["canvas"][:2],"#171a28")
                def frame(i):
                    image=base.copy()
                    motion.paint(image,title,i,50,p["accent"],None)
                    return image
                x,y,w,h=title["box"]
                end=frame(49)
                self.assertEqual(frame(title["rise"]).tobytes(),end.tobytes())
                self.assertNotEqual(frame(1).tobytes(),end.tobytes())
                x0,y0,x1,y1=ImageChops.difference(end,base).getbbox()
                self.assertTrue(x<=x0<x1<=x+w and y<=y0<y1<=y+h)
                kit["staging"]["compiler"]="wrong"
                kit["sha256"]=pipeline.key({k:v for k,v in kit.items() if k!="sha256"})
                with self.assertRaisesRegex(ValueError,"编排版本"):
                    library.apply(before,kit,items)


class AdaptiveCLI(test_batch.LocalBatch):
    def test_intro_plan_preview_locate_and_reuse(self):
        src=self.jobs/"潮汐计划"
        self.pictures(src,["effect","demo","work"])
        def plan(*extra):
            return self.cmd("skill","plan",src,"--type","intro",*extra)
        plain=plan()
        result=plan("--staging","adaptive")
        job=result["jobs"][0]
        self.assertEqual(plain["jobs"][0]["shot_map"],job["shot_map"])
        self.assertNotEqual(plain["jobs"][0]["project"],job["project"])
        self.assertFalse((self.app/"projects").exists())
        states={sec["id"]:sec["staging"] for sec in job["sections"]}
        self.assertEqual([s.get("number") for s in states.values()],[1,None,None])
        args=["skill","resume",result["ticket"],"--preview","--approved-sources"]
        out=self.cmd(*args)["jobs"][0]
        self.assertEqual(out["staging"],states)
        self.assertEqual(out["technical"],"pass")
        located=self.cmd("skill","locate",job["project"],out["version"],"--at","3.5")
        self.assertEqual(located["position"]["segment"],"demo")
        self.assertEqual(located["staging"],states)
        self.assertEqual(self.cmd(*args)["jobs"][0]["status"],"reused")
        clean=self.cmd(*args,"--only","effect","--clean")["jobs"][0]
        self.assertEqual(clean["staging"],{})
        self.assertFalse(clean["sections"][0]["staging"]["applied"])

    def test_shop_and_lesson(self):
        c=self.jobs/"商品"
        self.pictures(c,["hook","product","demo","result"])
        plan=self.cmd("skill","plan",c,"--type","commerce","--product","SKU-A",
                      "--staging","adaptive")
        self.assertEqual([s["staging"].get("number") for s in plan["jobs"][0]["sections"]],
                         [6,None,None,None])
        t=self.jobs/"保存设置"
        self.movie(t/"process.mp4",True)
        notes=["[起点] 已打开测试文件","[入口] 设置入口","[操作] 选择主题","[变化] 页面变色","[验证] 重开查看"]
        (t/"process.srt").write_text("".join(
            f"{i+1}\n00:00:0{i},000 --> 00:00:0{i},900\n{z}\n\n" for i,z in enumerate(notes)),encoding="utf8")
        plan=self.cmd("skill","plan",t,"--type","tutorial","--verified-markers","--staging","adaptive")
        secs=plan["jobs"][0]["sections"]
        self.assertTrue(secs)
        self.assertFalse(any(s["staging"]["applied"] for s in secs))
        out=self.cmd("skill","resume",plan["ticket"],"--approved-sources","--preview")["jobs"][0]
        self.assertEqual(out["technical"],"pass")
        self.assertEqual(out["sound_mode"],"existing")
        self.assertFalse(any(s["applied"] for s in out["staging"].values()))
