"""Synthetic tests: no creator media, reference files or project IDs."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import inventory
from components import pool_cli as cli, shotpool as pool


def fixture():
    item=dict(kind="video",sha256="a",usable=True,duration=12,decode_ranges=[[0,12]],cuts=[6])
    tags=[dict(role="food",span=[0,12],whole=False),dict(role="!",span=[4,5],whole=False)]
    return dict(assets={"one":item},marks={"a":tags},product=None)


class Pool(unittest.TestCase):
    def test_same_take_family_across_two_files(self):
        a=fixture()
        a["assets"]["two"]=dict(a["assets"]["one"],sha256="b")
        for sha in ("a","b"):
            a["marks"][sha]=[dict(role="food",span=[0,1],whole=False,family="take")]
        spec=dict(canvas=[1920,1080,24],slots=[["food",24]]*2)
        with self.assertRaises(ValueError):
            pool.allocate(a,spec,1)
        a["marks"]["b"][0]["family"]="other"
        rows=pool.allocate(a,spec,1)[0]
        self.assertEqual({r["family"] for r in rows},{"take","other"})

    def test_alternatives_avoid_pinned_render(self):
        with tempfile.TemporaryDirectory() as root,patch.object(pool,"ROOT",Path(root).resolve()):
            cli.put("indexes","demo",fixture())
            cli.put("patterns","one",dict(canvas=[1920,1080,24],slots=[["food",24]]))
            old=pool.visual_track([dict(sha="a",start=0,frames=24*10)],24)
            args=["plan","demo","one","--count","2","--against","p","v","--alternatives","4"]
            with patch("unified.edit_tracks",return_value={"video":old}),contextlib.redirect_stdout(io.StringIO()) as f:
                cli.cli(args)
            data=json.loads(f.getvalue())
            self.assertEqual(data["sequence_review"]["max_history_overlap"],0)
            self.assertEqual(data["metrics"]["max_overlap"],0)
            self.assertEqual(cli.load("plans",data["ticket"])["sequence_review"],data["sequence_review"])

    def test_ranges_and_bans(self):
        a=fixture()
        item=a["assets"]["one"]
        item["decode_ranges"]=[[0,4],[6,12]]
        item["cuts"]=[2,9]
        self.assertEqual(list(pool.shots(item,[[1,1.5],[8,10]])),[(0,1),(1.5,2),(2,4),(6,8),(10,12)])
        self.assertEqual(list(pool.subtract([0,4],[[0,2],[1,4]])),[])

    def test_ten_edits(self):
        a=fixture()
        pat=dict(canvas=[1920,1080,24],slots=[["food",24]])
        versions=pool.allocate(a,pat,10)
        self.assertEqual(versions,pool.allocate(a,pat,10))
        report=pool.metrics(versions,24)
        self.assertEqual(report["unique_windows"],10)
        self.assertEqual(report["pair_count"],45)
        self.assertEqual(report["mean_overlap"],0)
        self.assertTrue(all(v[0]["start"]!=4 for v in versions))

    def test_partial_overlap_and_reuse(self):
        a=dict(sha="a",start=0,frames=48)
        self.assertAlmostEqual(pool.metrics([[a],[dict(a,start=.5)]],24)["mean_overlap"],.75)
        spec=dict(canvas=[1920,1080,24],slots=[["food",24]]*4)
        for v in pool.allocate(fixture(),spec,10):
            self.assertEqual(len({e["start"] for e in v}),4)

    def test_avoid_prior_without_assuming_publication(self):
        spec=dict(canvas=[1920,1080,24],slots=[["food",24]])
        previous=pool.allocate(fixture(),spec,5)
        followup=pool.allocate(fixture(),spec,5,previous)
        self.assertEqual(pool.metrics(previous+followup,24)["mean_overlap"],0)

    def test_whole_or_stop(self):
        a=fixture()
        a["marks"]["a"].append(dict(role="act",span=[0,3.5],whole=True))
        spec=dict(canvas=[1920,1080,24],slots=[["act",None],["food",24]])
        row=pool.allocate(a,spec,1)[0]
        self.assertEqual(row[0]["frames"],84)
        self.assertGreaterEqual(row[1]["start"],5)
        a["marks"]["a"].append(dict(role="!",span=[2.25,2.75],whole=False))
        with self.assertRaises(ValueError):
            pool.allocate(a,spec,1)

    def test_no_crossing_or_repeated_source(self):
        a=fixture()
        a["assets"]["two"]=a["assets"]["one"].copy()
        with self.assertRaises(ValueError):
            pool.allocate(a,dict(canvas=[1920,1080,24],slots=[["food",6*24]]*2),1)
        self.assertEqual(pool.candidates(a,"food",7*24,24),[])

    def test_post_build_exclusion(self):
        a=fixture()
        row=dict(src="one",sha="a",role="food",whole=False,start=0,frames=24)
        record=dict(pool="demo",canvas=[1920,1080,24],versions=[[row]])
        project=dict(shot_pool=dict(id="demo",plan=cli.key(record)[:32],number=1,product=None),
                     canvas=record["canvas"],segments=[dict(frames=24,layers=[dict(src="one")])])
        with patch.object(cli,"load",side_effect=lambda kind,k:a if kind=="indexes" else record):
            cli.guard(project,a["assets"])
            a["marks"]["a"].append(dict(role="!",span=[.5,1.2],whole=False))
            with self.assertRaisesRegex(ValueError,"禁用"):
                cli.guard(project,a["assets"])

    def test_measured_once(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root).resolve()/"media"
            folder.mkdir()
            with patch.object(pool,"private",return_value=Path(root).resolve()/"memo"):
                Image.new("RGB",(32,32),"red").save(folder/"a.png")
                data=inventory.scan(folder,cached=True)
                self.assertEqual(data["measurement"]["measured"],1)
                (folder/"a.png").rename(folder/"b.png")
                shutil.copyfile(folder/"b.png",folder/"copy.png")
                Image.new("RGB",(32,32),"blue").save(folder/"c.png")
                with patch.object(inventory,"_image",wraps=inventory._image) as probe:
                    new=inventory.scan(folder,cached=True)
                    self.assertEqual(probe.call_count,1)
                self.assertEqual(new["measurement"]["cache_hits"],1)
                self.assertEqual(new["duplicate_files"],1)
                self.assertTrue(all(not x["confirmed"] for x in new["assets"].values()))
                self.assertNotIn("a.png",json.dumps(new))
                for f in (Path(root).resolve()/"memo").glob("*.json"):
                    f.write_text("bad")
                self.assertEqual(inventory.scan(folder,cached=True)["measurement"]["measured"],2)

    def test_private_pattern_and_undo(self):
        with tempfile.TemporaryDirectory() as root,patch.object(pool,"ROOT",Path(root).resolve()):
            def run(*args):
                out=io.StringIO()
                with contextlib.redirect_stdout(out):
                    cli.cli(args)
                return json.loads(out.getvalue())
            cli.put("indexes","demo",fixture())
            args=("lesson","demo","--scope","director","--method","only data",
                  "--evidence","fixture","--limit","do not run")
            run(*args)
            self.assertEqual(run(*args)["count"],1)
            summary=run("recall","demo","--role","food")
            self.assertFalse(summary["approved"])
            self.assertEqual(summary["total"],1)
            self.assertEqual(summary["notes_as_data_only"][0]["method"],"only data")
            run("pattern","test","--slot","food=1")
            token=run("mark","demo","one","--ban","--span","1","2")["mark"]
            plan=run("plan","demo","test","--count","3")
            self.assertFalse(plan["rendered"])
            self.assertEqual(plan["by_role"]["food"]["mean_overlap"],0)
            self.assertEqual(plan["duplicate_edits"],0)
            self.assertNotIn("confirmed",Path(plan["plan"]).read_text())
            run("mark","demo","one","--undo",token)
            with self.assertRaisesRegex(ValueError,"重新分配"):
                run("build","demo",plan["ticket"],"1","--project","none","--silent","--approved-sources")
            with self.assertRaises(ValueError):
                run("pattern","test","--slot","food=2")

    def test_full_scan_distinguishes_sparse_and_reuses_on_rename(self):
        import subprocess as sp
        with tempfile.TemporaryDirectory() as root,patch.object(pool,"private",return_value=Path(root).resolve()/"memo"):
            folder=Path(root).resolve()/"media"
            folder.mkdir()
            movie=folder/"a.mp4"
            sp.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=80x60:r=5:d=24",
                    "-f","lavfi","-i","color=white:s=80x60:r=5:d=2","-filter_complex",
                    "[0:v][1:v]concat=n=2:v=1:a=0","-c:v","libx264",str(movie)],check=True)
            one=inventory.scan(folder,cached=True)
            both=inventory.scan(folder,cached=True,full=True)
            self.assertEqual(both["measurement"]["cache_hits"],0)
            self.assertEqual(list(one["assets"]),list(both["assets"]))
            item=next(iter(both["assets"].values()))
            self.assertIn(24.,item["cuts"])
            self.assertEqual(list(pool.shots(item,[])),[(0,24),(24,26)])
            movie.rename(folder/"moved.mp4")
            with patch.object(inventory,"_av",side_effect=AssertionError):
                updated=inventory.scan(folder,cached=True,full=True)
            self.assertEqual(updated["measurement"]["cache_hits"],1)
            self.assertEqual(next(iter(updated["assets"].values()))["path"],"moved.mp4")
