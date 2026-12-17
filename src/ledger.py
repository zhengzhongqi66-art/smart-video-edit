"""Project-local accounting for meter.py. No account, network or media inspection.

Only explicit anonymous receipts are accepted, for one project and one run.
The adopted version is supplied for the denominator only; this never approves a cut.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import stat
import tempfile

from pipeline import ROOT, digest, ident, need, read


RUN = re.compile(r"([a-f0-9]{32})\.json")
TOKENS = ("input", "cached_input", "output", "reasoning", "total")
WORK = ("rendered_frames", "encoded_frames", "copied_frames", "reused_frames",
        "copied_bytes", "bytes", "analyzed_s")
RESOURCE = ("elapsed_s", "first_preview_s", "cpu_s", "peak_rss_bytes", "gpu_s", "vram_bytes",
            "human_wait_s", "interval_s", "peak_dir_bytes", "delta_bytes", "added_bytes", "added_files")
CSV_FIELDS = "run_id status started_utc elapsed_s first_preview_s cpu_s peak_rss_bytes delta_bytes encoded_frames reused_frames tokens actual_cost".split()
STATES = ("success", "cancelled", "failed", "incomplete")


def anonymous(value):
    need(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value),
         "仅接受匿名短 ID")
    return value


def count(value, signed=False):
    need(type(value) in (int, float) and math.isfinite(value) and (signed or value >= 0),
         "无效计量值")
    return value


def safe(path, folder=False):
    """Reject symlinks, junctions, hard-linked files and special files before access."""
    st = path.lstat()
    need(not stat.S_ISLNK(st.st_mode) and not (getattr(st, "st_file_attributes", 0)
         & stat.FILE_ATTRIBUTE_REPARSE_POINT), "统计路径不能重定向")
    need(stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode) and st.st_nlink == 1,
         "需要普通目录或独立的本机文件")
    return path


def directory(*parts, root=None):
    path = ROOT if root is None else root
    for part in parts:
        ident(part)
        path = safe(path / part, True)
    return path


def utc(s):
    t = datetime.fromisoformat(s)
    need(t.tzinfo is not None, "计量时间缺时区")
    return t.timestamp()


def union(intervals):
    if not intervals:
        return None
    total = 0
    end = -math.inf
    for a, b in sorted(intervals):
        need(a <= b, "错误时间区间")
        total += max(0, b - max(end, a))
        end = max(end, b)
    return round(total, 6)


def event_rows(events, run):
    seen = {}
    for row in events:
        need(row["run_id"] == run, "事件归属不匹配")
        event = {k: anonymous(row[k]) for k in ("event_id", "stage", "segment", "status", "source",
                 "version", "parent", "failure_type", "attempt") if row.get(k) is not None}
        for k in (*WORK, "frames", "media_s", "elapsed_s", "start_s", "end_s"):
            if row.get(k) is not None:
                event[k] = count(row[k])
        if "reused" in row:
            need(type(row["reused"]) is bool, "复用标记不明确")
            event["reused"] = row["reused"]
            if event["stage"] == "video" and "frames" in event:
                event["reused_frames"] = event["frames"] if row["reused"] else 0
        k = (event.get("attempt", "1"), event["event_id"])
        need(seen.setdefault(k, event) == event, "同一事件出现冲突记录")
    return list(seen.values())


def records(pid, *, root=None, only_run=None):
    folder = directory("usage", pid, root=root)
    runs, files = {}, []
    if only_run is not None:
        need(isinstance(only_run, str) and RUN.fullmatch(only_run + ".json"), "运行编号不明确")
        paths = [folder / (only_run + ".json")]
    else:
        paths = sorted(folder.iterdir())
    for path in paths:
        match = RUN.fullmatch(path.name)
        if not match:
            continue
        run = match[1]
        row = read(safe(path))
        need(row["project"] == pid and row["run_id"] == run and row["status"] in STATES,
             "统计归属或状态不匹配")
        files.append(path)
        items = list(row.get("events", []))
        log = path.with_suffix(".jsonl")
        if log.exists() or log.is_symlink():
            with safe(log).open("rb") as f:
                for line in f:
                    try:
                        items.append(json.loads(line))
                    except ValueError:
                        need(row["status"] == "incomplete" or row.get("skipped_records", 0), "损坏的计量日志")
            files.append(log)
        events = event_rows(items, run)
        started = row["started_utc"]
        utc(started)
        info = dict(run_id=run, attempt_id=anonymous(row.get("attempt_id", run)), status=row["status"],
                    started_utc=started, events=events, skipped_records=count(row.get("skipped_records", 0)))
        for name in ("version", "parent"):
            ids = {anonymous(v) for v in [row.get(name), *(e.get(name) for e in events)] if v}
            need(len(ids) <= 1, "同一运行的版本或父版归属不明确")
            info[name] = next(iter(ids), None)
        if row.get("failure_type"):
            info["failure_type"] = anonymous(row["failure_type"])
        for k in RESOURCE:
            info[k] = None if row.get(k) is None else count(row[k], k == "delta_bytes")
        info["sampling_gaps"] = [anonymous(s) for s in row.get("sampling_gaps", [])]
        need(runs.setdefault(run, info) == info, "运行 ID 冲突")
    need(runs, "本项目没有可用的本地计量记录")
    return folder, runs, files


def receipt(data, pid, runs):
    need(data.keys() <= {"receipt_id", "project", "run_id", "source", "verified", "tokens", "actual_cost"}
         and data["project"] == pid and data["run_id"] in runs, "回执字段多余或项目、运行归属不明")
    ident(data["receipt_id"])
    need(data["source"] in ("official_codex", "user") and data.get("verified") is True,
         "只接受能明确归属的官方回执或用户明确补录；不接受估算")
    tokens = data.get("tokens", {})
    need(isinstance(tokens, dict) and tokens.keys() <= set(TOKENS)
         and all(type(v) is int and v >= 0 for v in tokens.values()), "Token 字段无效")
    bill = data.get("actual_cost")
    need(tokens or bill, "无可计量项目")
    if bill is not None:
        need(set(bill) == {"amount", "unit"} and
             re.fullmatch(r"[A-Za-z]{2,12}|积分|额度|元", bill["unit"]), "缺实付单位")
        count(bill["amount"])
    return data


def receipts(folder, pid, runs, files, incoming=None, *, only_run=None):
    base = folder / "receipts"
    archive = {}
    if base.exists() or base.is_symlink():
        for path in safe(base, True).iterdir():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\.json", path.name):
                continue
            raw = read(safe(path))
            if only_run is not None and raw["run_id"] != only_run:
                continue
            data = receipt(raw, pid, runs)
            rid = data["receipt_id"]
            need(path.name == rid + ".json", "回执 ID 与文件名不匹配")
            archive[rid] = data
            files.append(path)
    save = False
    if incoming is not None:
        data = receipt(incoming, pid, runs)
        rid = data["receipt_id"]
        save = rid not in archive
        need(archive.setdefault(rid, data) == data, "同一回执 ID 不能替换内容")
    seen = set()
    for r in archive.values():
        key = r["run_id"]
        for field in ("tokens", "actual_cost"):
            if r.get(field):
                need((key, field) not in seen, "同一运行已有此类回执，不重复分摊")
                seen.add((key, field))
        runs[key].setdefault("receipts", []).append(r)
    if save:
        if not base.exists():
            base.mkdir()
        safe(base, True)
        with (base / (rid + ".json")).open("x", encoding="utf8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")


def subtotal(rows, name):
    values = [r[name] for r in rows if r.get(name) is not None]
    return dict(known=sum(values) if values else None, covered=len(values), count=len(rows))


def summary(runs):
    stats = list(runs)
    spans = []
    stages, segments = defaultdict(list), defaultdict(list)
    events = []
    tokens, charges = [], defaultdict(list)
    for row in stats:
        start = utc(row["started_utc"])
        if row["elapsed_s"] is not None:
            spans.append((start, start + row["elapsed_s"]))
        for event in row["events"]:
            events.append(event)
            stages[event["stage"]].append((start, event))
            if "segment" in event:
                segments[event["segment"]].append((start, event))
        tally = {}
        for rec in row.get("receipts", []):
            tally.update(rec.get("tokens", {}))
            if rec.get("actual_cost"):
                cost = rec["actual_cost"]
                charges[cost["unit"]].append(Decimal(str(cost["amount"])))
        tokens.append(tally)

    def group(group_rows):
        windows = [(t+e["start_s"], t+e["end_s"]) for t, e in group_rows if "start_s" in e and "end_s" in e]
        work = [e for _, e in group_rows]
        return dict(events=len(work), timed_events=len(windows), union_s=union(windows),
                    counters={k: subtotal(work, k) for k in WORK if any(k in e for e in work)})
    return dict(runs=len(stats), statuses=dict(Counter(r["status"] for r in stats)),
                timed_runs=len(spans), executor_union_s=union(spans),
                cpu_s=subtotal(stats, "cpu_s"), human_wait_s=subtotal(stats, "human_wait_s"),
                gpu_s=subtotal(stats, "gpu_s"),
                peak_run_rss_bytes=max((r["peak_rss_bytes"] for r in stats if r["peak_rss_bytes"] is not None), default=None),
                counters={k: subtotal(events, k) for k in WORK},
                tokens={k: subtotal(tokens, k) for k in TOKENS},
                actual_cost={k: dict(known=str(sum(v)), covered=len(v)) for k, v in charges.items()} or None,
                stages={k: group(v) for k, v in stages.items()},
                segments={k: group(v) for k, v in segments.items()})


def unit_cost(pid, version, runs, totals):
    folder = directory("projects", pid, "versions", version)
    info = read(safe(folder / "result.json"))
    run = runs.get(info["run_id"])
    need(info["version"] == version and info.get("only") is None and run
         and run["status"] == "success" and run["version"] == version, "需明确本项目已采用的完整成功主片")
    need(digest(safe(folder / "movie.mp4")) == info["sha256"], "主片摘要不符")
    frames, fps = info["frames"], info["canvas"][2]
    need(type(frames) is int and frames > 0 and fps in (24, 25, 30), "主片时长无效")
    minutes = frames / fps / 60

    def rate(value):
        return round(float(value) / minutes, 6) if value is not None else None
    charges = totals["actual_cost"] or {}
    return dict(adopted=version, minutes=minutes, executor_s=rate(totals["executor_union_s"]),
                cpu_s=rate(totals["cpu_s"]["known"]),
                tokens={k: rate(v["known"]) for k, v in totals["tokens"].items()},
                actual_cost={k: rate(v["known"]) for k, v in charges.items()} or None,
                scope="去重后已知项目小计 ÷ 指定主片分钟；覆盖度见 totals，未补算缺项")


def report(pid, *, version=None, adopted=None, incoming=None):
    need(not (version and adopted), "每分钟口径必须使用整个项目，不能限定单版")
    folder, runs, files = records(pid)
    if version:
        ident(version)
        need(any(r["version"] == version for r in runs.values()), "没有可归属该版本的运行")
        need(not incoming or runs.get(incoming["run_id"], {}).get("version") == version, "回执与版本不匹配")
    need(not (incoming and adopted), "补录和主片折算请分开执行")
    receipts(folder, pid, runs, files, incoming)
    chosen = sorted((r for r in runs.values() if not version or r["version"] == version),
                    key=lambda r: utc(r["started_utc"]))
    totals = summary(chosen)
    result = dict(project=pid, version=version, totals=totals,
                  revision_runs=[r["run_id"] for r in chosen if r["parent"]],
                  runs=chosen, scope="本机执行器实测，不含未记录的对话或等待。并行按区间并集；父版不重复计入子版。",
                  missing="null 为未提供：无可归属回执、采样或阶段事件。known 为已知小计，covered 为记录数，非全量估算。")
    if adopted:
        result["per_minute"] = unit_cost(pid, ident(adopted), runs, totals)
    return result


USAGE_FIELDS = ("elapsed_s", "cpu_s", "peak_rss_bytes", "delta_bytes", "tokens", "actual_cost")
_RECORD_ERRORS = (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, ArithmeticError)


def _values(run):
    """Do not copy unverified or account-wide billing from executor JSON."""
    usage = {k: run.get(k) if k in RESOURCE else None for k in USAGE_FIELDS}
    for item in run.get("receipts", ()):
        for field in ("tokens", "actual_cost"):
            if item.get(field):
                usage[field] = item[field]
    return usage


def _bind_preview(row, result):
    need(row["status"] == "success" and row["version"] == result["version"] and
         row["parent"] == result.get("parent"), "计量不属于本次成功试剪")
    if row["first_preview_s"] is not None and row["elapsed_s"] is not None:
        need(row["first_preview_s"] <= row["elapsed_s"] + .000001, "可播时间超出执行区间")
    segments = {s["id"]: s for s in result["segments"]}
    for event in row["events"]:
        if event["stage"] == "video":
            segment = segments[event["segment"]]
            need(all(event[k] == segment[k] for k in ("source", "frames", "reused") if k in event),
                 "计量事件与成片段落不一致")
        if event["stage"] == "audio" and "source" in event:
            need(event["source"] == result.get("audio_cache"), "计量事件与本版音频不一致")
        if event["stage"] == "preview" and event.get("status") == "success":
            need(event.get("frames", result["frames"]) == result["frames"], "计量事件与成片长度不一致")
        if row["elapsed_s"] is not None and "end_s" in event:
            need(event["end_s"] <= row["elapsed_s"] + .000001, "计量事件超出执行区间")


def preview_usage(root, pid, result):
    """Single-render increment only. Broken or cleared telemetry never hides a playable cut."""
    run_id = result.get("run_id")
    detail = dict(scope="single_render_run", status="missing", receipts="missing", sources={})
    empty = _values({})
    if not run_id:
        return empty, detail
    try:
        folder, runs, files = records(pid, root=root, only_run=run_id)
        row = runs[run_id]
        _bind_preview(row, result)
        totals = summary([row])
    except FileNotFoundError:
        return empty, detail
    except _RECORD_ERRORS:
        detail["status"] = "unverified"
        return empty, detail

    # Keep wall-clock measurements even when a separately imported receipt is defective.
    stages = {name: item["union_s"] for name, item in totals["stages"].items() if item["timed_events"]}
    detail.update(status="measured", first_preview_s=row["first_preview_s"],
                  interval_s=row["interval_s"], sampling_gaps=row["sampling_gaps"],
                  skipped_records=row["skipped_records"], stages_s=stages,
                  segments_s={name: item["union_s"] for name, item in totals["segments"].items()},
                  counters={k: v["known"] for k, v in totals["counters"].items()},
                  slowest_measured_stage=max(stages, key=stages.get, default=None))
    try:
        receipts(folder, pid, runs, files, only_run=run_id)
        for rec in row.get("receipts", ()):
            for field in ("tokens", "actual_cost"):
                if rec.get(field):
                    detail["sources"][field] = rec["source"]
        if detail["sources"]:
            detail["receipts"] = "attributed"
    except _RECORD_ERRORS:
        row.pop("receipts", None)
        detail["receipts"] = "unverified"
    return _values(row), detail


def _known_csv(path, runs):
    if not (path.exists() or path.is_symlink()):
        return None
    before = safe(path).lstat()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            table = csv.reader(stream)
            need(next(table, None) == CSV_FIELDS, "CSV 并非本机计量导出")
            for row in table:
                need(len(row) == len(CSV_FIELDS) and row[0] in runs and
                     row[1] in ("incomplete", runs[row[0]]["status"]) and row[2] == runs[row[0]]["started_utc"],
                     "CSV 项目归属不明确")
    except csv.Error as exc:
        raise ValueError("CSV 记录无效") from exc
    return before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns


def export_csv(pid):
    """Export the same de-duplicated events and anonymous receipts as the project ledger."""
    folder, runs, files = records(pid)
    receipts(folder, pid, runs, files)
    path = folder / "用量.csv"
    prior = _known_csv(path, runs)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".partial", mode="w", delete=False,
                                         encoding="utf-8-sig", newline="") as stream:
            tmp = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow(CSV_FIELDS)
            for run in sorted(runs.values(), key=lambda r: utc(r["started_utc"])):
                values = dict(run, **_values(run))
                video = [e for e in run["events"] if e["stage"] == "video"]
                for field in ("encoded_frames", "reused_frames"):
                    values[field] = subtotal(video, field)["known"]
                for name in ("tokens", "actual_cost"):
                    if values[name] is not None:
                        values[name] = json.dumps(values[name], ensure_ascii=False, sort_keys=True)
                writer.writerow([values[k] if values.get(k) is not None else "未提供" for k in CSV_FIELDS])
        need(_known_csv(path, runs) == prior and _known_csv(tmp, runs), "用量 CSV 发生变化")
        tmp.replace(path)
        return path
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def clear(pid, confirm):
    """Explicit, file-by-file cleanup only of this project's recognized meter artifacts."""
    need(ident(pid) == confirm, "清除需要 --confirm 加同一项目 ID")
    folder, runs, files = records(pid)
    need(all(r["status"] != "incomplete" for r in runs.values())
         and not any(folder.glob("*.partial")), "有未完成或正在执行的计量，暂停清除")
    receipts(folder, pid, runs, files)
    for path in files:
        if path.parent == folder and path.suffix == ".json":
            need(read(safe(path)).get("scope") == "executor_process_tree_sampled_logical_directory_bytes",
                 "不是本执行器计量记录")
        if path.suffix == ".jsonl":
            with safe(path).open("rb") as stream:
                for line in stream:
                    event = json.loads(line)
                    need(event.get("run_id") == path.stem and event.get("event_id"), "未识别的事件日志")
    export = folder / "用量.csv"
    if _known_csv(export, runs) is not None:
        files.append(export)
    # No glob deletion, no removal of directories, media, projects or arbitrary files.
    signatures = {f: safe(f).stat() for f in files}
    for f in files:
        base = directory("usage", pid)
        if f.parent != base:
            need(f.parent == safe(base / "receipts", True), "清除目标越界")
        old, now = signatures[f], safe(f).lstat()
        need((old.st_dev, old.st_ino, old.st_size, old.st_mtime_ns) ==
             (now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns), "统计发生变化，停止清除")
        f.unlink()
    return dict(project=pid, cleared_files=len(files), scope="仅本项目执行器日志、已归档匿名回执与匹配的用量 CSV")


