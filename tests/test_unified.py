"""Synthetic media only. Never starts Jianying or writes to its library."""
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

import unified as u
import unified_fx as fx
import jy_export as jy
import jy_home as home


class UnifiedTest(unittest.TestCase):
    def test_render_requires_explicit_draft_every_time(self):
        import director,io,contextlib
        def render(pid,cmd,folder,info):
            info["events"]=[dict(stage="preview",version="pinned")]
            return 0
        with patch("director.project_folder",return_value=self.root),patch("director.measure",render), \
             patch("director.read",return_value=dict(type="intro")),patch("receipt.describe",return_value={}), \
             patch("unified.build",return_value={}) as build,contextlib.redirect_stdout(io.StringIO()):
            for flags in ([],["--draft"],[]):
                with patch("sys.argv",["director.py","render","sample",*flags]):
                    self.assertEqual(director.main(),0)
            build.assert_called_once_with(self.root,"pinned",draft=True,calibrated=False)
            with patch("sys.argv",["director.py","render","sample","--dr"]), \
                 contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                director.main()
        for args in ({"name":"extra"},{"install":True},{"calibrated":True}):
            with self.assertRaisesRegex(ValueError,"--draft"):
                u.build(self.root,"pinned",**args)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = dict(canvas=[1080,1920,24],accent="#ffffff",
            segments=[dict(id="one",frames=12,layers=[dict(kind="media",src="v")])])

    def wav(self,name,level):
        path = self.root/name
        with wave.open(str(path),"wb") as f:
            f.setparams((2,2,48000,0,"NONE","NONE"))
            f.writeframes(np.full((24000,2),level,dtype="<i2").tobytes())
        return path

    def test_reference(self):
        rng = np.random.default_rng(31)
        music = rng.normal(size=15000).astype("f")
        a = music[300:12300]+rng.normal(size=12000).astype("f")
        self.assertEqual(u.match(a,music,1000)["reference_offset_s"],.3)
        self.assertEqual(u.match(a,-music,1000)["state"],"unknown")
        self.assertEqual(u.match(a*0,music,1000)["state"],"unknown")

    def test_stems(self):
        p = self.wav("m.wav",42)
        asset = u.register(self.root,p)
        self.project["audio"] = {"src":"m"}
        def run(rows):
            return u.audio_plan(self.root,self.project,{"m":asset},12,rows,self.root)
        self.assertEqual(run(None)[0]["mix"],"unknown")
        rows = []
        for kind,level in [("original",40),("音乐",2)]:
            source = self.wav(kind+".wav",level)
            rows.append(dict(kind=kind,label=kind,path=source.name,source=source.name,
                             start=0,frames=12,sha=u.digest(source)))
        self.assertEqual(len(run(rows)),2)
        self.assertIsNone(run(rows)[0]["source_start"])
        for change in (dict(source_start=-1),dict(source_start=24000),
                       dict(confirmed=False),dict(role="reference")):
            with self.assertRaises(ValueError):
                run([dict(rows[0],**change),rows[1]])
        with self.assertRaises(ValueError):run(rows[:1])
        with self.assertRaises(ValueError):run(rows+rows)
        self.wav("original.wav",5)
        with self.assertRaises(ValueError):run(rows)

    def test_dedup(self):
        d = jy.Draft(dict(canvas=[1080,1920,24],frames=24))
        tr = d.track("audio","original")
        for i in range(2):
            a = u.register(self.root,self.wav(str(i)+".wav",12))
            d.media(tr,a,i*12,(i+1)*12,0,audio=True)
        data = d.files(self.root/"test")
        self.assertEqual(len(d.entries),1)
        self.assertEqual(tr[0]["material_id"],tr[1]["material_id"])
        self.assertNotEqual(tr[0]["id"],tr[1]["id"])
        self.assertEqual(data["virtual_store"]["draft_virtual_store"][1]["value"][0]["child_id"],
                         tr[0]["material_id"])
        self.assertEqual(len(data["meta_info"]["draft_materials"][0]["value"]),1)

    def test_object_and_music_cache_recovery(self):
        source=self.wav("a.wav",42)
        a=u.register(self.root,source)
        obj=next((self.root/"objects").glob("*/*.json"))
        obj.write_text("broken")
        self.assertEqual(u.register(self.root,source),a)
        b=u.register(self.root,self.wav("b.wav",43))
        with patch.object(u,"signal",return_value=np.zeros(2000)) as probe:
            result=u.identify(self.root,a,b)
            self.assertEqual(result,u.identify(self.root,a,b))
            self.assertEqual(probe.call_count,2)
            next((self.root/"matches").glob("*.json")).write_text("bad")
            self.assertEqual(result,u.identify(self.root,a,b))
            self.assertEqual(probe.call_count,4)

    def test_draft_readback_tolerates_metadata_not_missing_materials(self):
        movie=self.root/"movie.mp4"
        u.sp.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=96x96:r=24:d=0.5",
                  "-c:v","libx264",str(movie)],check=True)
        self.project["canvas"]=[96,96,24]
        out=self.root/"batch"
        out.mkdir()
        asset=u.register(self.root,movie)
        u.save(self.root/"project.json",self.project)
        u.save(self.root/"sources.lock.json",dict(v=asset["sha256"]))
        hashes={n:u.digest(self.root/n) for n in ("project.json","sources.lock.json")}
        data=dict(canvas=self.project["canvas"],frames=12,sha256=asset["sha256"],sidecars=hashes)
        u.save(self.root/"result.json",data)
        m=dict(**data,assets=dict(v=asset),mp4=str(movie),audio=[])
        m["draft"]=jy.export(self.project,m,out,self.root,"sample",False,False)
        meta=out/"sample"/"draft_meta_info.json"
        body=u.read(meta)
        body["draft_id"]="client-assigned"
        u.save(meta,body)
        self.assertTrue(jy.audit(out,m,self.root)["metadata_changed"])
        body["draft_materials"][0]["value"].clear()
        u.save(meta,body)
        with self.assertRaisesRegex(ValueError,"素材库"):
            jy.audit(out,m,self.root)
        self.assertEqual(jy.audit(out,m,self.root,staged_only=True)["scope"],"staged")
        (out/"staged"/"draft_content.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"留存包"):
            jy.audit(out,m,self.root,staged_only=True)

    def test_custom_library_offline_install(self):
        import os
        with patch.dict(os.environ,LOCALAPPDATA=str(self.root)),patch.object(home,"closed") as closed:
            config=self.root/"JianyingPro/User Data/Config/globalSetting"
            config.parent.mkdir(parents=True)
            lib=self.root/"自定义 草稿"
            lib.mkdir()
            config.write_text("[General]\ncurrentCustomDraftPath="+str(lib).replace(chr(92),chr(92)*2))
            self.assertEqual(home.library(),lib)
            idx=lib/home.INDEX
            old=dict(draft_id="old",draft_fold_path=str(lib/"old"),extra="保留")
            u.save(idx,dict(root_path=str(lib),draft_ids=7,all_draft_store=[old]))
            before=idx.read_bytes()
            movie=self.root/"movie.mp4"
            u.sp.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=96x96:r=24:d=0.5",
                      "-c:v","libx264",str(movie)],check=True)
            self.project["canvas"]=[96,96,24]
            m=dict(canvas=self.project["canvas"],frames=12,assets=dict(v=u.register(self.root,movie)),
                   mp4=str(movie),audio=[])
            out=self.root/"batch"
            out.mkdir()
            info=jy.export(self.project,m,out,self.root,"sample",True,False)
            self.assertTrue(info["home_indexed"])
            self.assertFalse(info["client_tested"])
            self.assertEqual(u.read(idx)["all_draft_store"][1:],[old])
            self.assertEqual(u.read(idx)["draft_ids"],8)
            self.assertEqual((out/home.BACKUP).read_bytes(),before)
            after=idx.read_bytes()
            idx.write_bytes(after+b" ")
            with self.assertRaisesRegex(ValueError,"首页已变化"):
                home.rollback(out,info)
            self.assertEqual(idx.read_bytes(),after+b" ")
            idx.write_bytes(after)
            closed.side_effect=ValueError("运行中")
            with self.assertRaisesRegex(ValueError,"运行中"):
                home.rollback(out,info)
            closed.side_effect=None
            home.rollback(out,info)
            self.assertEqual(idx.read_bytes(),before)
            self.assertTrue((lib/"sample/draft_content.json").is_file())
            lib.rename(self.root/"moved")
            with self.assertRaises(ValueError):home.library()

    def test_paths(self):
        for name in ("../escape","a/b","con","bad.",".."):
            with self.assertRaises(ValueError):jy.destination(self.root,name)
        jy.destination(self.root,"example").mkdir()
        with self.assertRaises(ValueError):jy.destination(self.root,"example")

    def test_library_and_lookup_do_not_authorize(self):
        source = self.root/"incoming"
        source.mkdir()
        path = self.wav("source.wav",150)
        path.rename(source/"a.wav")
        path.write_bytes((source/"a.wav").read_bytes())
        (source/"same.wav").write_bytes(path.read_bytes())
        with patch.object(u,"home",return_value=self.root/"library"):
            result = u.scan("sample",source)
            self.assertEqual(result["duplicates"],1)
            self.assertFalse(u.read(Path(result["index"]))["assets"][0]["confirmed"])
            self.assertEqual(len(u.lookup(path)["libraries"]),1)
            path.write_bytes(b"changed")
            self.assertFalse(u.lookup(path)["registered"])

    def test_calibrated_text(self):
        style = dict(box=[55,1427,970,110],size=61)
        mat,xy = jy.text_material("x","测试",style,True,[1080,1920,24],True)
        self.assertEqual(xy["x"],0)
        self.assertAlmostEqual(xy["y"],-.54375)
        self.assertEqual(jy.json.loads(mat["content"])["styles"][0]["size"],9.9)

    def test_layout(self):
        self.assertEqual(jy.cover(1080,1920,[720,1280],None)["scale"]["x"],1)
        a = self.project["segments"][0]
        a["captions"] = [dict(text="中文",at=[0,12])]
        a["layers"].extend([dict(kind="reveal",text="中文",at=[0,12],box=[55,1427,970,110],
                                 size=61,rise=0,color=color) for color in ["#000000","#ffffff"]])
        lines,art = fx.split(self.project,True)
        self.assertEqual(len(lines[0]),1)
        self.assertIsNone(fx.cached(self.root,self.project,art))
        a["layers"][0]["zoom"]=1.5
        with self.assertRaises(ValueError):fx.split(self.project)

    def test_cache(self):
        self.project["canvas"] = [96,96,24]
        effects = [(3,[dict(kind="vector",box=[0,0,96,96],viewBox=[0,0,96,96],
                          d="M1 1H50V50H1Z",fill="#ffffff")])]
        f,hit = fx.cached(self.root,self.project,effects)
        self.assertFalse(hit)
        with patch.object(fx,"encode",side_effect=AssertionError):
            self.assertTrue(fx.cached(self.root,self.project,effects)[1])
        f.write_bytes(b"invalid")
        with self.assertRaises(ValueError):fx.cached(self.root,self.project,effects)
