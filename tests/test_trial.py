"""Synthetic M3 mechanics only; no human result, live project or paid call."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import trial as t


class TrialTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.clock = 1.
        mocktime = SimpleNamespace(time=lambda: self.clock+1000, monotonic=lambda: self.clock)
        if self._testMethodName != "test_real_media_excerpt":
            p = patch("delivery.verify")
            self.audit = p.start()
            self.addCleanup(p.stop)
        for target, value in (("ROOT", self.root), ("time", mocktime)):
            p = patch.object(t, target, value)
            p.start()
            self.addCleanup(p.stop)
        self.base = self.root / "projects" / "p1" / "versions" / "v1"
        self.base.mkdir(parents=True)
        self.movie = self.base / "movie.mp4"
        self.movie.write_bytes(b"synthetic")
        self.plan = dict(approved=True, unseen=True, reviewer="anonymous1", save_pct=20,
                         min_pairs=3, max_extra=1, unit="CNY", tolerance_frames=1, pairs=[])
        self.truth = dict(independent=True, annotator="anonymous2", issues={})
        self.result = dict(version="v1", canvas=[160,90,25], variant="design", frames=150, technical="decoded",
                           sha256=t.digest(self.movie), segments=[], streams=[
                               dict(codec_type="video", width=160, height=90,
                                    avg_frame_rate="25/1", nb_frames="150")])
        locks, segments = {}, []
        for i in range(6):
            name = "s"+str(i)
            locks[name] = t.key(name)
            segments.append(dict(id=name, frames=25, layers=[dict(src=name,kind="media")]))
            self.result["segments"].append(dict(id=name, frames=25, offset=i*25, source=t.key([name])))
            if i % 2 == 0:
                self.plan["pairs"].append(dict(topic="unpack", scope="short", difficulty="regular", samples=[]))
            self.plan["pairs"][-1]["samples"].append(dict(id=name, family=name, project="p1",
                                                        version="v1", segment=name))
            self.truth["issues"][name] = [dict(kind="cut", critical=i<2, frame=7)] if i<4 else []
        t.save(self.base/"sources.lock.json", locks)
        t.save(self.base/"project.json", dict(type="commerce", canvas=self.result["canvas"], segments=segments))
        self.timeline = dict(sections=[dict(id=s["id"], offset=s["offset"], frames=s["frames"],
            sources=[dict(id=s["id"], sha256=locks[s["id"]], source_s=[0, 1])])
            for s in self.result["segments"]])
        self.write_snapshot()
        if hasattr(self, "audit"):
            self.audit.return_value = dict(technical="pass", sound=False, sha256=self.result["sha256"])

    def write_snapshot(self):
        t.save(self.base/"timeline.json", self.timeline)
        self.result["sidecars"] = {name:t.digest(self.base/name) for name in
                                   ("timeline.json","sources.lock.json","project.json")}
        t.save(self.base/"result.json", self.result)

    def start(self):
        return t.start("study", self.plan, self.truth, confirm=True)

    @staticmethod
    def fake_preview(case, path):
        path.write_bytes(case["code"].encode())
        return t.digest(path)

    def run_case(self, i, missing=False, error=False, slower=False, no_times=False, reworks=0):
        view = t.next_case("study")
        code = view["case"]
        b = view["operator_only_hint_required"]
        findings = ([dict(kind="cut", frame=7)] if i < 4 else [])
        if error and b:
            findings = [] if i < 2 else [dict(kind="text",frame=8)]
        proof = dict(case=code, source="current_codex", verified_evidence=True, ref="e1",
                     evidence="conversation_frame", issues=[dict(x, note="测试疑点") for x in findings])
        if b:
            with self.assertRaises(ValueError):
                t.mark("study", code, "human", "begin")
            with self.assertRaises(ValueError):
                t.hint("study", dict(proof, source="other"))
            self.clock += 1
            self.assertFalse(t.hint("study", proof)["reviewed"])
        with self.assertRaises(ValueError):
            t.hint("study", proof)
        t.mark("study", code, "human", "begin")
        self.clock += 1
        t.mark("study", code, "verify", "begin")
        self.clock += 2
        t.mark("study", code, "verify", "end")
        self.clock += (2 if b else 7)
        t.mark("study", code, "human", "end")
        if b and slower:
            t.mark("study", code, "wait", "begin")
            self.clock += 6
            t.mark("study", code, "wait", "end")
        if reworks:
            # Record one round only, regardless of how many the reviewer declares.
            for kind in ("edit", "render", "recheck"):
                t.mark("study", code, kind, "begin")
                self.clock += 1
                t.mark("study", code, kind, "end")
        record = dict(case=code, human_confirmed=True, reviewer="anonymous1", issues=findings,
                      score=4, reworks=reworks, accepted=True, intervals_verified=not no_times)
        if not missing:
            record["receipt"] = dict(source="official_codex", verified=True, exclusive=True,
                                     trial="study",case=code,unit="CNY",amount=int(b),id="mock"+code)
        t.finish("study", record)
        return b

    def study(self, **kwargs):
        self.start()
        with patch.object(t, "_preview", self.fake_preview):
            self.assertEqual([self.run_case(i, **kwargs) for i in range(6)], [False,True,True,False,False,True])
        return t.report("study")["cohorts"][0]

    def test_disabled_cli_and_no_writes(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(t.cli(["status"]),0)
        self.assertEqual(json.loads(output.getvalue())["status"], "off")
        with self.assertRaises(ValueError):
            t.start("study", self.plan, self.truth)
        self.assertFalse(t._store().exists())

    def test_freeze_confirm_and_hide(self):
        (self.root/".local").mkdir()
        t.save(self.root/".local/plan.json", self.plan)
        t.save(self.root/".local/truth.json", self.truth)
        with redirect_stdout(StringIO()) as s:
            args = ["start","study","--plan",".local/plan.json","--truth",".local/truth.json"]
            self.assertEqual(t.cli(args),2)
            self.assertEqual(t.cli(args+["--confirm"]),0)
            self.assertEqual(t.cli(["status","study"]),0)
            self.assertEqual(t.cli(["report","study"]),0)
        self.assertNotIn("critical",s.getvalue())
        self.assertNotIn("anonymous",s.getvalue())
        with self.assertRaises(ValueError):
            t._input("../truth.json")
        frozen = t._store()/"study/frozen.json"
        t.save(frozen, dict(t.read(frozen),reviewer="modified"))
        with self.assertRaises(ValueError):
            t.report("study")

    def test_real_media_excerpt(self):
        # Real M2 rendering plus a wrong audio stream with a recomputed container digest.
        import pipeline as p
        folder = self.base.parent.parent
        source = folder/"source.mp4"
        subprocess.run(p.motion.FF+["-f","lavfi","-i","testsrc2=size=160x90:rate=25:duration=6",
                        "-f","lavfi","-i","sine=sample_rate=48000:duration=6","-c:v","libx264",
                        "-c:a","aac",str(source)], check=True)
        spec = dict(schema=1, title="synthetic", type="intro", canvas=[1920,1080,25],
                    accent="#ffcc44", audio=dict(src="take"),
                    assets={"take":dict(path=source.name,role="source",confirmed=True)},
                    segments=[dict(id="s"+str(i), frames=25, protect=True,
                               layers=[dict(kind="media",src="take",start=i)]) for i in range(6)])
        p.bind(folder, spec)
        with patch.object(p, "event"), redirect_stdout(StringIO()):
            p.render(folder, spec)
        base = next(f for f in (folder/"versions").iterdir() if f != self.base)
        for pair in self.plan["pairs"]:
            for ref in pair["samples"]:
                ref["version"] = base.name
        movie = base/"movie.mp4"
        good = movie.read_bytes()
        result = t.read(base/"result.json")
        bad = folder/"other.mp4"
        subprocess.run(p.motion.FF+["-i",str(movie),"-f","lavfi","-i",
                        "sine=frequency=980:sample_rate=48000:duration=6","-map","0:v","-map","1:a",
                        "-c:v","copy","-c:a","aac",str(bad)],check=True)
        bad.replace(movie)
        p.check(movie, spec["canvas"], 150, True)
        t.save(base/"result.json", dict(result, sha256=t.digest(movie)))
        with self.assertRaisesRegex(ValueError, "音频|混音"):
            self.start()
        self.assertFalse(t._store().exists())
        movie.write_bytes(good)
        t.save(base/"result.json", result)
        self.start()
        view = t.next_case("study")
        self.assertEqual(view, t.next_case("study"))
        self.assertNotIn("gold", str(view))
        path = Path(view["preview"])
        p.check(path, spec["canvas"],25,True)
        path.write_bytes(b"tamper")
        with self.assertRaises(ValueError):
            t.next_case("study")
        self.assertEqual(t.report("study")["status"], "stopped")

    def test_binding_and_overlap(self):
        locks = self.base / "sources.lock.json"
        old = t.read(locks)
        t.save(locks, dict(old,s2=old["s1"]))
        self.timeline["sections"][2]["sources"][0]["sha256"] = old["s1"]
        self.write_snapshot()
        with self.assertRaisesRegex(ValueError, "重"):
            self.start()
        t.save(locks, old)
        self.timeline["sections"][2]["sources"][0]["sha256"] = old["s2"]
        self.write_snapshot()
        self.start()
        self.movie.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            t.next_case("study")

    def test_missing_or_blocked_master_cannot_enter(self):
        broken = dict(self.result)
        broken.pop("technical")
        t.save(self.base/"result.json", broken)
        with self.assertRaises(ValueError):
            self.start()
        self.write_snapshot()
        self.audit.return_value["continuity"] = {"blocked": True}
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(t._store().exists())

    def test_technical_audit_once_and_timeline_seal(self):
        self.start()
        self.audit.assert_called_once_with(self.base.parent.parent, "v1")
        t.save(self.base/"timeline.json", dict(sections=[]))
        with self.assertRaises(ValueError):
            t.next_case("study")
        self.assertEqual(t.report("study")["status"], "stopped")
        self.write_snapshot()
        with self.assertRaises(ValueError):
            t.next_case("study")

    def test_clock_regression_seals_study(self):
        self.start()
        with patch.object(t, "_preview", self.fake_preview):
            code = t.next_case("study")["case"]
        self.clock += 2
        t.mark("study", code, "human", "begin")
        self.clock -= 1
        with self.assertRaisesRegex(ValueError, "停止"):
            t.mark("study", code, "human", "end")
        self.clock += 2
        with self.assertRaises(ValueError):
            t.next_case("study")
        report = t.report("study")
        self.assertEqual((report["status"], report["decision"]), ("stopped", "insufficient"))
        with self.assertRaises(ValueError):
            t.start("retry", dict(self.plan, reviewer="ANONYMOUS1"), self.truth, True)

    def test_blind_role_check_is_read_only_and_uses_only_plan_and_metadata(self):
        (self.root/".local").mkdir()
        t.save(self.root/".local/plan.json", self.plan)
        args = ["check-role","--plan",".local/plan.json","--annotator","labeler"]
        with patch.object(t, "digest", wraps=t.digest) as audit, redirect_stdout(StringIO()) as s:
            self.assertEqual(t.cli(args),0)
        self.assertEqual(json.loads(s.getvalue()), dict(role_check="pass", samples=6,
                                                        started=False, auto_review=False))
        self.assertEqual({c.args[0].name for c in audit.call_args_list},
                         {"project.json","sources.lock.json","timeline.json"})
        self.audit.assert_not_called()
        self.assertFalse(t._store().exists())
        with self.assertRaises(ValueError):
            t.check_role(self.plan,"ANONYMOUS1")
        with self.assertRaises(ValueError):
            t.check_role(dict(self.plan,approved=False),"anonymous3")
        self.movie.write_bytes(b"changed after preflight")
        with self.assertRaises(ValueError):
            self.start()  # role preflight does not relax enrollment
        self.assertFalse(t._store().exists())

    def test_running_reviewer_cannot_prelabel_future_samples(self):
        other = dict(self.plan, reviewer="anonymous3")
        truth = dict(self.truth, annotator="ANONYMOUS1")
        self.assertEqual(t.check_role(other,truth["annotator"])["role_check"],"pass")
        self.start()
        # Even the unexposed, last pair is reserved for the existing reviewer.
        with self.assertRaisesRegex(ValueError,"在审"):
            t.check_role(dict(other,pairs=other["pairs"][-1:]),truth["annotator"])
        with self.assertRaisesRegex(ValueError,"在审"):
            t.start("cross",other,truth,True)
        self.assertFalse((t._store()/"cross").exists())
        self.assertEqual(t.check_role(other,"anonymous4")["role_check"],"pass")
        # A different campaign without overlapping families, masters or sources is allowed.
        independent = dict(other,pairs=[dict(pair,samples=[dict(ref,family="new"+ref["id"])
            for ref in pair["samples"]]) for pair in other["pairs"]])
        def independent_sample(ref,*args,**kwargs):
            return dict(source=t.key(ref["family"]),project="new",segment=ref["id"],
                        sha256="new",offset=ref["id"],ranges=[])
        with patch.object(t,"_sample",independent_sample):
            self.assertEqual(t.check_role(independent,truth["annotator"])["role_check"],"pass")
        t.stop("study")
        self.assertEqual(t.check_role(other,truth["annotator"])["role_check"],"pass")
        self.assertEqual(t.start("cross",other,truth,True)["status"],"running")

    def test_previous_labeler_cannot_review_same_samples(self):
        with self.assertRaises(ValueError):
            t.start("invalid",dict(self.plan,reviewer="ANONYMOUS2"),self.truth,True)
        self.start()
        t.stop("study")  # the labeler saw all cases, the reviewer none
        with self.assertRaisesRegex(ValueError, "重复"):
            t.start("again",dict(self.plan,reviewer="ANONYMOUS2"),
                    dict(self.truth,annotator="anonymous3"),True)

    def test_no_repeat_after_stop(self):
        self.start()
        with patch.object(t, "_preview", self.fake_preview):
            t.next_case("study")
        t.stop("study")
        self.assertEqual(t.report("study")["decision"], "insufficient")
        with self.assertRaises(ValueError):
            t.start("retry", self.plan, self.truth, True)

    def test_require_precommit(self):
        for override in (dict(save_pct=0),dict(max_extra=-1),dict(min_pairs=2),dict(reviewer="anonymous2"),
                         dict(min_pairs=4),dict(unseen=False),dict(tolerance_frames=90)):
            with self.assertRaises(ValueError):
                t.start("study", dict(self.plan, **override), self.truth, True)
        with self.assertRaises(ValueError):
            t.start("study", self.plan, dict(self.truth, issues={k:[] for k in self.truth["issues"]}), True)

    def test_union_and_reworks(self):
        self.assertEqual(t._union([(0,6),(5,9),(3,4),(2,4)]),9)
        marks = [dict(t=stamp,kind=k,action=a) for stamp,k,a in [
            (0,"human","begin"),(1,"wait","begin"),(2,"human","end"),(4,"wait","end")]]
        timing = t._timing(dict(hint=None,marks=marks),6)
        self.assertEqual(timing, dict(elapsed_s=6,human_s=2,wait_s=3,unclassified_s=2,overlap_s=1))
        self.assertFalse(t._timed(dict(**timing,marks=marks,timing_confirmed=True,reworks=1)))
        with self.assertRaises(ValueError):
            t._timing(dict(hint=None,marks=marks[:-1]),6)

    def test_rework_intervals_must_cover_each_round_in_order(self):
        def measured(order, count):
            marks = [dict(kind=kind, action=action, t=i+j*.5)
                     for i,kind in enumerate(("human", *order))
                     for j,action in enumerate(("begin","end"))]
            trial = dict(hint=None, marks=marks, timing_confirmed=True, reworks=count)
            return t._timed(dict(trial, **t._timing(trial, len(order)+1)))
        cycle = ("edit", "render", "recheck")
        self.assertTrue(measured(cycle*2, 2))
        self.assertFalse(measured(cycle, 2))
        self.assertFalse(measured(cycle[::-1], 1))
        self.assertFalse(measured(cycle[::-1]+cycle, 2))
        self.assertTrue(measured(("edit","edit","wait","render","render","recheck","recheck"), 1))
        self.assertFalse(measured(cycle, 0))
        self.assertFalse(measured(cycle*2, 1))
        self.assertFalse(measured(cycle+("edit",), 1))
        self.assertFalse(measured(("edit","recheck")+cycle, 1))

    def test_human_findings_require_verification_even_without_hint(self):
        row = dict(marks=[dict(t=0,kind="human",action="begin"),dict(t=2,kind="human",action="end")],
                   hint=None, timing_confirmed=True, findings=[dict(kind="cut", frame=7)], reworks=0)
        row.update(t._timing(row,3))
        self.assertFalse(t._timed(row))
        self.assertFalse(t._timed(dict(row,hint=dict(issues=[],elapsed_s=0))))
        self.assertTrue(t._timed(dict(row,findings=[])))

    def test_old_summary_must_match_rework_count_and_raw_events(self):
        self.assertEqual(self.study(reworks=1)["decision"],"consider_optional")
        _,state = t._load("study")
        old = state["results"][1]
        for field in ("reworks","human_s","wait_s","overlap_s","unclassified_s"):
            with self.subTest(field=field):
                state["results"][1] = dict(old,**{field:0 if field=="reworks" else old[field]+.125})
                t._persist("study",state)  # a valid state seal is not timing evidence
                report = t.report("study")["cohorts"][0]
                self.assertEqual(report["decision"],"insufficient")
                self.assertIsNone(report["human_saved_pct"])
                self.assertIsNone(report["B"]["reworks"])
                self.assertIn("verified_intervals",report["missing"])
                self.assertEqual(report["B"]["declared_reworks"],2 if field=="reworks" else 3)

    def test_old_receipts_checked_again_at_report(self):
        self.study()
        _,state = t._load("study")
        receipt = state["results"][1]["receipt"]
        for bad in (dict(receipt,unit="USD"),state["results"][0]["receipt"]):
            state["results"][1]["receipt"] = bad
            t._persist("study",state)
            with self.assertRaisesRegex(ValueError,"实付"):
                t.report("study")

    def test_display_rounding_cannot_move_a_threshold(self):
        # Rounding 3.00021 and 2.400168 to four decimals before division
        # falsely turns exactly 20 percent into a failure.
        def row(seconds,amount):
            rec = dict(hint=None, marks=[dict(t=0,kind="human",action="begin"),
                dict(t=seconds,kind="human",action="end")], findings=[], reworks=0,
                accepted=True,score=4,timing_confirmed=True,receipt=dict(amount=amount))
            rec.update(t._timing(rec,2))
            return (dict(gold=[]),rec)
        pairs = {i:dict(A=row(1.00007,.1),B=row(.800056,.3)) for i in range(3)}
        limits = dict(tolerance_frames=1,save_pct=20,max_extra=.2)
        result = t._compare("short","commerce",pairs,limits)
        self.assertEqual(result["decision"],"consider_optional")
        self.assertAlmostEqual(result["human_saved_pct"],20)
        self.assertEqual(result["A"]["cost"],.3)
        self.assertEqual(result["max_pair_extra"],.2)
        pairs[2]["B"] = row(.800056,.3000000000001)
        result = t._compare("short","commerce",pairs,limits)
        self.assertEqual(result["decision"],"keep_manual")
        self.assertGreater(result["max_pair_extra"],.2)
        self.assertIn("extra_cost",result["failed"])

    def test_incomplete_reworks_cannot_support_time_saving(self):
        cohort = self.study(reworks=2)
        self.assertEqual(cohort["decision"], "insufficient")
        self.assertIsNone(cohort["human_saved_pct"])
        self.assertIsNone(cohort["B"]["verify_s"])
        self.assertIn("verified_intervals", cohort["missing"])

    def test_no_implicit_cost_and_no_double_charge(self):
        self.start()
        with patch.object(t, "_preview", self.fake_preview):
            self.run_case(0)
        frozen, _ = t._load("study")
        case = frozen["cases"][0]
        receipt = dict(source="official_codex",verified=True,exclusive=True,trial="study",case=case["code"],
                       unit="CNY",amount=1,id="mock"+case["code"])
        for obj in (receipt,dict(receipt,id="new",exclusive=False),dict(receipt,id="new",source="estimate")):
            with self.assertRaises(ValueError):
                t._receipt("study",case,"CNY",obj)

    def test_control_only(self):
        r = self.study()
        self.assertEqual(r["decision"],"consider_optional")
        self.assertEqual(r["human_saved_pct"],50)
        self.assertEqual(r["A"]["human_s"],30)
        self.assertEqual(r["B"]["wait_s"],3)
        self.assertEqual(r["B"]["verify_s"],6)
        self.assertEqual(r["B"]["human_s"],15)
        self.assertEqual(r["A"]["cost"],0)
        self.assertFalse(t.report("study")["auto_review"])

    def test_quality_floor(self):
        r = self.study(error=True)
        self.assertEqual(r["decision"],"keep_manual")
        self.assertEqual(r["B"]["critical_missed"],1)
        self.assertEqual(r["B"]["false_positives"],2)

    def test_no_gain_despite_faster_human(self):
        r = self.study(slower=True)
        self.assertEqual(r["decision"],"keep_manual")
        self.assertIn("delivery_slower",r["failed"])

    def test_missing_receipt(self):
        r = self.study(missing=True)
        self.assertEqual(r["decision"], "insufficient")
        self.assertIsNone(r["B"]["cost"])

    def test_missing_intervals(self):
        r = self.study(no_times=True)
        self.assertEqual(r["decision"], "insufficient")
        self.assertIsNone(r["A"]["human_s"])

    def test_matching_one_to_one(self):
        self.assertEqual(t._errors([dict(kind="cut",frame=7,critical=True)],
                                   [dict(kind="cut",frame=8)]*2,1),
                         dict(missed=0,critical_missed=0,false_positives=1))


if __name__ == "__main__":
    unittest.main()
