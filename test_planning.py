"""Planning is evaluated before any render, not reconstructed from a finished video."""
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import planning as pg
import pipeline as p


class PlanTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        mock=patch.object(p,"ROOT",self.home)
        mock.start()
        self.addCleanup(mock.stop)
        self.b=pg.outline("tutorial","能保存修改后的主题")
        self.b.update(audience="第一次编辑外观的用户",approach="从同一个文件的修改到重新打开",
                      prerequisites="已经打开测试文件",fallback="未变化时先检查是否选对了文件",sound="保留提示音")
        for i,beat in enumerate(self.b["beats"]):
            beat.update(why="确认状态 "+str(i),show="状态 "+str(i),say="观察变化",
                proof=dict(sha256="e"*64,source_s=[1+i,2+i],observation="测试标记",basis="observed"))
        self.project=dict(type="tutorial",canvas=[1920,1080,30])
        self.rows=[dict(offset=0,seg=dict(id="a",frames=150,layers=[dict(kind="media",src="media",start=1)]))]
        self.assets=dict(media=dict(sha256="e"*64,duration=10))

    def test_goal_is_not_a_plan_or_permission(self):
        for kind in p.TYPES:
            with self.subTest(kind=kind),contextlib.redirect_stdout(io.StringIO()) as output:
                pg.cli(["test","--type",kind,"--goal","测试任务"])
                info=json.loads(output.getvalue())
                self.assertTrue(Path(info["document"]).is_file())
                self.assertEqual(info["stage"],"need_evidence")
                self.assertIsNone(info["pitch"])
                self.assertFalse((self.home/"projects").exists())
                self.assertFalse((self.home/"usage").exists())

    def test_incomplete_or_wrong_order_stays_at_pitch(self):
        for op in ("order","missing","claim","observation","placeholder","type","negative","end"):
            b=deepcopy(self.b)
            beats=b["beats"]
            if op=="order":beats[1],beats[2]=beats[2],beats[1]
            if op=="missing":beats.pop(1)
            if op=="claim":beats[2]["proof"]["basis"]="filename"
            if op=="observation":beats[1]["proof"]["observation"]=""
            if op=="placeholder":b["fallback"]="待补"
            if op=="type":beats[1]["proof"]["source_s"]=["1",3]
            if op=="negative":beats[1]["proof"]["source_s"]=[-1,2]
            if op=="end":beats.append(beats[0])
            with self.subTest(op=op):
                self.assertIsNone(pg.freeze("test",b)["pitch"])

    def test_evidence_bound_to_id_bytes_and_source_windows(self):
        info=pg.freeze("test",self.b)
        self.assertTrue(info["pitch"])
        record=pg.load("test",info["pitch"],"tutorial")
        windows=pg.bind_windows(self.project,self.rows,self.assets,record)
        self.assertEqual(windows[-1]["frames"],[120,150])
        with self.assertRaises(ValueError):pg.load("different",info["pitch"],"tutorial")
        with self.assertRaises(ValueError):pg.load("test",info["pitch"],"intro")
        path=Path(info["document"]).with_name("pitch.json")
        record["brief"]["goal"]="修改任务"
        p.save(path,record)
        with self.assertRaises(ValueError):pg.load("test",info["pitch"],"tutorial")

    def test_partial_fragments_and_substitutions_not_accepted(self):
        rec=pg.load("test",pg.freeze("test",self.b)["pitch"],"tutorial")
        for change in ("crop_time","still","short","swap","decoration","speed","blur","order"):
            rows=deepcopy(self.rows);asset=deepcopy(self.assets);r=deepcopy(rec)
            layer=rows[0]["seg"]["layers"][0]
            if change=="crop_time":layer["start"]=1.1
            if change=="still":layer["still"]=1
            if change=="short":rows[0]["seg"]["frames"]-=1
            if change=="swap":asset["media"]["sha256"]="a"*64
            if change=="decoration":layer["decor"]=True
            if change=="speed":layer["speed"]=1.02
            if change=="blur":layer["blur"]=True
            if change=="order":r["brief"]["beats"][-1]["proof"]["source_s"]=[1,2]
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,"策划第"):
                pg.bind_windows(self.project,rows,asset,r)

    def test_bind_from_inventory_cannot_turn_ref_into_demo(self):
        asset=dict(path="recording.mp4",status="sampled",usable=True,kind="video",duration=7,sha256="e"*64)
        index=dict(schema="source-inventory/v1",assets={"take":asset})
        b=deepcopy(self.b)
        for beat in b["beats"]:
            beat["proof"].pop("sha256")
            beat["proof"]["asset"]="take"
        self.assertEqual(pg.resolve_inventory(b,index),self.b)
        for change in (dict(duration=2),dict(usable=False),dict(kind="image"),dict(path="参考/x.mp4")):
            d=deepcopy(index)
            d["assets"]["take"].update(change)
            with self.assertRaises(ValueError):pg.resolve_inventory(b,d)

    def test_snapshot_rechecked_for_later_edit(self):
        token=pg.freeze("test",self.b)["pitch"]
        folder=self.home/"test"
        with patch.object(p,"plan",return_value=(self.rows,None,self.assets,150)):
            pg.prepare(folder,self.project,token)
            pg.check_snapshot(self.project)
            self.rows[0]["seg"]["frames"]-=1
            with self.assertRaisesRegex(ValueError,"被截短"):pg.prepare(folder,self.project)
        self.project["story_plan"]["record"]["brief"]["beats"].pop()
        with self.assertRaises(ValueError):pg.check_snapshot(self.project)