def load_input(name):
    path = Path(name)
    need(not path.drive and not path.root and ".." not in path.parts and
         path.suffix == ".json" and path.parts[0] == ".local" and ":" not in name,
         "请使用项目内 .local/ 下的相对 JSON 文件名")
    dest = ROOT
    for part in path.parts[:-1]:
        dest = safe(dest / part, True)
    file = safe(dest / path.name)
    need(file.stat().st_size <= 8192, "匿名回执过大")
    return read(file)


def cli(argv):
    parser = argparse.ArgumentParser(prog="director.cmd ledger", description="本项目本机计量，不读取账号或私人日志")
    parser.add_argument("id", type=ident)
    parser.add_argument("--version", type=ident)
    ops = parser.add_mutually_exclusive_group()
    ops.add_argument("--adopted", type=ident, help="指定已采用完整主片版本，仅用于已知小计每分钟折算")
    ops.add_argument("--receipt", help="明确提供的 .local/匿名回执.json；项目、运行、来源和数值须明确")
    ops.add_argument("--clear", action="store_true", help="仅清除已确认项目的计量文件")
    parser.add_argument("--confirm", type=ident)
    args = parser.parse_args(argv)
    if args.clear:
        need(not args.version, "不能按版本清除项目统计")
        out = clear(args.id, args.confirm)
    else:
        need(args.confirm is None, "仅清除时使用 --confirm")
        incoming = load_input(args.receipt) if args.receipt else None
        out = report(args.id, version=args.version, adopted=args.adopted, incoming=incoming)
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
