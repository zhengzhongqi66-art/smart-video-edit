"""Private M0 executor metering. Only numeric counters and anonymous identifiers.
Usage: python -B -X utf8 src/meter.py commerce render.py [args...]
No media, argv, stdout, process names, credentials or host statistics are logged.
"""
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
USAGE = ROOT / "usage"
INTERVAL = 0.20


def _id(value):
    s = str(value)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", s):
        raise ValueError("Expected a short anonymous identifier")
    return s


def _utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _pos(value):
    v = float(value)
    if not math.isfinite(v) or v < 0:
        raise ValueError("Invalid counter")
    return v


def event(stage, segment=None, elapsed_s=None, frames=None, reused=None, **extras):
    """Optional instrumentation. Text payloads and unknown fields are ignored."""
    try:
        run = _id(os.environ["M0_METER_RUN"])
        project = _id(os.environ["M0_METER_PROJECT"])
        log = USAGE / project / (run + ".jsonl")
        t = time.monotonic() - float(os.environ["M0_METER_START"])
        row = dict(stage=_id(stage), event_id=_id(extras.get("event_id", uuid.uuid4().hex)),
                   run_id=run, end_s=round(t, 6), status=_id(extras.get("status", "success")))
        if elapsed_s is not None:
            row.update(elapsed_s=round(_pos(elapsed_s), 6),
                       start_s=round(max(0, t - float(elapsed_s)), 6))
        if segment is not None:
            row["segment"] = _id(segment)
        if frames is not None:
            row["frames"] = int(_pos(frames))
        if isinstance(reused, bool):
            row["reused"] = reused
        for k in ("source", "version", "parent", "failure_type", "attempt"):
            if extras.get(k) is not None:
                row[k] = _id(extras[k])
        for k in ("bytes", "encoded_frames", "copied_frames", "copied_bytes",
                  "rendered_frames", "analyzed_s", "media_s"):
            if extras.get(k) is not None:
                row[k] = _pos(extras[k])
        with log.open("ab", buffering=0) as f:
            f.write((json.dumps(row, ensure_ascii=True) + "\n").encode("ascii"))
        return True
    except Exception:
        return False


def _read_events(path, run):
    rows = {}
    skipped = 0
    with path.open("rb") as fp:
        for line in fp:
            try:
                r = json.loads(line)
                if r["run_id"] != run:
                    raise ValueError
                rows.setdefault((r.get("attempt", "1"), r["event_id"]), r)
            except (KeyError, TypeError, ValueError):
                skipped += 1
    return list(rows.values()), skipped


def _files(folder):
    # Logical lengths only, not I/O, allocations or actual deduplication.
    def reject_partial(exc):
        if not isinstance(exc, FileNotFoundError):
            raise exc

    out = {}
    for base, dirs, files in os.walk(folder, onerror=reject_partial):
        parent = Path(base)
        dirs[:] = [d for d in dirs if not (parent / d).is_symlink()
                   and not getattr(os.path, "isjunction", lambda _: False)(parent / d)]
        for name in files:
            f = parent / name
            try:
                if not f.is_symlink():
                    out[f] = f.stat().st_size
            except FileNotFoundError:
                continue
    return out


class _Samples:
    def __init__(self, folder):
        self.folder = folder
        self.before = None
        self.cpu = {}
        self.samples = 0
        self.peak_rss = self.peak_dir = self.disk_count = 0
        self.errors = set()
        self.disk(initial=True)
        try:
            import psutil
            self.ps = psutil
        except Exception:
            self.ps = None
            self.errors.add("process_sampling_unavailable")

    def disk(self, initial=False):
        try:
            files = _files(self.folder)
            if initial:
                self.before = files
            self.peak_dir = max(self.peak_dir, sum(files.values()))
            self.disk_count += 1
            return files
        except Exception:
            self.errors.add("disk_sample_missing")

    def tree(self, pid):
        if self.ps is None:
            return
        try:
            root = self.ps.Process(pid)
            rss = 0
            for p in [root, *root.children(recursive=True)]:
                try:
                    with p.oneshot():
                        key = (p.pid, p.create_time())
                        t = p.cpu_times()
                        self.cpu[key] = max(self.cpu.get(key, 0), t.user + t.system)
                        rss += p.memory_info().rss
                except self.ps.NoSuchProcess:
                    continue
                except self.ps.Error:
                    self.errors.add("partial_process_sampling")
            self.samples += 1
            self.peak_rss = max(self.peak_rss, rss)
        except self.ps.NoSuchProcess:
            pass
        except Exception:
            self.errors.add("partial_process_sampling")

    def finish(self):
        after = self.disk()
        stats = dict(cpu_s=round(sum(self.cpu.values()), 6) if self.cpu else None,
                     peak_rss_bytes=self.peak_rss or None, tree_samples=self.samples,
                     disk_samples=self.disk_count, peak_dir_bytes=self.peak_dir if self.disk_count else None,
                     process_count_sampled=len(self.cpu), sampling_gaps=sorted(self.errors))
        if self.before is not None and after is not None:
            old = sum(self.before.values())
            new = sum(after.values())
            added = after.keys() - self.before.keys()
            stats.update(dir_before_bytes=old, dir_after_bytes=new, delta_bytes=new-old,
                         peak_delta_bytes=self.peak_dir-old, added_files=len(added),
                         added_bytes=sum(after[k] for k in added))
        return stats


