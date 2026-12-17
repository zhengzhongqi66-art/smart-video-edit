"""Run the shipped folder entry in a clean private copy. All movies are synthetic signals."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import os
import json
import shutil
import sys
import subprocess as sp
from PIL import Image
from pipeline import ROOT, read, digest


@unittest.skipUnless(os.name=="nt","Windows distribution entry")
class LocalBatch(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.app=self.base/"execution"
        self.app.mkdir()
        self.jobs=self.base/"incoming"
        self.jobs.mkdir()
        for f in [*ROOT.glob("*.py"),ROOT/"director.cmd",ROOT/"requirements.txt"]:
            if not f.name.startswith("test_"):shutil.copyfile(f,self.app/f.name)
        for name in ("components","templates","library",".agents/skills/smart-video-edit"):
            shutil.copytree(ROOT/name,self.app/name,ignore=shutil.ignore_patterns("__pycache__","test*"))
        self.env={k:v for k,v in os.environ.items() if k.upper() in
                  ("PATH","SYSTEMROOT","WINDIR","COMSPEC","TEMP","TMP","PATHEXT","SYSTEMDRIVE","NUMBER_OF_PROCESSORS")}
        self.env.update(H3_EDIT_PY=sys.executable,PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
        self.assertFalse(any("OPENAI" in k or "CODEX" in k for k in self.env))
        self.assertFalse((self.app/"projects").exists())

    def cmd(self,*args,code=0):
        run=sp.run([os.environ["COMSPEC"],"/d","/c","director.cmd",*map(str,args)],cwd=self.app,env=self.env,
                   text=True,encoding="utf8",errors="replace",capture_output=True,timeout=120)
        self.assertEqual(run.returncode,code,run.stdout[-1600:]+run.stderr[-600:])
        if not run.stdout.strip() and code:
            self.assertIn("未执行完毕",run.stderr)
            return dict(error=run.stderr)
        return json.loads(run.stdout)

    @staticmethod
    def pictures(path,names):
        path.mkdir(parents=True,exist_ok=True)
        for i,name in enumerate(names):
            Image.new("RGB",(320,180),(15+33*i,130,100)).save(path/(name+".png"))

    @staticmethod
    def movie(path,audio=False):
        path.parent.mkdir(parents=True,exist_ok=True)
        args=["ffmpeg","-v","error","-n","-nostdin","-f","lavfi","-i","testsrc2=size=320x180:rate=25:duration=6"]
        if audio:args+=["-f","lavfi","-i","sine=frequency=377:duration=6:sample_rate=48000","-c:a","aac"]
        sp.run(args+["-c:v","libx264","-bf","0",str(path)],check=True)


class BatchFlow(LocalBatch):
    def test_mixed_inbox_from_nothing_to_verified_previews_and_reuse(self):
        a=self.jobs/"介绍"/"桌面工具"
        b=self.jobs/"电商"/"SKU-A"
        c=self.jobs/"教学"/"保存设置"
        d=self.jobs/"介绍"/"缺作品"
        self.pictures(a,["作品","效果","演示"])
        self.pictures(b/"素材",["结果","主图","使用","开场"])
        aux=b/"音频"
        aux.mkdir()
        sp.run(["ffmpeg","-v","error","-n","-f","lavfi","-i","sine=frequency=610:duration=30",
                str(aux/"完整混音.wav")],check=True)
        self.movie(c/"process.mp4",True)
        notes=["[起点] 已打开测试文件","[入口] 设置入口","[操作] 选择主题","[变化] 页面变色","[验证] 重开查看"]
        (c/"process.srt").write_text("".join(f"{i+1}\n00:00:0{i},000 --> 00:00:0{i},900\n{s}\n\n"
                                       for i,s in enumerate(notes)),encoding="utf8")
        self.pictures(d,["效果","演示"])
        flags=["batch",self.jobs,"--verified-markers","--approved-audio"]
        overview=self.cmd(*flags,code=2)
        self.assertEqual(overview["counts"],{"planned":3,"needs_judgment":1},overview)
        self.assertFalse((self.app/"projects").exists())
        flags+=["--approved-sources","--preview"]
        first=self.cmd(*flags,code=2)
        self.assertEqual(first["counts"],{"preview":3,"needs_judgment":1},first)
        expected={"电商":("commerce","shop","master"),"介绍":("intro","show","silent"),
                  "教学":("tutorial","demo","existing")}
        for item in first["jobs"]:
            folder=self.app/"projects"/item["project"]
            if item["status"]!="preview":
                self.assertFalse(folder.exists())
                self.assertEqual(read(Path(item["question"]))["route"],"editorial")
                continue
            row=next(k for k in expected.values() if k[0]==item["type"])
            self.assertEqual((item["type"],item["recipe"],item["sound_mode"]),row)
            self.assertEqual(digest(Path(item["movie"])),item["sha256"])
            self.assertEqual(item["technical"],"pass")
            self.assertFalse(item["human_approved"])
            self.assertGreater(item["usage"]["elapsed_s"],0)
            snapshot=read(Path(item["movie"]).parent/"project.json")
            self.assertEqual(snapshot["kit"]["recipe"],item["recipe"])
            if item["type"]=="tutorial":
                self.assertEqual(len(snapshot["story_plan"]["windows"]),5)
            self.assertFalse((folder/"exports").exists())
        usage={f.name:digest(f) for f in (self.app/"usage").glob("*/*.json")}
        again=self.cmd(*flags,code=2)
        self.assertEqual(again["counts"],{"reused":3,"needs_judgment":1},again)
        self.assertEqual(usage,{f.name:digest(f) for f in (self.app/"usage").glob("*/*.json")})
        self.assertEqual(len(list((self.app/"projects").glob("*/versions/*/movie.mp4"))),3)
        self.assertEqual(len(list(self.app.glob("projects/*/exports"))),0)

    def test_ambiguous_role_only_needs_one_choice(self):
        path=self.jobs/"demo"
        self.pictures(path,["effect","work","demo","demo-2"])
        cmd=["batch",path,"--type","intro"]
        result=self.cmd(*cmd,code=2)["jobs"][0]
        self.assertEqual(result["status"],"needs_judgment")
        ambiguous=next(r for r in result["decisions"] if r["status"]=="ambiguous")
        answer="demo="+ambiguous["candidates"][0]["src"]
        selected=self.cmd(*cmd,"--assign",answer,"--style","plum","--motion","lift")["jobs"][0]
        self.assertEqual(selected["status"],"planned")
        self.assertEqual(sum(bool(r.get("manual")) for r in selected["decisions"]),1)
        self.assertNotEqual(selected["project"],result["project"])
        rejected=self.cmd("decide",result["project"],"--assign","demo=other",code=2)
        self.assertIn("候选不符",rejected["error"])
        dec=self.cmd("decide",result["project"],"--assign",answer)
        self.assertFalse(dec["rendered"])
        self.assertEqual(self.cmd(*cmd)["jobs"][0]["status"],"planned")
        self.assertFalse((self.app/"projects").exists())

    def test_real_matching_no_template_override(self):
        source=self.jobs/"素材"/"take.mp4"
        self.movie(source)
        ref=self.jobs/"对标"/"master.mp4"
        ref.parent.mkdir()
        sp.run(["ffmpeg","-v","error","-n","-i",str(source),"-c","copy","-metadata","title=benchmark",str(ref)],check=True)
        cmd=["batch",self.jobs,"--type","commerce","--approved-sources","--preview"]
        first=self.cmd(*cmd)["jobs"][0]
        self.assertEqual(first["status"],"preview",first)
        q=read(Path(first["movie"]).parent/"project.json")
        self.assertEqual(q["conform"]["reference_sha256"],digest(ref))
        self.assertIsNone(first["recipe"])
        self.assertNotIn(digest(ref),read(Path(first["movie"]).parent/"sources.lock.json").values())
        self.assertEqual(self.cmd(*cmd)["jobs"][0]["status"],"reused")
        self.assertEqual(self.cmd(*cmd,"--style","ink",code=2)["jobs"][0]["status"],"error")
        Path(first["movie"]).write_bytes(b"tampered disposable preview")
        self.assertEqual(self.cmd(*cmd,code=2)["jobs"][0]["status"],"error")
