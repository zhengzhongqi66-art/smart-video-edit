"""A08/A14: one private, disposable director runtime and a synthetic two-second project.

The normal driver, meter, render, review, export and ledger paths are used.
Faults are injected only into the isolated test processes. The cancellation
checkpoint is *between* encoders: interrupt the meter, never signal a PID list.
"""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
PID = "syntheticA08"
FILES = ("src/director.py", "src/pipeline.py", "src/smoothness.py", "src/motion.py", "src/meter.py", "src/ledger.py",
         "src/editclock.py", "src/review.py", "src/delivery.py", "src/receipt.py", "src/syncmix.py", "src/soundtrack.py",
         "components/bridge.py", "components/numeric.cjs", "components/canvas.py", "tests/test_resilience.py")


def _json(path):
    return json.loads(path.read_text(encoding="utf8"))


def _write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False),encoding="utf8")


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def _snapshot(folder):
    return {p.relative_to(folder):_hash(p) for p in folder.rglob("*") if p.is_file()}


def _fault_driver(fault):
    """Run a local copy of director.py, injecting one bounded fault into its own worker."""
    if not (ROOT/".a08-temporary-runtime").is_file() or fault not in ("cancel","disk","font"):
        raise RuntimeError("Isolated test runtime required")
    sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
    import meter
    import pipeline

    del sys.argv[1:3]
    driver = str(ROOT/"src/director.py")
    ready = ROOT/"worker-ready.json"
    if sys.argv[1:]==["render",PID]:
        # Only replace the worker launcher. The actual meter owns its Popen handle,
        # writes the real event log and handles the interrupt and process termination.
        measure = meter.measure
        def with_fault(project,argv,cwd,receipt=None):
            if argv[4:] != [driver,"_run",PID] or project!=PID or cwd!=ROOT/"projects"/PID:
                raise RuntimeError("Unexpected worker")
            args = [*argv[:4],str(ROOT/"tests/test_resilience.py"),"--inject",fault,*argv[5:]]
            return measure(project,args,cwd,receipt)
        meter.measure = with_fault
        if fault=="cancel":
            # Keep evidence from the owned process handle, not a lookup by a reusable PID.
            class ObservedWorker(sp.Popen):
                def terminate(self):
                    super().terminate()
                    self.stop_requested = True

                def wait(self,*args,**kwargs):
                    code = super().wait(*args,**kwargs)
                    if getattr(self,"stop_requested",False):
                        _write(ROOT/"worker-stopped.json",dict(pid=self.pid,exit_code=code))
                    return code
            meter.subprocess = SimpleNamespace(Popen=ObservedWorker,TimeoutExpired=sp.TimeoutExpired)
            sample = meter._Samples.tree
            def interrupt(samples,pid):
                sample(samples,pid)
                if ready.exists():
                    if _json(ready)["pid"] != pid:
                        raise RuntimeError("Not our render worker")
                    # The normal meter interrupt handler terminates its process and waits.
                    raise KeyboardInterrupt
            meter._Samples.tree = interrupt
    elif sys.argv[1:]==["_run",PID] and os.environ.get("M0_METER_PROJECT")==PID:
        if fault=="cancel":
            record = pipeline.event
            def pause_after_cache(stage,*args,**kwargs):
                ok = record(stage,*args,**kwargs)
                if stage=="video" and kwargs["segment"]=="middle":
                    if not ok or kwargs["reused"]:
                        raise RuntimeError("No newly completed segment")
                    temp = ready.with_suffix(".tmp")
                    _write(temp,dict(pid=os.getpid(),run=os.environ["M0_METER_RUN"]))
                    temp.rename(ready)
                    time.sleep(15)
                    raise RuntimeError("Worker was not stopped by the meter")
                return ok
            pipeline.event = pause_after_cache
        else:
            # Two real, overlapping failed runs also exercise elapsed-time union.
            (ROOT/(fault+".started")).touch(exist_ok=False)
            other = ROOT/("font.started" if fault=="disk" else "disk.started")
            deadline = time.monotonic()+15
            while not other.exists():
                if time.monotonic()>deadline:
                    raise RuntimeError("Second fault worker missing")
                time.sleep(.02)
            time.sleep(.1)
            if fault=="font":
                pipeline.FONT = ROOT/"absent-font.ttf"
            else:
                pipeline.shutil = SimpleNamespace(which=shutil.which,
                                                  disk_usage=lambda _:SimpleNamespace(free=0))
    else:
        raise RuntimeError("Fault harness refuses non-fixture invocations")
    runpy.run_path(driver,run_name="__main__")


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="editor-a08-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root/".a08-temporary-runtime").touch()
        for name in (*FILES,"src/revision.py","src/relink.py"):
            if name in ("src/revision.py","src/relink.py") and not (ROOT/name).is_file():
                continue
            dest = self.root/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(ROOT/name,dest)
        self.folder = self.root/"projects"/PID
        self.versions = self.folder/"versions"
        self.usage = self.root/"usage"/PID
        self.folder.mkdir(parents=True)
        self.media = self.folder/"signal.mp4"
        sp.run(["ffmpeg","-nostdin","-v","error","-n","-f","lavfi","-i",
                "testsrc2=size=320x180:rate=24:duration=3","-f","lavfi","-i",
                "sine=frequency=431:sample_rate=48000:duration=3","-c:v","libx264",
                "-bf","0","-c:a","aac",str(self.media)],check=True,timeout=30)
        segments=[]
        for sid,offset,n in (("opening",0,15),("middle",15,18),("closing",33,15)):
            layers=[dict(kind="media",src="signal",start=offset/24,fit="contain")]
            if sid=="middle":
                layers.append(dict(kind="reveal",box=[120,120,780,124],size=84,
                                   name="hero",text="第一版",rise=6))
            segments.append(dict(id=sid,frames=n,layers=layers))
        project = dict(schema=1,project_id=PID,type="intro",title="合成回归",
                       canvas=[1920,1080,24],accent="#86DDF8",segments=segments,
                       assets={"signal":dict(path="signal.mp4",confirmed=True,role="source")},
                       audio=dict(src="signal",start=0))
        _write(self.folder/"project.json",project)

    def invoke(self,*args,fault=None,code=0):
        entry = ([str(self.root/"tests/test_resilience.py"),"--inject",fault] if fault
                 else [str(self.root/"src/director.py")])
        # No inherited project meter IDs or external PYTHONPATH in the fixture.
        env={k:v for k,v in os.environ.items()
             if k!="PYTHONPATH" and not k.startswith("M0_METER_")}
        result=sp.run([sys.executable,"-B","-X","utf8",*entry,*args],cwd=self.root,
                      env=env,capture_output=True,encoding="utf8",errors="replace",timeout=60)
        self.assertEqual(result.returncode,code,result.stdout+result.stderr)
        return result

    def render(self):
        result = self.invoke("render",PID)
        info = json.loads(result.stdout.strip().splitlines()[-1])
        folder = self.versions/info["version"]
        self.assertEqual(Path(info["movie"]),folder/"movie.mp4")
        data = _json(folder/"result.json")
        self.assertEqual(data["frames"],48)
        self.assertEqual(data["technical"],"decoded")
        self.assertEqual(_hash(folder/"movie.mp4"),data["sha256"])
        return data

    def ledger(self,*args):
        return json.loads(self.invoke("ledger",PID,*args).stdout)

    def test_export_interrupt_recover_account_and_clear(self):
        media_hash=_hash(self.media)
        self.invoke("bind",PID)
        old=self.render()
        version=old["version"]
        self.assertFalse(any(s["reused"] for s in old["segments"]))
        self.assertIn("确认",self.invoke("delivery","export",PID,version,code=2).stderr)
        # Explicit synthetic fixture, never a real creator decision.
        self.invoke("review","confirm",PID,version,"--all","--creator-confirmed","--evidence","syntheticOnly")
        exported=json.loads(self.invoke("delivery","export",PID,version).stdout)
        dest=Path(exported["folder"])
        self.assertTrue(dest.is_relative_to(self.folder/"exports"))
        self.assertEqual(_hash(dest/"movie.mp4"),old["sha256"])
        old_snapshot,delivery_snapshot=_snapshot(self.versions/version),_snapshot(dest)
        self.invoke("revise",PID,version,"--text","hero=第二版")
        draft=_json(self.folder/"project.json")
        self.assertEqual(draft["parent"],version)
        self.assertEqual(draft["segments"][1]["layers"][1]["text"],"第二版")

        self.invoke("render",PID,fault="cancel",code=130)
        interrupted=_json(self.root/"worker-ready.json")
        stopped=_json(self.root/"worker-stopped.json")
        self.assertEqual(stopped["pid"],interrupted["pid"])
        self.assertNotEqual(stopped["exit_code"],0)
        receipt=_json(self.usage/(interrupted["run"]+".json"))
        self.assertEqual(receipt["status"],"cancelled")
        self.assertEqual(receipt["failure_type"],"cancelled")
        self.assertIsNone(receipt["first_preview_s"])
        self.assertGreater(receipt["elapsed_s"],0)
        self.assertFalse(any(e["stage"] in ("mux","verify","preview") for e in receipt["events"]))
        events=[e for e in receipt["events"] if e["stage"]=="video"]
        self.assertEqual([(e["segment"],e["reused"]) for e in events],
                         [("opening",True),("middle",False)])
        self.assertEqual(events[-1]["rendered_frames"],18)
        pending=next(e["version"] for e in receipt["events"] if e["stage"]=="prepare")
        self.assertFalse((self.versions/pending/"result.json").exists())
        self.assertFalse((self.versions/pending/"movie.mp4").exists())
        key=events[-1]["source"]
        cache=self.folder/"cache"/(key+".mp4")
        fresh=_hash(cache)
        self.assertEqual(_json(cache.with_suffix(".json"))["sha256"],fresh)

        parked=self.folder/"temporarily-moved.mp4"
        self.media.rename(parked)
        try:
            missing=self.invoke("render",PID,code=2)
            self.assertIn("signal.mp4",missing.stderr)
        finally:
            parked.rename(self.media)
        self.assertEqual(_hash(self.media),media_hash)
        with ThreadPoolExecutor(max_workers=2) as pool:
            font,disk=list(pool.map(lambda mode:self.invoke("render",PID,fault=mode,code=2),("font","disk")))
        self.assertIn("Noto Sans",font.stderr)
        self.assertIn("磁盘",disk.stderr)
        self.assertEqual([p.parent.name for p in self.versions.glob("*/result.json")],[version])
        self.assertEqual(len(json.loads(self.invoke("report",PID).stdout)),1)
        self.assertEqual(_snapshot(self.versions/version),old_snapshot)
        self.assertEqual(_snapshot(dest),delivery_snapshot)

        retry=self.render()
        self.assertNotIn(retry["version"],(version,pending))
        self.assertNotEqual(retry["sha256"],old["sha256"])
        self.assertTrue(retry["audio_reused"])
        self.assertEqual(retry["audio_cache"],old["audio_cache"])
        self.assertTrue(all(s["reused"] for s in retry["segments"]))
        self.assertEqual([s["source"] for s in retry["segments"]],
                         [old["segments"][0]["source"],key,old["segments"][2]["source"]])
        self.assertEqual(_hash(cache),fresh)
        self.assertEqual(json.loads(self.invoke("delivery","verify",PID,retry["version"]).stdout)["technical"],"pass")
        states=json.loads(self.invoke("review","status",PID,retry["version"]).stdout)
        self.assertFalse(states["creator_approved"])
        self.assertEqual(states["needs_review"],["middle"])

        data=self.ledger()
        totals=data["totals"]
        self.assertEqual(totals["statuses"],{"success":2,"cancelled":1,"failed":3})
        self.assertEqual(totals["runs"],6)
        self.assertEqual(totals["timed_runs"],6)
        self.assertEqual(len({row["run_id"] for row in data["runs"]}),6)
        self.assertIsNone(totals["actual_cost"])
        self.assertIsNone(totals["tokens"]["total"]["known"])
        self.assertTrue(all(row["first_preview_s"] is None for row in data["runs"] if row["status"]!="success"))
        self.assertEqual(totals["stages"]["preview"]["events"],2)
        self.assertEqual(totals["stages"]["mux"]["events"],2)
        self.assertEqual(totals["counters"]["encoded_frames"]["known"],48+18)
        self.assertEqual(totals["counters"]["rendered_frames"]["known"],48+18)
        self.assertEqual(totals["counters"]["reused_frames"]["known"],15+48)
        self.assertEqual(totals["counters"]["copied_frames"]["known"],48+48)
        # Independently recompute union from sorted start/end boundaries, not a sum of child elapsed times.
        boundaries=[]
        for row in data["runs"]:
            start=dt.datetime.fromisoformat(row["started_utc"]).timestamp()
            boundaries.extend([(start,1),(start+row["elapsed_s"],-1)])
        active=0
        elapsed=0.
        for stamp,delta in sorted(boundaries):
            if not active:
                begin=stamp
            active+=delta
            if not active:
                elapsed+=stamp-begin
        self.assertAlmostEqual(totals["executor_union_s"],elapsed,places=5)
        self.assertLess(elapsed+.05,sum(r["elapsed_s"] for r in data["runs"]))

        fixture=self.root/".local"/"receipt.json"
        fixture.parent.mkdir(exist_ok=True)
        mock=dict(project=PID,run_id=old["run_id"],receipt_id="syntheticOnly",
                  source="user",verified=True,tokens=dict(input=18,cached_input=3,output=12,total=30),
                  actual_cost=dict(amount=.5,unit="CNY"))
        _write(fixture,mock)
        for _ in range(2):
            t=self.ledger("--receipt",".local/receipt.json")["totals"]
            self.assertEqual(t["tokens"]["total"],dict(known=30,covered=1,count=6))
            self.assertEqual(t["actual_cost"],{"CNY":dict(known="0.5",covered=1)})
        _write(fixture,dict(mock,receipt_id="other"))
        self.invoke("ledger",PID,"--receipt",".local/receipt.json",code=2)
        other=self.ledger("--version",retry["version"])["totals"]
        self.assertIsNone(other["tokens"]["total"]["known"])
        self.assertIsNone(other["actual_cost"])
        self.assertEqual(other["counters"]["encoded_frames"]["known"],0)
        adopted=self.ledger("--adopted",version)["per_minute"]
        self.assertEqual(adopted["tokens"]["total"],900)
        self.assertEqual(adopted["actual_cost"]["CNY"],15)
        self.invoke("usage",PID)
        unrelated=self.usage/"keep.txt"
        unrelated.write_text("fixture",encoding="utf8")
        before_clear=_snapshot(self.folder)
        self.invoke("ledger",PID,"--clear","--confirm","another",code=2)
        self.ledger("--clear","--confirm",PID)
        self.assertEqual(unrelated.read_text("utf8"),"fixture")
        self.assertFalse(list(self.usage.rglob("*.json")))
        self.assertFalse(list(self.usage.rglob("*.jsonl")))
        self.assertFalse((self.usage/"用量.csv").exists())
        self.assertEqual(_snapshot(self.folder),before_clear)
        self.assertEqual(_snapshot(self.versions/version),old_snapshot)
        self.assertEqual(_snapshot(dest),delivery_snapshot)


if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="--inject":
        _fault_driver(sys.argv[2])
    else:
        unittest.main()
