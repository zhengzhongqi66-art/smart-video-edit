"""Only synthetic media, in an isolated copy with no model settings or user data."""
from pathlib import Path
import subprocess as sp
import os

from pipeline import read, save, digest
from tests.test_batch import LocalBatch


class SkillRevision(LocalBatch):
    def initial(self, audio=True, sizes=(12,18,12)):
        self.pid = "synthetic"
        self.folder = self.app / "projects" / self.pid
        self.pictures(self.folder, ["a", "b", "c"])
        project = dict(type="intro", schema=1, title="合成样本", canvas=[1920,1080,30],
                       accent="#fceedd", assets={}, segments=[], audio=None)
        for sid, size in zip(("a","b","c"), sizes):
            project["assets"][sid] = dict(path=sid+".png", role="source", confirmed=True)
            layers = [dict(kind="media", src=sid, fit="contain"),
                      dict(kind="reveal", name="title_"+sid, text="标题" if sid!="b" else "中间文字",
                           box=[200,100,700,170], size=88, rise=3)]
            if sid=="b":
                layers.append(dict(kind="end", name="extra", text="备注", box=[240,500,400,115],
                                   at=[8,16], size=72, rise=2))
            project["segments"].append(dict(id=sid, label="镜头"+sid, frames=size, layers=layers,
                                            captions=[dict(at=[0,4], text="旁白"+sid)]))
        if audio:
            sp.run(["ffmpeg", "-v","error","-nostdin","-n","-f","lavfi","-i",
                    "sine=frequency=451:duration=2:sample_rate=48000", str(self.folder/"test.wav")], check=True)
            project["assets"]["voice"] = dict(path="test.wav", role="source", confirmed=True)
            project["audio"] = dict(src="voice", start=0)
        if audio=="bed":
            music = self.folder / "music.wav"
            sp.run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "lavfi", "-i",
                    "aevalsrc=0.1*sin(2*PI*(270*t+38*t*t)):s=48000:d=3", str(music)], check=True)
            project["audio"] = None
            project["assets"]["music"] = dict(path=music.name, role="source", confirmed=True, sha256=digest(music))
            project["audio_design"] = dict(mode="bed", src="music", dry_confirmed=True,
                                           approved_source_sha256=digest(music))
            cursor = 0
            for segment in project["segments"]:
                segment["sound"] = [dict(src="voice", track="voice", at=[0,segment["frames"]], start=cursor/30),
                                    dict(src="music", track="music", start=cursor/30, gain_db=-16)]
                cursor += segment["frames"]
        save(self.folder / "project.json", project)
        run = sp.run([os.environ["COMSPEC"], "/d", "/c", "director.cmd", "bind", self.pid],
                     env=self.env, cwd=self.app, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        run = sp.run([os.environ["COMSPEC"], "/d", "/c", "director.cmd", "render", self.pid],
                     env=self.env, cwd=self.app, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        base, = (self.folder / "versions").iterdir()
        self.version = base.name
        self.initial_hashes = {f:digest(f) for f in base.iterdir() if f.is_file()}
        self.change = ("skill","change",self.pid,self.version)
        self.preview = ("skill","preview-change")
        return base

    def attempts(self):
        return {f.name:digest(f) for f in (self.app/"usage"/self.pid).glob("*.json")}

    def test_difference_clock_uses_the_played_side_and_integer_frames(self):
        # 1/30 rounded to six decimals plus 2 seconds would land on the previous shot.
        self.initial(audio=False, sizes=(61, 18, 12))
        change = self.cmd(*self.change, "--find", "中间文字", "--replace", "第一次修改")
        result = self.cmd(*self.preview, change["change"], "--preview", "--diff")
        pair, = result["difference"]["report"]["comparisons"]
        old, new = pair["old"], pair["new"]
        self.assertEqual(new["version_frames"], [1,91])
        self.assertEqual(new["version_s"][0], 0.033333)
        self.assertNotEqual(old["clip_ref"], new["clip_ref"])
        locate = ("skill", "locate", self.pid)
        preflight = ("skill", "change", self.pid, new["version"])
        counts = self.attempts()
        args = ("--clip", new["clip_ref"], "--at", "2")
        for item, side in ((old,"old"),(new,"new")):
            hit = self.cmd(*locate, item["version"], "--clip", item["clip_ref"], "--at", "2")
            self.assertEqual(hit["position"]["segment"], "b")
            self.assertEqual(hit["position"]["segment_frame"], 0)
            self.assertEqual(hit["position"]["frame"], 61)
            self.assertEqual(hit["clip_clock"]["side"], side)
            self.assertEqual(hit["clip_clock"]["version_at"], "61/30")
            self.assertEqual(hit["clip_clock"]["clip_frame"], 60)
        # The same time on the full movie resolves to a different shot.
        full = self.cmd(*locate, new["version"], "--at", "2")
        self.assertEqual(full["position"]["segment"], "a")
        self.cmd(*locate, old["version"], *args, code=2)
        self.cmd(*preflight, "--clip", old["clip_ref"], "--at", "2", "--move=-8,0", code=2)
        self.cmd(*preflight, "--clip", new["clip_ref"], "--find", "标题", "--move=-8,0", code=2)
        for stamp in ("-0.001", "3", "1/0"):
            self.cmd(*locate, new["version"], "--clip", new["clip_ref"], "--at", stamp, code=2)
        for stamp, segment, region in (("1.99","a","before"), ("2.6","c","after")):
            context = self.cmd(*preflight, "--clip", new["clip_ref"], "--at", stamp, "--move=-8,0", code=2)
            self.assertEqual(context["position"]["segment"], segment)
            self.assertEqual(context["clip_clock"]["region"], region)
            self.assertTrue(context["needs_clarification"])
            self.assertNotIn("change", context)
        follow = self.cmd(*preflight, *args, "--move=-8,0", "--feedback", "改动处的字左移")
        same = self.cmd(*preflight, "--at", "61/30", "--move=-8,0")
        self.assertEqual(same["preview_key"], follow["preview_key"])
        self.assertEqual(follow["impact"]["changes"][0]["layer"], "title_b")
        self.assertEqual(counts, self.attempts())
        done = self.cmd(*self.preview, follow["change"], "--preview")
        self.assertEqual(done["parent"], new["version"])
        events = read(self.folder/"review/events.json")["events"]
        self.assertEqual(events[0]["version"], new["version"])
        self.assertEqual(events[0]["position"]["version_frames"], [61,62])
        self.assertEqual(events[0]["position"]["segment_frames"], [0,1])
        self.assertFalse(done["creator_approved"])
        self.assertEqual(done["redrawn"], ["b"])
        self.assertFalse(self.cmd(*self.preview, same["change"], "--preview")["rendered_now"])

    def test_changed_excerpt_or_receipt_cannot_drive_followup(self):
        self.initial(audio=False)
        change = self.cmd(*self.change, "--find", "中间文字", "--replace", "第一次修改")
        result = self.cmd(*self.preview, change["change"], "--preview", "--diff")
        new = result["difference"]["report"]["comparisons"][0]["new"]
        base = (self.pid, new["version"], "--clip", new["clip_ref"], "--at", ".4")
        request = self.cmd("skill","change", *base, "--move=8,0")
        count = self.attempts()
        path = Path(new["movie"])
        report = path.parent / "comparison.json"
        saved = read(report)
        fake = read(report)
        fake["comparisons"][0]["new"]["context_frames"][0] += 1
        save(report, fake)
        self.cmd("skill","locate", *base, code=2)
        self.cmd(*self.preview, request["change"], "--preview", code=2)
        save(report, saved)
        path.write_bytes(b"altered")
        self.cmd("skill","locate", *base, code=2)
        self.cmd("skill","change", *base, "--move=8,0", code=2)
        self.cmd(*self.preview, request["change"], "--preview", code=2)
        self.assertEqual(count, self.attempts())
        self.assertFalse((self.folder / "review/events.json").exists())

    def test_pending_note_can_drive_next_edit_after_another_shot_moves(self):
        self.initial(audio=False)
        note = self.cmd("review","note",self.pid,self.version,"--at","0.5","--message","标题改短")
        issue = note["issue"]
        self.assertEqual(note["frame"], 15)
        extend = self.cmd(*self.change, "--at", "0.1", "--delta", "+12")
        shifted = self.cmd(*self.preview,extend["change"],"--preview")
        current = ("skill","change",self.pid,shifted["version"])
        pending, = shifted["open_feedback"]["b"]["issues"]
        self.assertEqual(pending["issue"], issue)
        self.assertEqual(pending["position"]["frame"], 27)
        self.assertEqual(pending["position"]["segment_frame"], 3)
        self.cmd("review","confirm",self.pid,shifted["version"],"--all","--creator-confirmed",
                 "--evidence","synthetic",code=2)
        self.cmd(*current,"--issue",issue,"--replace","短标题","--feedback","又记一次",code=2)
        self.cmd(*current,"--issue","other","--replace","短标题",code=2)
        proposal = self.cmd(*current,"--issue",issue,"--replace","短标题")
        self.assertEqual(proposal["position"]["frame"],27)
        done = self.cmd(*self.preview,proposal["change"],"--preview")
        self.assertEqual(done["redrawn"], ["b"])
        self.assertEqual(done["issue"],issue)
        linked, = done["open_feedback"]["b"]["issues"]
        self.assertEqual(linked["status"],"modified_not_confirmed")
        self.assertEqual(linked["issue"],issue)
        self.assertFalse(done["creator_approved"])
        count = self.attempts()
        again = self.cmd(*self.preview,proposal["change"],"--preview")
        self.assertFalse(again["rendered_now"])
        self.cmd("skill","change",self.pid,done["version"],"--issue",issue,"--move=8,0",code=2)
        self.assertEqual([e["action"] for e in read(self.folder/"review/events.json")["events"]],
                         ["note","fixed"])
        self.assertEqual(count,self.attempts())

    def test_resolved_note_stops_preflight_before_render(self):
        self.initial(audio=False)
        note = self.cmd("review","note",self.pid,self.version,"--at","0.5","--message","右移")
        proposal = self.cmd(*self.change, "--issue", note["issue"], "--move=8,0")
        self.cmd("review","confirm",self.pid,self.version,"--segment","b","--creator-confirmed",
                 "--evidence","synthetic","--accept-as-is")
        count = self.attempts()
        self.cmd(*self.preview,proposal["change"],"--preview",code=2)
        self.assertEqual(count,self.attempts())
        self.assertEqual([e["action"] for e in read(self.folder/"review/events.json")["events"]],
                         ["note","confirm"])

    def test_exact_parent_branch_reuses_voice_without_touching_unsaved_draft(self):
        base = self.initial()
        # Explicit synthetic input, not an actual review.
        self.cmd("review","confirm",self.pid,self.version,"--all","--creator-confirmed","--evidence","fixture")
        active = self.folder / "project.json"
        work = read(active)
        work["title"] = "本机另存中的内容"
        save(active, work)
        files = {p:digest(p) for p in (active, self.folder/"sources.lock.json", self.folder/"review/events.json")}
        counts = self.attempts()
        args = (*self.change, "--find", "中间文字", "--replace", "修订标题", "--feedback", "改中间的标题")
        plan = self.cmd(*args)
        self.assertEqual(plan["position"]["segment"], "b")
        self.assertEqual(plan["affected_parent_s"], [.4,1.0])
        self.assertEqual([i["cached"] for i in plan["impact"]["timeline"]], [True,False,True])
        self.assertEqual(plan["impact"]["audio"], "reuse")
        self.assertEqual(self.attempts(), counts)
        self.assertEqual(files, {f:digest(f) for f in files})
        ref = plan["change"]
        result = self.cmd(*self.preview,ref,"--preview","--diff")
        self.assertEqual(result["redrawn"], ["b"])
        self.assertEqual(result["reused"], ["a","c"])
        self.assertTrue(result["audio_reused"])
        self.assertFalse(result["creator_approved"])
        self.assertEqual(result["needs_review"], ["b"])
        self.assertEqual(result["preview"]["usage_detail"]["status"], "measured")
        self.assertIsNone(result["new_render_usage"]["actual_cost"])
        self.assertTrue(result["issue"])
        self.assertEqual(len(self.attempts()), len(counts)+1)
        self.assertEqual(digest(active), files[active])
        self.assertEqual(work, read(active))
        self.assertFalse((self.folder / "history").exists())
        self.assertEqual({f:digest(f) for f in self.initial_hashes}, self.initial_hashes)
        revised = read(Path(result["preview"]["movie"]).parent/"project.json")
        self.assertEqual(revised["segments"][1]["layers"][1]["text"], "修订标题")
        self.assertNotEqual(revised["title"], work["title"])
        self.assertEqual(revised["parent"], base.name)
        pair, = result["difference"]["report"]["comparisons"]
        self.assertEqual(pair["segment"], "b")
        for side in ("old","new"):
            clip = pair[side]
            self.assertEqual(clip["context_frames"], [12,12])
            self.assertEqual(clip["changed_global_s"], [.4,1.0])
            self.assertEqual(digest(Path(clip["movie"])),clip["sha256"])
        events = read(self.folder/"review/events.json")["events"]
        self.assertEqual([e["action"] for e in events],["confirm","note","fixed"])
        attempts = self.attempts()
        # Simulate interruption between writing the complete cut and recording the skill's receipt.
        state = self.app/".local/skill/changes"/plan["preview_key"]
        (state/"completed.json").rename(state/"before-interruption.json")
        again = self.cmd(*self.preview,ref,"--preview","--diff")
        self.assertFalse(again["rendered_now"])
        self.assertEqual(again["version"], result["version"])
        self.assertTrue(again["difference"]["reused"])
        self.assertIsNone(again["new_render_usage"])
        equivalent = self.cmd(*self.change, "--at", "0.5", "--replace", "修订标题")
        self.assertNotEqual(equivalent["change"], ref)
        self.assertEqual(equivalent["preview_key"], plan["preview_key"])
        by_time = self.cmd(*self.preview, equivalent["change"], "--preview", "--diff")
        self.assertEqual(by_time["version"], result["version"])
        self.assertTrue(by_time["difference"]["reused"])
        self.assertFalse(by_time["rendered_now"])
        self.assertEqual(self.attempts(), attempts)
        self.assertEqual(read(self.folder/"review/events.json")["events"], events)
        self.assertFalse((self.folder / "exports").exists())
        self.assertFalse((self.app / ".local/trials").exists())

    def test_shifted_music_is_in_the_diff_even_with_reused_picture(self):
        self.initial(audio="bed")
        request = self.cmd(*self.change, "--at", "0.6", "--delta", "+12")
        music = request["impact"]["music_edits"]
        self.assertEqual([r["segment"] for r in music], ["b","c"])
        self.assertEqual(music[1]["after_samples"][0]-music[1]["before_samples"][0], 19200)
        result = self.cmd(*self.preview, request["change"], "--preview", "--diff")
        self.assertEqual(result["reused"], ["a","c"])
        self.assertEqual(result["redrawn"], ["b"])
        self.assertFalse(result["audio_reused"])
        changes = result["difference"]["report"]["comparisons"]
        self.assertTrue({"b","c"} <= {r["segment"] for r in changes})
        again = self.cmd(*self.preview, request["change"], "--preview", "--diff")
        self.assertEqual(again["difference"]["report"]["comparisons"],changes)
        self.assertTrue(again["difference"]["reused"])
        self.assertFalse(again["rendered_now"])

    def test_content_ambiguity_and_wrong_layer_never_start_render(self):
        self.initial()
        counts = self.attempts()
        match = self.cmd(*self.change,"--find","标题","--replace","新标题",code=2)
        self.assertTrue(match["needs_clarification"])
        choices = match["candidates"]
        self.assertEqual([c["segment"] for c in choices], ["a","c"])
        self.cmd(*self.change,"--find","备注","--choice",choices[0]["choice"],"--replace","另一行",code=2)
        selected = self.cmd(*self.change,"--find","标题","--choice",choices[1]["choice"],"--move=-10,0")
        self.assertEqual(selected["impact"]["changes"][0]["layer"], "title_c")
        layers = self.cmd(*self.change,"--at","0.8","--replace","新标题",code=2)
        self.assertEqual({l["name"] for l in layers["layers"]},{"title_b","extra"})
        # Searching for a subtitle alone is not consent to replace unrelated on-screen copy.
        mismatch = self.cmd(*self.change, "--find", "旁白a", "--replace", "新标题", code=2)
        self.assertTrue(mismatch["needs_clarification"])
        self.assertNotIn("change", mismatch)
        self.cmd(*self.change,"--at","0.5","--layer","extra","--move=-10,0",code=2)
        self.cmd(*self.change,"--at","0.5","--layer","title_a","--replace","错位",code=2)
        self.cmd(*self.change,"--at","0.5","--replace","中间文字",code=2)
        self.cmd(*self.change,"--at","0.5","--delta","+12",code=2)
        folder = self.app / ".local/skill/changes" / selected["change"]
        req = read(folder / "request.json")
        req["segment"] = "a"
        save(folder / "request.json", req)
        self.cmd(*self.preview,selected["change"],"--preview",code=2)
        self.assertEqual(self.attempts(), counts)
        self.assertFalse((self.folder / "review").exists())

    def test_duration_retimes_captions_and_preserves_previous_branch(self):
        self.initial(audio=False)
        p1 = self.cmd(*self.change,"--at","0.1","--replace","保留开场")
        v1 = self.cmd(*self.preview,p1["change"],"--preview")
        p2 = self.cmd("skill","change",self.pid,v1["version"],"--at","0.55","--delta","+12")
        self.assertEqual(p2["impact"]["timeline"][2]["shifted"], 12)
        v2 = self.cmd(*self.preview,p2["change"],"--preview")
        self.assertEqual(v2["redrawn"],["b"])
        target = Path(v2["preview"]["movie"]).parent
        self.assertEqual(read(target/"project.json")["segments"][0]["layers"][1]["text"], "保留开场")
        self.assertEqual(read(target/"timeline.json")["sections"][2]["offset"], 42)
        self.assertIn("00:00:01,400", (target/"captions.srt").read_text("utf-8-sig"))
        p3 = self.cmd("skill","change",self.pid,v2["version"],"--at","0.1","--move=4,0")
        active = self.folder/"project.json"
        draft = read(active)
        draft["assets"]["a"]["confirmed"] = False
        save(active,draft)
        counts = self.attempts()
        self.cmd(*self.preview,p3["change"],"--preview",code=2)
        self.assertEqual(counts,self.attempts())
