"""Synthetic local review fixtures: no real footage, decisions or project records."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from editclock import write_timeline
import review as r


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "projects" / "demo"
        p = patch.object(r,"ROOT",self.root)
        p.start()
        self.addCleanup(p.stop)
        self.v1 = self.make("v1")

    def make(self, version, parent=None, change="", only=None, duration=25, actual=False, caption="产品细节"):
        folder = self.folder / "versions" / version
        folder.mkdir(parents=True)
        canvas = [160,90,25]
        rows, segments, summary = [], [], []
        start = 0
        for sid, frames in [("a",75),("b",duration),("c",75)]:
            part = dict(id=sid, label="镜头"+sid, frames=frames, layers=[dict(text="新价格" if sid==change else sid)],
                        markers=[dict(label="倒入杯中",frame=8)] if sid!="b" else [],
                        captions=[dict(text=caption,at=[3,9])] if sid=="b" else [])
            segments.append(part)
            if only is None or only==sid:
                rows.append(dict(seg=part, offset=start))
                summary.append(dict(id=sid, offset=start-rows[0]["offset"], frames=frames,
                                    source=r.key([sid,part["layers"]])))
            start += frames
        movie = folder / "movie.mp4"
        frames = sum(s["frames"] for s in summary)
        if actual:
            color = "blue" if change else "green"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
                            f"color=c={color}:s=160x90:r=25:d={frames/25}",
                            "-f","lavfi","-i",f"sine=frequency=200:sample_rate=48000:duration={frames/25}",
                            "-c:v","libx264","-bf","0","-c:a","aac",str(movie)],check=True)
            streams = r.check(movie,canvas,frames,True)
        else:
            movie.write_bytes(b"fixture "+version.encode())
            streams = [dict(codec_type="video")]
        r.save(folder/"project.json",dict(segments=segments,parent=parent,canvas=canvas))
        r.save(folder/"sources.lock.json",{})
        hashes = write_timeline(folder,rows,canvas,{})
        r.save(folder/"result.json",dict(version=version,parent=parent,only=only,sha256=r.digest(movie),
                                         frames=frames,canvas=canvas,segments=summary,sidecars=hashes,
                                         streams=streams,global_offset=rows[0]["offset"],technical="decoded"))
        return folder

    def fake_confirm(self, v="v1", sid=None, **kwargs):
        return r.confirm(self.folder,v,segment=sid,all_segments=sid is None,
                         evidence="synthetic", creator_confirmed=True,**kwargs)

    def test_query_exact_frame_or_range(self):
        p = r.find(self.folder,"v1",at="3.12",end="3.36")["candidates"][0]
        self.assertEqual(p["segment"],"b")
        self.assertEqual(p["segment_frames"],[3,9])
        self.assertEqual(p["global_frame"],78)
        self.assertEqual(r.find(self.folder,"v1",text="产品")["candidates"][0]["segment_frames"],[3,9])
        self.assertEqual(r.find(self.folder,"v1",at="4")["candidates"][0]["segment"],"c")
        with self.assertRaises(ValueError):
            r.find(self.folder,"v1",at="7")
        with self.assertRaises(ValueError):
            r.note(self.folder,"v1","edit",at="3.84",end="4.4")

    def test_ambiguity_no_mutation(self):
        data = r.note(self.folder,"v1","edit",text="倒入杯中")
        self.assertEqual([s["global_frame"] for s in data["candidates"]],[8,108])
        self.assertFalse(data["recorded"])
        self.assertTrue(r.note(self.folder,"v1","edit",text="missing")["needs_clarification"])
        self.assertFalse((self.folder/"review").exists())

    def test_content_choice_bound_to_version(self):
        option = r.find(self.folder,"v1",text="倒入")["candidates"][1]
        self.make("v2","v1","a")
        with self.assertRaises(ValueError):
            r.note(self.folder,"v2","edit",text="倒入",choice=option["choice"])
        note = r.note(self.folder,"v1","edit",text="倒入",choice=option["choice"])
        self.assertEqual(note["segment"], "c")
        self.assertEqual(note["segment_frames"], [8,9])

    def test_changed_mix_without_changed_video(self):
        v2 = self.make("v2","v1")
        for i, folder in enumerate((self.v1,v2)):
            name = "mix-"+str(i)*32
            path = self.folder/"cache"/name/"mix.wav"
            path.parent.mkdir(parents=True)
            with wave.open(str(path),"wb") as wav:
                wav.setparams((2,4,48000,7*48000,"NONE","not compressed"))
                wav.writeframes(bytes(3*48000*8)+bytes([i])*48000*8+bytes(3*48000*8))
            result = r.read(folder/"result.json")
            result["stems"] = dict(folder=name,sha={"mix.wav":r.digest(path)})
            r.save(folder/"result.json",result)
        self.fake_confirm()
        self.assertEqual(r.status(self.folder,"v2")["needs_review"],["b"])

    def test_confirmation_requires_authorization(self):
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")
        with self.assertRaises(ValueError):
            r.confirm(self.folder,"v1",all_segments=True,evidence="example")
        with self.assertRaises(ValueError):
            r.confirm(self.folder,"v1",all_segments=True,creator_confirmed=True)
        self.fake_confirm(sid="a")
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")
        self.fake_confirm()
        self.assertTrue(r.require_approved(self.folder,"v1")["creator_approved"])
        r.note(self.folder,"v1","retitle",text="产品细节")
        with self.assertRaises(ValueError):
            self.fake_confirm()
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")
        self.assertTrue(self.fake_confirm(accept_as_is=True)["creator_approved"])

    def test_human_decision_retained_except_modified(self):
        self.fake_confirm()
        issue = r.note(self.folder,"v1","retitle",at="3.08")["issue"]
        self.make("v2","v1","b")
        data = r.status(self.folder,"v2")
        self.assertEqual(data["needs_review"],["b"])
        self.assertEqual(data["sections"]["a"]["status"],"confirmed_unchanged")
        self.assertEqual(data["sections"]["b"]["issues"],[])
        r.fixed(self.folder,"v1","v2",issue)
        self.assertEqual(r.status(self.folder,"v1")["sections"]["b"]["issues"][0]["fixed_in"],["v2"])
        self.assertEqual(r.status(self.folder,"v2")["sections"]["b"]["status"],"modified_not_confirmed")
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v2")
        self.fake_confirm("v2","b")
        self.assertTrue(r.require_approved(self.folder,"v2")["creator_approved"])
        self.make("v3","v2","b",duration=35)
        self.assertEqual(r.status(self.folder,"v3")["needs_review"],["b"])
        self.assertEqual(r.find(self.folder,"v3",at="4.4")["candidates"][0]["segment"],"c")
        with self.assertRaises(ValueError):
            r.fixed(self.folder,"v1","v3",issue)
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")

    def test_caption_changed_without_video_change(self):
        self.fake_confirm()
        self.make("v2","v1",caption="展示另一面")
        self.assertEqual(r.status(self.folder,"v2")["needs_review"],["b"])

    def test_wrong_target_refused(self):
        issue = r.note(self.folder,"v1","edit",at=1)["issue"]
        self.make("v2","v1","b")
        with self.assertRaises(ValueError):
            r.fixed(self.folder,"v1","v2",issue)
        with self.assertRaises(ValueError):
            r.diff(self.folder,"v1","v2","a")

    def test_local_preview_scope(self):
        self.make("part","v1","b",only="b")
        item = r.find(self.folder,"part",at=".12")["candidates"][0]
        self.assertEqual((item["frame"],item["global_frame"]),(3,78))
        self.fake_confirm("part")
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"part")

    def test_integrity(self):
        with self.assertRaises(ValueError):
            r.status(self.folder,"../v1")
        self.fake_confirm()
        (self.v1/"movie.mp4").write_bytes(b"altered")
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")
        (self.v1/"movie.mp4").write_bytes(b"fixture v1")
        (self.v1/"timeline.json").write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")

    def test_log_digest(self):
        self.fake_confirm()
        path = self.folder/"review/events.json"
        data = r.read(path)
        data["events"][0]["evidence"]="other"
        r.save(path,data)
        with self.assertRaises(ValueError):
            r.require_approved(self.folder,"v1")

    def test_cli(self):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(r.cli(["find","demo","v1","--text","产品"]),0)
        self.assertFalse(json.loads(out.getvalue())["needs_clarification"])
        with redirect_stdout(StringIO()):
            self.assertEqual(r.cli(["confirm","demo","v1","--all"]),2)
        self.assertFalse((self.folder/"review").exists())

    def test_real_ffmpeg_pairs(self):
        old = self.make("first",actual=True)
        self.make("second","first","b",duration=35,actual=True)
        original = r.digest(old/"movie.mp4")
        pair = r.diff(self.folder,"first","second")["comparisons"][0]
        for name, frames in (("old",125),("new",135)):
            item = pair[name]
            self.assertEqual(item["context_frames"],[50,50])
            self.assertEqual(item["changed_local_s"][0],2)
            self.assertEqual(item["changed_global_s"][0],3)
            self.assertEqual(item["global_s"][0],1)
            r.check(Path(item["movie"]),[160,90,25],frames,True)
        self.assertEqual(original,r.digest(old/"movie.mp4"))

    def test_clipped_context_at_boundary(self):
        self.make("first",actual=True)
        self.make("second","first","a",actual=True)
        pair = r.diff(self.folder,"first","second","a")["comparisons"][0]
        self.assertEqual(pair["new"]["context_frames"],[0,50])
        self.assertEqual(pair["new"]["version_frames"],[0,125])


if __name__=="__main__":
    unittest.main()
