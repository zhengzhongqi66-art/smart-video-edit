"""Only generated test signals and approved text fixtures; never touches a user project."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import explainer as ex
from editclock import hits
from pipeline import check, read, save


class ExplainerTest(unittest.TestCase):
    def setUp(self):
        self.source = Path(ex.__file__).resolve().parents[1]
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        p = patch.object(ex,"ROOT",self.home)
        p.start()
        self.addCleanup(p.stop)
        self.brief = dict(approved=True,title="定时拍摄",fps=24,steps=[
            dict(title="选好位置",subtitle="画面中留出人物走动的空间",seconds=2),
            dict(title="设置间隔",subtitle="先拍一组短片，确认画面变化的速度",seconds=2),
            dict(title="回看成片",subtitle="动作太快就缩短拍摄间隔",seconds=2)])
        self.path = self.home/"说明.json"

    def video(self, name="source.mp4", size="240x136"):
        path = self.home/name
        sp.run(["ffmpeg","-v","error","-nostdin","-n","-f","lavfi","-i",
                "testsrc2=size="+size+":rate=24:duration=3","-f","lavfi","-i",
                "sine=frequency=440:sample_rate=48000:duration=3",
                "-c:v","libx264","-bf","0","-c:a","aac",str(path)],check=True)
        return dict(path=name,redacted=True,confirmed=True)

    def test_graphics_have_distinct_layouts(self):
        for orient, dims in (("horizontal",[1920,1080]),("vertical",[1080,1920])):
            b = dict(self.brief,orientation=orient,theme="ocean")
            info = ex.create(orient,b,self.home)
            self.assertEqual(info["canvas"],dims+[24])
            self.assertEqual(info["frames"],144)
            self.assertFalse(info["sound"])
            project = read(Path(info["project"]))
            self.assertEqual(project["assets"],{})
            sequences = [tuple(l["kind"] for l in seg["layers"]) for seg in project["segments"]]
            self.assertIn("orbit",sequences[0])
            self.assertTrue({"chapter","type","focus"} <= set(sequences[1]))
            self.assertIn("end",sequences[-1])
            self.assertTrue(all("ruler" in seq and "media" not in seq for seq in sequences))

    def test_longest_allowed_copy_and_revise_names(self):
        b = dict(self.brief,type="intro",theme="amber",fps=25,title="测"*18,steps=[
            dict(title="题"*12,subtitle="甲"*14+"，"+"乙"*15,seconds=2.04) for _ in range(6)])
        info = ex.create("six",b,self.home)
        self.assertEqual(info["frames"],6*51)
        project = read(Path(info["project"]))
        names = [l["name"] for seg in project["segments"] for l in seg["layers"] if l.get("name")]
        self.assertEqual(len(names),len(set(names)))
        self.assertIn("step06_subtitle2",names)

    def test_contain_avoids_recording(self):
        self.brief["steps"][0]["media"]=self.video()
        self.brief["steps"][1]["media"]=self.video("tall.mp4","136x240")
        for orient in ("vertical","horizontal"):
            b = dict(self.brief,orientation=orient)
            info = ex.create(orient,b,self.home)
            for s in read(Path(info["project"]))["segments"][:2]:
                media = s["layers"][0]
                self.assertEqual(media["fit"],"contain")
                self.assertFalse(any(k in media for k in ("zoom","crop","radius","enter")))
                self.assertTrue(all(not hits(media["box"],l["box"]) for l in s["layers"][1:]))
                self.assertEqual(s["clean_layers"],[media])

    def test_partial_locked_sound_and_reuse(self):
        media = self.video()
        self.brief["steps"][0].update(media=media,sound=[
            dict(track="original",src="media",locked=True,at=[12,40])])
        self.brief["steps"][1].update(sound=[dict(track="voice",path=media["path"],confirmed=True)])
        info = ex.create("audio",self.brief,self.home)
        self.assertTrue(info["sound"])
        project = read(Path(info["project"]))
        self.assertEqual(len(project["assets"]),1)
        self.assertEqual(project["segments"][0]["sound"][0]["start"],.5)

    def test_no_source_approval_no_access(self):
        with patch.object(ex,"media_info",side_effect=AssertionError("must not probe")):
            for flag in (dict(confirmed=True),dict(redacted=True),dict(confirmed=False,redacted=True)):
                self.brief["steps"][0]["media"]=dict(path="missing.mp4",**flag)
                with self.assertRaises(ValueError):
                    ex.create("bad",self.brief,self.home)
        del self.brief["steps"][0]["media"]
        self.brief["steps"][0]["sound"]=[dict(track="music",path="missing.wav")]
        with self.assertRaises(ValueError):
            ex.create("bad",self.brief,self.home)
        self.assertFalse((self.home/"projects/bad").exists())

    def test_reject_unsafe_paths_and_unknown_code(self):
        for path in ("../outside.mp4","https://host.invalid/a.mp4",r"\\host\file.mp4","payload.ps1"):
            self.brief["steps"][0]["media"]=dict(path=path,confirmed=True,redacted=True)
            with self.assertRaises(ValueError):
                ex.create("bad",self.brief,self.home)
        del self.brief["steps"][0]["media"]
        for extra in (dict(approved=False),dict(command="not executable"),dict(type="commerce"),
                      dict(orientation="square"),dict(fps=50),dict(steps=self.brief["steps"][:2])):
            with self.assertRaises(ValueError):
                ex.create("bad",dict(self.brief,**extra),self.home)
        for seconds in (True,0,61,float("nan")):
            self.brief["steps"][0]["seconds"]=seconds
            with self.assertRaises(ValueError):
                ex.create("bad",self.brief,self.home)

    def test_no_overwrite_or_failed_draft(self):
        info = ex.create("keep",self.brief,self.home)
        prior = Path(info["project"]).read_bytes()
        with self.assertRaises(ValueError):
            ex.create("keep",dict(self.brief,title="新标题"),self.home)
        self.assertEqual(prior,Path(info["project"]).read_bytes())
        self.brief["steps"][0].update(media=self.video(),seconds=5)
        with self.assertRaises(ValueError):
            ex.create("toolong",self.brief,self.home)
        self.assertEqual([x.name for x in (self.home/"projects").iterdir()],["keep"])

    def test_duplicate_key_and_no_preview(self):
        self.path.write_text('{"approved":false,"approved":true}', encoding="utf-8")
        with redirect_stdout(StringIO()):
            with patch.object(ex.subprocess,"call",side_effect=AssertionError("no render")):
                self.assertEqual(ex.cli(["brief","--brief",str(self.path),"--preview"]),2)
                save(self.path,self.brief)
                self.assertEqual(ex.cli(["brief","--brief",str(self.path)]),2)
                self.assertFalse((self.home/"projects/brief").exists())
                save(self.path,dict(self.brief,type="intro"))
                self.assertEqual(ex.cli(["brief","--brief",str(self.path)]),0)
        self.assertFalse((self.home/"projects/brief/versions").exists())

    def _render(self, canvas, sound):
        # Isolate all project writes AND the child render process in a disposable runtime.
        for name in ("src/explainer.py","src/director.py","src/pipeline.py", "src/smoothness.py","src/motion.py","src/receipt.py","src/meter.py","src/ledger.py",
                     "src/editclock.py","src/soundtrack.py","src/syncmix.py","components/bridge.py",
                     "components/canvas.py","components/numeric.cjs","templates/创作单.md"):
            dest = self.home/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(self.source/name,dest)
        # The short graphic template is an introduction, not evidence of a complete tutorial.
        save(self.path,dict(self.brief,type="intro"))
        cmd = [sys.executable,"-B","-X","utf8",str(self.home/"src/director.py"),
               "explain","synthetic","--brief",str(self.path),"--preview"]
        run = sp.run(cmd,cwd=self.home,capture_output=True,encoding="utf8",errors="replace")
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        receipt = json.loads(run.stdout.strip().splitlines()[-1])
        folder = self.home/"projects"/"synthetic"/"versions"/receipt["version"]
        self.assertEqual(Path(receipt["movie"]),folder/"movie.mp4")
        result = read(folder/"result.json")
        self.assertEqual(result["frames"],144)
        self.assertEqual(result["technical"],"decoded")
        check(folder/"movie.mp4",canvas,144,sound)
        self.assertEqual(len(read(folder/"timeline.json")["sections"]),3)
        info = read(self.home/"usage"/"synthetic"/(result["run_id"]+".json"))
        self.assertTrue(info["elapsed_s"]>0)
        self.assertEqual(receipt["usage"]["elapsed_s"],info["elapsed_s"])
        self.assertEqual(receipt["usage_detail"]["status"],"measured")
        return folder

    def test_unified_measured_preview(self):
        self.brief["steps"][1].update(media=self.video(),sound=[
            dict(track="original",src="media",locked=True)])
        self._render([1920,1080,24],True)

    def test_vertical_graphics_preview(self):
        self.brief["orientation"]="vertical"
        folder = self._render([1080,1920,24],False)
        self.assertEqual(read(folder/"sources.lock.json"),{})
        self.assertTrue(all(not x["sources"] for x in read(folder/"timeline.json")["sections"]))


if __name__=="__main__":
    unittest.main()
