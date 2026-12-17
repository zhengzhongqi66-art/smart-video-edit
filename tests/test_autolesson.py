"""Synthetic end-to-end coverage of both local teaching marker formats."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import autolesson
import inventory
import pipeline
import planning
import studio


STEPS=["[起点] 初始画面","[入口] 入口标识","[操作] 执行动作","[变化] 状态改变","[验证] 核对结果"]
WINDOWS=[(0,900),(1150,2180),(2300,2980),(3100,4100),(4300,5240)]


def _stamp(ms):
    return f"00:00:{ms//1000:02},{ms%1000:03}"


class AutoLesson(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.home=Path(tmp.name).resolve()
        cls.signal=cls.home/"signal.mp4"
        sp.run(["ffmpeg","-nostdin","-v","error","-n","-f","lavfi","-i",
                "testsrc2=size=160x90:rate=25:duration=6","-f","lavfi","-i",
                "sine=frequency=417:sample_rate=48000:duration=6","-c:v","libx264","-bf","0",
                "-c:a","aac",str(cls.signal)],check=True)
        chapters=cls.home/"marks.ffmeta"
        meta=";FFMETADATA1\n"
        for i,label in enumerate(STEPS):
            meta+=f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={1200*i}\nEND={1200*(i+1)}\ntitle={label}\n"
        chapters.write_text(meta,encoding="utf8")
        cls.chapters=cls.home/"chapters.mp4"
        sp.run(["ffmpeg","-nostdin","-v","error","-n","-i",str(cls.signal),"-f","ffmetadata",
                "-i",str(chapters),"-map","0:v:0","-map","0:a:0","-map_chapters","1","-c","copy",
                str(cls.chapters)],check=True)

    def setUp(self):
        tmp=TemporaryDirectory(dir=self.home)
        self.addCleanup(tmp.cleanup)
        self.work=Path(tmp.name)
        self.root=self.work/"source"
        self.root.mkdir()
        self.movie=self.root/"录屏.mp4"
        self.srt=self.movie.with_suffix(".srt")
        shutil.copyfile(self.signal,self.movie)

    def annotate(self,labels=STEPS,windows=WINDOWS):
        lines=[f"{i}\n{_stamp(a)} --> {_stamp(b)}\n{text}\n"
               for i,((a,b),text) in enumerate(zip(windows,labels),1)]
        self.srt.write_text("\n".join(lines),encoding="utf-8-sig")

    def propose(self,idx=None):
        return autolesson.propose(self.root,idx or inventory.scan(self.root),"合成演示",verified_markers=True)

    def compile_and_check(self,idx,source,sound=True):
        before=deepcopy(idx)
        proposed=self.propose(idx)
        self.assertEqual(idx,before)
        self.assertTrue(proposed["ready"],proposed["reasons"])
        self.assertNotIn(str(self.root),json.dumps(proposed,ensure_ascii=False))
        self.assertEqual(planning.assess(proposed["concept"]),[])
        self.assertEqual(len(proposed["brief"]["approved"]),1)
        folder=self.work/"projects"/"lesson"
        result=studio.intake(folder,self.root,proposed["brief"],inventory=idx)
        self.assertEqual(result["frames"],150)
        self.assertEqual(result["sound"],sound)
        project=pipeline.read(folder/"project.json")
        rows,audio,assets,n=pipeline.plan(folder,project)
        self.assertEqual(n,150)
        with patch.object(pipeline,"ROOT",self.work):
            pitch=planning.freeze("lesson",proposed["concept"])
            self.assertEqual(pitch["stage"],"planned")
            rec=planning.load("lesson",pitch["pitch"],"tutorial")
        proof=planning.bind_windows(project,rows,assets,rec)
        self.assertEqual([p["role"] for p in proof],["start","entry","operate","change","verify"])
        self.assertEqual(len(rows),len(proof))
        cursor=0
        for i,(row,hit) in enumerate(zip(rows,proof)):
            seg=row["seg"]
            self.assertTrue(seg["protect"])
            self.assertEqual(row["offset"],cursor)
            self.assertEqual(len(seg["layers"]),1)
            source_image=seg["layers"][0]
            self.assertEqual(source_image["kind"],"media")
            self.assertEqual(source_image["fit"],"contain")
            self.assertAlmostEqual(source_image["start"],cursor/25)
            self.assertEqual(seg["markers"][0]["source"],source)
            self.assertEqual(seg["markers"][0]["label"],STEPS[i])
            self.assertEqual(hit["segment"],seg["id"])
            self.assertGreaterEqual(hit["frames"][0],cursor)
            if sound:
                clip=seg["sound"][0]
                self.assertTrue(clip["locked"])
                self.assertEqual(clip["track"],"original")
                self.assertAlmostEqual(clip["start"],cursor/25)
                self.assertEqual(clip["at"],[0,seg["frames"]])
            cursor+=seg["frames"]
            self.assertLessEqual(hit["frames"][1],cursor)
        self.assertEqual(cursor,150)
        self.assertEqual(bool(audio),sound)
        return proposed

    def test_real_embedded_chapter_titles_take_precedence_over_plain_subtitles(self):
        shutil.copyfile(self.chapters,self.movie)
        self.annotate(["普通字幕，不是标记"]*5)
        idx=inventory.scan(self.root)
        out=self.compile_and_check(idx,"chapter")
        self.assertEqual(out["brief"]["shots"][2]["range"],[2.4,3.6])
        self.assertEqual(out["concept"]["beats"][4]["show"],"核对结果")

    def test_real_srt_non_grid_times_and_unmarked_pauses_preserved(self):
        self.annotate()
        idx=inventory.scan(self.root)
        result=self.compile_and_check(idx,"srt")
        for beat,(a,b) in zip(result["concept"]["beats"],WINDOWS):
            first,last=beat["proof"]["source_s"]
            self.assertGreaterEqual(first,a/1000)
            self.assertLessEqual(last,b/1000)
            self.assertEqual(beat["proof"]["basis"],"creator")

    def test_silent_source_never_adds_audio(self):
        sp.run(["ffmpeg","-v","error","-nostdin","-y","-i",str(self.signal),
                "-map","0:v:0","-an","-c","copy",str(self.movie)],check=True)
        self.annotate()
        self.compile_and_check(inventory.scan(self.root),"srt",False)

    def test_explicit_evidence_permission_is_mandatory(self):
        with patch.object(inventory,"_root",side_effect=AssertionError("no source access")):
            for flag in (False,1,"yes"):
                result=autolesson.propose(self.root,{},"示例",verified_markers=flag)
                self.assertFalse(result["ready"])
                self.assertIsNone(result["brief"])
                self.assertIsNone(result["concept"])
                self.assertTrue(result["reasons"])

    def test_plain_or_wrong_name_is_not_evidence(self):
        self.annotate(["初始界面","点击入口","按下按钮","变化完成","成功验证"])
        self.assertFalse(self.propose()["ready"])
        self.annotate()
        self.srt.rename(self.root/"其他.srt")
        self.assertFalse(self.propose()["ready"])

    def test_out_of_order_missing_or_overlapping_steps_rejected(self):
        for labels,windows in ((STEPS[:4],WINDOWS),
                               ([STEPS[0],STEPS[2],STEPS[1],*STEPS[3:]],WINDOWS),
                               (STEPS,[(0,1300),*WINDOWS[1:]]),
                               (STEPS,[*WINDOWS[:-1],(4800,6400)])):
            self.annotate(labels,windows)
            data=self.propose()
            self.assertFalse(data["ready"])
            self.assertIsNone(data["brief"])

    def test_extra_action_change_pair_keeps_order(self):
        self.annotate(STEPS[:-1]+["[操作] 第二项操作","[变化] 第二处变化",STEPS[-1]],
                      [(i*800,(i+1)*800) for i in range(7)])
        data=self.propose()
        self.assertTrue(data["ready"],data["reasons"])
        self.assertEqual([part["role"] for part in data["concept"]["beats"]],
                         ["start","entry","operate","change","operate","change","verify"])

    def test_conflicting_evidence_ambiguous_recordings_and_stale_digest(self):
        self.annotate()
        idx=inventory.scan(self.root)
        self.srt.write_bytes(self.srt.read_bytes()+b"\n")
        self.assertFalse(self.propose(idx)["ready"])
        idx=inventory.scan(self.root)
        shutil.copyfile(self.chapters,self.movie)
        self.assertFalse(self.propose(idx)["ready"])
        self.assertFalse(self.propose()["ready"])  # Same names, conflicting marker times.
        shutil.copyfile(self.signal,self.root/"second.mp4")
        self.assertFalse(self.propose()["ready"])

    def test_excluded_sources_cannot_be_promoted(self):
        self.annotate()
        idx=inventory.scan(self.root)
        video=next(x for x in idx["assets"].values() if x["kind"]=="video")
        video["use"]="analysis_only"
        self.assertFalse(self.propose(idx)["ready"])


if __name__=="__main__":
    unittest.main()