def _save(path, row):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(row, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    tmp.replace(path)


def measure(project, argv, project_dir, receipt=None):
    """Execute once in the supplied working directory, returning the child exit code."""
    project = _id(project)
    cwd = Path(project_dir).resolve()
    run = uuid.uuid4().hex
    folder = USAGE / project
    dest = folder / (run + ".json")
    log = dest.with_suffix(".jsonl")
    info = dict(project=project, run_id=run, attempt_id=run, status="incomplete",
                interval_s=INTERVAL, scope="executor_process_tree_sampled_logical_directory_bytes",
                limits="Short-lived processes and peaks between samples can be missed",
                gpu_s=None, vram_bytes=None, tokens=None, actual_cost=None, human_wait_s=None,
                unknown="No attributable GPU counters, human wait record or task receipt")
    env = os.environ.copy()
    for key in ("M0_METER_PROJECT", "M0_METER_RUN", "M0_METER_START"):
        env.pop(key, None)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT / "src"), str(ROOT), env.get("PYTHONPATH")]))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    samples = _Samples(cwd)
    start = time.monotonic()
    info["started_utc"] = _utc()
    logging = False
    try:
        folder.mkdir(parents=True, exist_ok=True)
        log.touch(exist_ok=False)
        _save(dest, info)
        env.update(M0_METER_PROJECT=project, M0_METER_RUN=run, M0_METER_START=str(start))
        logging = True
    except Exception:
        print("Local usage recording unavailable", file=sys.stderr)
    proc = None
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env)
        while True:
            samples.tree(proc.pid)
            samples.disk()
            try:
                code = proc.wait(timeout=INTERVAL)
                break
            except subprocess.TimeoutExpired:
                pass
    except KeyboardInterrupt:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait()
        code = 130
    except OSError as exc:
        info["failure_type"] = type(exc).__name__
        code = 127
    elapsed = round(time.monotonic() - start, 6)
    state = ("success" if code == 0 else "cancelled" if code in
             (130, -2, -15, 3221225786, -1073741510) else "failed")
    info.update(exit_code=code, elapsed_s=elapsed, ended_utc=_utc(), status=state)
    if state != "success":
        info.setdefault("failure_type", "cancelled" if state == "cancelled" else "child_exit")
    if not logging:
        return code
    try:
        info.update(samples.finish())
        rows, skipped = _read_events(log, run)
        info.update(events=rows, skipped_records=skipped, event_count=len(rows),
                    event_coverage="partial" if skipped else "reported" if rows else "not_reported",
                    first_preview_s=min((e["end_s"] for e in rows if e["stage"]=="preview"
                                         and e["status"]=="success"), default=None))
        _save(dest, info)
        if receipt is not None: receipt.update(info)
        print(f"[meter] {project}/{run} {state}: {elapsed:.3f}s", file=sys.stderr)
    except Exception:
        print("Local usage summary incomplete", file=sys.stderr)
    return code


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("Usage: meter.py PROJECT SCRIPT [args...]")
    project = _id(sys.argv[1])
    home = ROOT / "src" if project in ("commerce", "tutorial") else ROOT
    base = (home / project).resolve()
    script = (base / sys.argv[2]).resolve()
    if base.parent != home or script.parent != base or script.suffix.lower() != ".py":
        raise SystemExit("Expected a Python script under M0/PROJECT")
    raise SystemExit(measure(project, [sys.executable, "-B", "-X", "utf8",
                                      str(script), *sys.argv[3:]], base))
