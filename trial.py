"""Opt-in, local M3 paired review study. No production hooks or model calls."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
import math
from pathlib import Path
import random
import re
import statistics
import subprocess
import time
import uuid

from pipeline import ROOT, TYPES, check, digest, ident, key, need, read, save

SCOPES = ("short", "long", "revision")
ISSUES = ("occlusion", "timing", "audio", "cut", "text", "fact", "other")
ACTIVITIES = {"human", "verify", "edit", "recheck", "wait", "render"}
HUMAN = {"human", "verify", "edit", "recheck"}


def _number(x, minimum=0):
    need(type(x) in (float, int) and math.isfinite(x) and x >= minimum, "数值缺失或越界")
    return x


def _integer(x, minimum=0):
    need(type(x) is int and x >= minimum, "需要有效整数")
    return x


def _inside(base, *parts):
    p = base.joinpath(*parts)
    need(p.resolve() == p and p.is_relative_to(ROOT), "实验或项目路径不可重定向")
    return p


def _store():
    return _inside(ROOT, ".local", "trials")


def _input(filename):
    p = Path(filename)
    need(not p.drive and not p.is_absolute() and ".." not in p.parts and
         p.parts and p.parts[0] == ".local" and p.suffix == ".json" and ":" not in str(p),
         "只接收本工程 .local 内的相对 JSON 路径")
    return read(_inside(ROOT, p))


def _master(project, version, *, audit, index_only=False):
    """Role preflight reads metadata only. Enrollment always audits the real master."""
    folder = _inside(ROOT, "projects", project, "versions", version)
    result = read(_inside(folder, "result.json"))
    plan = read(_inside(folder, "project.json"))
    locks = read(_inside(folder, "sources.lock.json"))
    need(result["version"] == version and result.get("status", "success") in ("success", "completed")
         and result.get("technical") == "decoded" and result["variant"] in ("design", "clean")
         and (index_only or result["sha256"] == digest(_inside(folder, "movie.mp4"))),
         "成片未完成、版本错误或摘要不匹配")
    w, h, fps = result["canvas"]
    need(plan["type"] in TYPES and plan["canvas"] == result["canvas"] and
         _integer(fps, 1) in (24, 25, 30), "版本画布不匹配")
    length = _integer(result["frames"], 1)
    video = result["streams"][0]
    need(video["codec_type"] == "video" and video["width"] == w and video["height"] == h
         and int(video["nb_frames"]) == length and Fraction(video["avg_frame_rate"]) == fps,
         "缺少匹配的技术回执")
    audio = any(x["codec_type"] == "audio" for x in result["streams"])
    required = {"project.json", "timeline.json", "sources.lock.json"}
    if not index_only and _inside(folder, "captions.srt").exists():
        required.add("captions.srt")
    sidecars = set(result.get("sidecars", {}))
    need((required <= sidecars if index_only else required == sidecars) and
         all(digest(_inside(folder, n)) == result["sidecars"][n] for n in required),
         "试片缺少完整技术快照或附属文件已变更")
    if audit:
        from delivery import verify
        report = verify(folder.parent.parent, version)
        need(report["technical"] == "pass" and report["sha256"] == result["sha256"] and
             report["sound"] == audio and not (report.get("continuity") or {}).get("blocked"),
             "母版未通过交付级技术检查")
    timeline = read(_inside(folder, "timeline.json"))
    return result, plan, locks, timeline, audio


def _sample(ref, masters=None, *, index_only=False):
    project, version, segment = [ident(ref[k]) for k in ("project", "version", "segment")]
    name = (project, version)
    if masters is None:
        record = _master(*name, audit=False)
    else:
        if name not in masters:
            masters[name] = _master(*name, audit=not index_only, index_only=index_only)
        record = masters[name]
    result, plan, locks, timeline, audio = record
    fps = result["canvas"][2]
    length = result["frames"]
    cursor = 0
    matching = []
    for s in result["segments"]:
        need(s["offset"] == cursor, "版本时间轴不连续")
        cursor += _integer(s["frames"], 1)
        if s["id"] == segment:
            matching.append(s)
    need(cursor == length and len(matching) == 1, "找不到唯一完成段落")
    s = matching[0]
    need(isinstance(s["source"], str) and len(s["source"]) == 64 and
         set(s["source"]) <= set("0123456789abcdef"), "无段落缓存摘要")
    source = [row for row in plan["segments"] if row["id"] == segment]
    need(len(source) == 1 and s["frames"] == source[0]["frames"], "段落与项目快照不一致")
    # The M2 timeline records what actually appeared, excluding disabled and design-only layers.
    sections = [row for row in timeline["sections"] if row["id"] == segment]
    need(len(sections) == 1 and sections[0]["offset"] == s["offset"] and
         sections[0]["frames"] == s["frames"], "试片与时间轴不一致")
    ranges = []
    for layer in sections[0]["sources"]:
        sha = locks[layer["id"]]
        need(sha == layer["sha256"] and re.fullmatch("[0-9a-f]{64}", sha), "无来源摘要")
        a, b = map(_number, layer["source_s"])
        need(b >= a, "来源时间区间无效")
        ranges.append([sha, a, b if b > a else a+1/fps])
    return dict(project=project, version=version, segment=segment,
                kind=plan["type"], canvas=result["canvas"], audio=audio,
                offset=s["offset"], frames=s["frames"], sha256=result["sha256"],
                source=s["source"], ranges=ranges, binding=key([result, plan, locks]))


def _validate_issues(rows, sample, truth=False):
    need(isinstance(rows, list), "缺少审片问题列表，正常片明确传空列表")
    clean = []
    for r in rows:
        need(r["kind"] in ISSUES and _integer(r["frame"]) < sample["frames"], "问题位置或类型无效")
        issue = dict(kind=r["kind"], frame=r["frame"])
        if truth:
            need(type(r["critical"]) is bool, "每个预标问题必须注明是否关键")
            issue["critical"] = r["critical"]
        clean.append(issue)
    return clean


def _overlaps(sample, old):
    return (sample["family"].casefold() == old["family"].casefold() or sample["source"] == old["source"] or
            (sample["project"], sample["segment"]) == (old["project"], old["segment"]) or
            (sample["sha256"] == old["sha256"] and sample["offset"] == old["offset"]) or
            any(src == ref and max(start, a) < min(end, b)-1e-8
                for src, start, end in sample["ranges"] for ref, a, b in old["ranges"]))


def _previous(reviewer, annotator):
    for path in _store().glob("*/frozen.json"):
        frozen, state = _load(path.parent.name)
        if frozen["annotator"].casefold() == reviewer.casefold():
            # A previous labeler has seen even the cases that were never presented.
            yield from frozen["cases"]
        elif frozen["reviewer"].casefold() == reviewer.casefold():
            yield from frozen["cases"][:len(state["results"]) + int(bool(state.get("active")))]
            need(state["status"] != "running", "同一审片者已有进行中实验")
        elif state["status"] == "running" and frozen["reviewer"].casefold() == annotator.casefold():
            # Even a future, not-yet-presented sample must remain blind.
            yield from frozen["cases"]


def _candidate(ref, masters, previous, *, index_only=False):
    item = _sample(ref, masters, index_only=index_only)
    item.update(id=ident(ref["id"]), family=ident(ref["family"]))
    need(not any(_overlaps(item, other) for other in previous),
         "同人不得重复相同片段、来源区间或同一内容族；在审者不得预标同样样本")
    return item


def check_role(plan, annotator):
    """Before assigning a labeler, check prior exposure without opening a new key or clip."""
    need(plan.get("approved") is True, "仅检查已授权方案的角色冲突")
    reviewer = ident(plan["reviewer"])
    need(ident(annotator).casefold() != reviewer.casefold(), "预标者和审片者必须独立")
    previous = list(_previous(reviewer, annotator))
    masters, names = {}, set()
    for pair in plan["pairs"]:
        need(len(pair["samples"]) == 2, "每对必须同场景、不同片")
        for ref in pair["samples"]:
            item = _candidate(ref, masters, previous, index_only=True)
            need(item["id"] not in names, "样本 ID 必须唯一")
            names.add(item["id"])
            previous.append(item)
    need(names, "方案缺少样本")
    return {"role_check":"pass", "samples":len(names), "started":False, "auto_review":False}


def _limits(config):
    need(_integer(config["tolerance_frames"]) <= 6, "位置容差上限为 6 帧")
    need(0 < _number(config["save_pct"]) < 100 and config["unit"] in ("CNY", "USD", "credits"),
         "先约定最低人时节省百分比和官方实付单位")
    return dict(save_pct=config["save_pct"], unit=config["unit"],
                max_extra=_number(config["max_extra"]), min_pairs=_integer(config["min_pairs"], 3),
                tolerance_frames=_integer(config["tolerance_frames"]))


def start(trial, plan, truth, confirm=False):
    """Freeze before exposing the first clip; never echo the answer key."""
    need(confirm is True and plan.get("approved") is True, "默认关闭，须显式确认本轮实验")
    trial = ident(trial)
    directory = _inside(_store(), trial)
    need(not directory.exists(), "实验编号已用，不覆盖")
    reviewer = ident(plan["reviewer"])
    need(ident(truth["annotator"]).casefold() != reviewer.casefold() and truth.get("independent") is True and
         plan.get("unseen") is True, "需要独立匿名预标且审片者未见试片与答案")
    limits = _limits(plan)
    previous = list(_previous(reviewer, truth["annotator"]))
    cases = []
    masters = {}
    pairs = Counter()
    rng = random.SystemRandom()
    for pair in plan["pairs"]:
        scope = pair["scope"]
        need(scope in SCOPES and len(pair["samples"]) == 2, "每对必须同场景、不同片")
        items = []
        for ref in pair["samples"]:
            item = _candidate(ref, masters, previous + cases + items)
            item.update(scope=scope, topic=ident(pair["topic"]), difficulty=ident(pair["difficulty"]))
            item["gold"] = _validate_issues(truth["issues"][item["id"]], item, True)
            for pos, issue in enumerate(item["gold"]):
                need(not any(i["kind"] == issue["kind"] and abs(i["frame"]-issue["frame"]) <=
                             2 * limits["tolerance_frames"] for i in item["gold"][:pos]),
                     "同类问题匹配窗口重叠，请独立预标者复核")
            items.append(item)
        x, y = items
        need(all(x[k] == y[k] for k in ("kind", "canvas", "audio"))
             and max(x["frames"], y["frames"]) <= 1.15*min(x["frames"], y["frames"])
             and sorted(z["critical"] for z in x["gold"]) == sorted(z["critical"] for z in y["gold"]),
             "请独立预标者检查配对：类型、规格、时长或难度未平衡")
        category = (scope, x["kind"])
        index = pairs[category]
        pairs[category] += 1
        rng.shuffle(items)
        for case, arm in zip(items, "AB" if index % 2 == 0 else "BA"):
            case.update(arm=arm, pair=index, code=uuid.uuid4().hex[:12])
            cases.append(case)
    need(cases and len({c["id"] for c in cases}) == len(cases) and
         {c["id"] for c in cases} == set(truth["issues"]), "样本 ID 必须唯一且逐一预标")
    for (scope, kind), size in pairs.items():
        cohort = [c for c in cases if (c["scope"], c["kind"]) == (scope, kind)]
        need(size >= limits["min_pairs"] and any(not c["gold"] for c in cohort)
             and any(i["critical"] for c in cohort for i in c["gold"]), "各场景须满足配对数并含正常和关键问题样本")
    frozen = dict(schema=1, trial=trial, reviewer=reviewer, annotator=truth["annotator"],
                  limits=limits, cases=cases)
    state = dict(status="running", commitment=key(frozen), results=[], active=None)
    directory.mkdir(parents=True)
    save(directory/"frozen.json", frozen)
    _persist(trial, state)
    return {"status":"running", "samples":len(cases), "commitment":state["commitment"], "limits":limits}


def _load(trial):
    directory = _inside(_store(), ident(trial))
    frozen = read(_inside(directory, "frozen.json"))
    state = read(_inside(directory, "state.json"))
    seal = state.pop("checksum", None)
    need(key(state) == seal, "实验记录校验失败")
    need(key(frozen) == state["commitment"] and trial == frozen["trial"], "冻结方案或预标已改变")
    return frozen, state


def _persist(trial, state):
    save(_inside(_store(), ident(trial), "state.json"), dict(state, checksum=key(state)))


def _preview(case, path):
    """Produce only a de-identified excerpt from the checked, finished cut."""
    base = _inside(ROOT, "projects", case["project"], "versions", case["version"])
    need(_sample(case)["binding"] == case["binding"], "试片在冻结后已变化")
    a, b = case["offset"], case["offset"] + case["frames"]
    fps = case["canvas"][2]
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-protocol_whitelist", "file,pipe",
            "-i", str(base/"movie.mp4"), "-map", "0:v:0", "-map_metadata", "-1", "-map_chapters", "-1",
            "-vf", f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "14", "-bf", "0", "-r", str(fps),
            "-fps_mode", "cfr", "-pix_fmt", "yuv420p"]
    if case["audio"]:
        args += ["-map", "0:a:0", "-af", f"atrim=start={a/fps:.9f}:end={b/fps:.9f},asetpts=PTS-STARTPTS",
                 "-ar", "48000", "-c:a", "aac", "-b:a", "256k"]
    subprocess.run(args + [str(path)], check=True, stderr=subprocess.DEVNULL)
    check(path, case["canvas"], case["frames"], case["audio"])
    return digest(path)


_CHECK_ERRORS = (OSError, ValueError, TypeError, IndexError, KeyError, ArithmeticError,
                 AttributeError, subprocess.SubprocessError)


def _abort(trial, state, message):
    # Do not allow a fresh clock or restoring a changed file to resume an exposed case.
    state["status"] = "stopped"
    _persist(trial, state)
    raise ValueError(message) from None


def _elapsed(trial, state):
    active = state["active"]
    elapsed = time.monotonic() - active["tick"]
    last = (active["marks"][-1]["t"] if active["marks"] else
            (active["hint"] or {}).get("elapsed_s", 0))
    if elapsed < last or abs(time.time()-active["started"]-elapsed) >= 2:
        _abort(trial, state, "计时中断或系统时间跳变，本轮已停止，不能推算时长")
    return elapsed


def _check_active(trial, state, case, *, master=False):
    try:
        movie = _inside(_store(), trial, case["code"] + ".mp4")
        need(digest(movie) == state["active"]["sha256"], "试片已变更")
        if master:
            need(_sample(case)["binding"] == case["binding"], "母版已变更")
    except _CHECK_ERRORS:
        _abort(trial, state, "试片或母版无法核实，本轮已停止")


def next_case(trial):
    frozen, state = _load(trial)
    need(state["status"] == "running", "未进行实验")
    case = frozen["cases"][len(state["results"])]
    movie = _inside(_store(), trial, case["code"] + ".mp4")
    if not state["active"]:
        try:
            sha = _preview(case, movie)
        except _CHECK_ERRORS:
            _abort(trial, state, "试片生成或技术检查失败，本轮已停止，不计成功")
        state["active"] = {"code":case["code"], "sha256":sha, "started":time.time(),
                           "tick":time.monotonic(), "hint":None, "marks":[]}
        _persist(trial, state)
    else:
        _elapsed(trial, state)
        _check_active(trial, state, case)
    return {"preview":str(movie), "case":case["code"], "fps":case["canvas"][2],
            "frames":case["frames"], "operator_only_hint_required":case["arm"]=="B",
            "hint":state["active"]["hint"]}


def _active(trial, code):
    frozen, state = _load(trial)
    active = state.get("active")
    need(state["status"] == "running" and active and active["code"] == code, "非当前待审试片")
    elapsed = _elapsed(trial, state)
    return frozen, state, frozen["cases"][len(state["results"])], active, elapsed


def hint(trial, record):
    _, state, case, active, elapsed = _active(trial, record["case"])
    need(case["arm"] == "B" and active["hint"] is None and not active["marks"],
         "仅辅助片在人工计时前允许一次提示")
    need(record.get("source") == "current_codex" and record.get("verified_evidence") is True,
         "只接受当前对话已有的可定位证据")
    evidence = record["evidence"]
    need(evidence in ("conversation_frame", "conversation_audio", "conversation_text", "timeline"),
         "缺少会话或时间轴证据")
    hints = []
    for issue, clean in zip(record["issues"], _validate_issues(record["issues"], case)):
        note = issue["note"]
        need(isinstance(note, str) and 0 < len(note.strip()) <= 160, "需要简短且可核对的疑点")
        hints.append(dict(**clean, note=note))
    active["hint"] = dict(source="current_codex", evidence=evidence,
                          ref=ident(record["ref"]), issues=hints, elapsed_s=elapsed)
    _persist(trial, state)
    return {"case":case["code"], "hints":hints, "reviewed":False}


def mark(trial, code, kind, action):
    _, state, case, active, elapsed = _active(trial, code)
    need(case["arm"] == "A" or active["hint"] is not None, "缺少本轮提示依据")
    need(kind in ACTIVITIES and action in ("begin", "end"), "无效计时操作")
    events = active["marks"]
    open_count = sum((1 if e["action"]=="begin" else -1) for e in events if e["kind"] == kind)
    need(open_count == int(action == "end"), "计时区间不配对")
    events.append(dict(kind=kind, action=action, t=elapsed))
    _persist(trial, state)
    return {"case":code, "elapsed_s":elapsed}


def _union(intervals):
    total = end = 0.
    for a, b in sorted(intervals):
        total += max(0., b-max(a, end))
        end = max(b, end)
    return total


def _intervals(active, elapsed):
    _number(elapsed)
    opened = {}
    spans = defaultdict(list)
    last = 0
    if active.get("hint") is not None:
        last = _number(active["hint"]["elapsed_s"])
        spans["wait"].append((0, last))
    for event in active["marks"]:
        kind, stamp = event["kind"], _number(event["t"])
        need(kind in ACTIVITIES and last <= stamp <= elapsed, "计时顺序异常")
        last = stamp
        if event["action"] == "begin":
            need(kind not in opened, "重复起始计时")
            opened[kind] = stamp
        else:
            need(event["action"] == "end" and kind in opened, "计时未配对")
            start = opened.pop(kind)
            if stamp > start:
                spans[kind].append((start, stamp))
    need(not opened and last <= elapsed, "有未闭合计时区间")
    return spans


def _timing(active, elapsed, *, spans=None):
    if spans is None:
        spans = _intervals(active, elapsed)
    work = [span for k in HUMAN for span in spans[k]]
    waits = [span for k in ACTIVITIES-HUMAN for span in spans[k]]
    human = _union(work)
    waiting = _union(waits)
    covered = _union(work+waits)
    return dict(elapsed_s=elapsed, human_s=human or None, wait_s=waiting,
                overlap_s=max(0, human+waiting-covered), unclassified_s=max(0, elapsed-covered))


def _receipt(trial, case, unit, receipt):
    if receipt is None:
        return None
    need(receipt.get("source") == "official_codex" and receipt.get("verified") is True
         and receipt.get("unit") == unit and receipt["case"] == case["code"]
         and receipt["trial"] == trial and receipt.get("exclusive") is True,
         "拒绝估算、未核对、单位不同、非本轮独占的回执")
    need(isinstance(receipt["id"], str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}", receipt["id"]),
         "缺少可去重的官方回执编号")
    token = key(receipt["id"])
    for p in _store().glob("*/state.json"):
        rows = _load(p.parent.name)[1]["results"]
        need(not any((r.get("receipt") or {}).get("key") == token for r in rows), "回执重复")
    return dict(key=token, amount=_number(receipt["amount"]), unit=unit)


def finish(trial, record):
    frozen, state, case, active, elapsed = _active(trial, record["case"])
    need(record.get("human_confirmed") is True and record.get("reviewer")==frozen["reviewer"],
         "没有对应审片者的确认，不能代填")
    need(case["arm"] == "A" or active["hint"] is not None, "辅助片未记录会话证据")
    _check_active(trial, state, case, master=True)
    score = _integer(record["score"], 1)
    need(score <= 5 and type(record["accepted"]) is bool, "需真人给出 1–5 分及是否接受")
    active.update(_timing(active, elapsed))
    active.update(findings=_validate_issues(record["issues"], case), score=score,
                  accepted=record["accepted"], reworks=_integer(record["reworks"]),
                  timing_confirmed=record.get("intervals_verified") is True,
                  receipt=_receipt(trial, case, frozen["limits"]["unit"], record.get("receipt")))
    state["results"].append(active)
    state["active"] = None
    if len(state["results"]) == len(frozen["cases"]):
        state["status"] = "completed"
    _persist(trial, state)
    return _status(frozen, state)


def _status(frozen, state):
    return dict(status=state["status"], count=len(state["results"]), total=len(frozen["cases"]),
                active=(state.get("active") or {}).get("code"), auto_review=False)


def stop(trial):
    frozen, state = _load(trial)
    need(state["status"] == "running", "不是进行中的实验")
    state["status"] = "stopped"
    _persist(trial, state)
    return _status(frozen, state)


def _errors(gold, findings, tolerance):
    remaining = list(gold)
    false = 0
    for issue in findings:
        hit = next((g for g in remaining if g["kind"] == issue["kind"]
                    and abs(g["frame"] - issue["frame"]) <= tolerance), None)
        if hit is None:
            false += 1
        else:
            remaining.remove(hit)
    return dict(missed=len(remaining), critical_missed=sum(g["critical"] for g in remaining),
                false_positives=false)


def _amount(value):
    # Receipts and limits are decimal inputs. No display rounding or fixed epsilon
    # should turn a positive payment into zero or a price exactly at the cap into a failure.
    return Fraction(str(_number(value)))


def _summary(rows, limits):
    times = defaultdict(list)
    errors, cues = Counter(), Counter()
    costs = []
    complete = True
    for case, row in rows:
        spans = _intervals(row, row["elapsed_s"])
        complete &= _timed(row, spans)
        # Verification belongs to human_s; do not add the breakdown to human time again.
        times["verify_s"].append(_union(spans["verify"]))
        for k in ("elapsed_s", "human_s", "wait_s", "overlap_s", "unclassified_s"):
            times[k].append(row[k] or 0)
        errors.update(_errors(case["gold"], row["findings"], limits["tolerance_frames"]))
        if row["hint"] is not None:
            cues.update(_errors(case["gold"], row["hint"]["issues"], limits["tolerance_frames"]))
        if row["receipt"] is not None:
            costs.append(_amount(row["receipt"]["amount"]))
    reworks = sum(row["reworks"] for _, row in rows)
    return dict(**errors, **{k:math.fsum(v) if complete or k=="elapsed_s" else None for k,v in times.items()},
                accepted=sum(row["accepted"] for _, row in rows),
                score=statistics.mean(row["score"] for _, row in rows),
                reworks=reworks if complete else None, declared_reworks=reworks,
                hints=dict(cues) if cues else None,
                receipts=len(costs), cost=float(sum(costs)) if len(costs)==len(rows) else None)


def _timed(row, spans=None):
    if row["timing_confirmed"] is not True or row["human_s"] is None:
        return False
    if spans is None:
        spans = _intervals(row, row["elapsed_s"])
    # Revalidate historical summaries against the same events used at finish.
    measured = _timing(row, row["elapsed_s"], spans=spans)
    if any(type(row.get(k)) not in (float, int) or row[k] != value for k,value in measured.items()):
        return False
    doubts = row.get("findings") or (row.get("hint") or {}).get("issues")
    if not spans["human"] or (doubts and not spans["verify"]):
        return False
    # Match every observed phase in both directions. Adjacent repetitions of one
    # phase are pauses; waiting and human review can still overlap other activities.
    cycle = ("edit", "render", "recheck")
    phases = sorted((a, b, k) for k in cycle for a,b in spans[k])
    if len(phases) != sum(e["action"] == "begin" and e["kind"] in cycle for e in row["marks"]):
        return False  # a zero-length rework marker was discarded by _intervals
    if phases and phases[0][0] <= spans["human"][0][0]:
        return False
    end, index, last = 0, 0, None
    for start, stop, kind in phases:
        if start < end:
            return False
        if kind != last:
            if kind != cycle[index % len(cycle)]:
                return False
            index += 1
        end, last = stop, kind
    return index == len(cycle) * _integer(row["reworks"])


def _compare(scope, kind, pairs, limits):
    a, b = ([pair[arm] for pair in pairs.values()] for arm in "AB")
    A, B = _summary(a, limits), _summary(b, limits)
    result = dict(scope=scope, kind=kind, pairs=len(pairs), A=A, B=B,
                  human_saved_pct=None, pairs_reaching_target=None, max_pair_extra=None)
    missing, failed = [], []
    if A["human_s"] and B["human_s"]:
        gains = [(1 - y["human_s"]/x["human_s"])*100 for (_,x), (_,y) in zip(a,b)]
        hits = sum(g+1e-9 >= limits["save_pct"] for g in gains)
        saving = (1 - B["human_s"]/A["human_s"])*100
        result.update(human_saved_pct=saving, pairs_reaching_target=hits)
        if hits < len(pairs) or saving+1e-9 < limits["save_pct"]:
            failed.append("unstable_or_too_little_saving")
    else:
        missing.append("verified_intervals")
    if None in (A["cost"], B["cost"]):
        missing.append("official_case_receipt")
    else:
        extra = max(_amount(y["receipt"]["amount"]) - _amount(x["receipt"]["amount"])
                    for (_,x), (_,y) in zip(a,b))
        result["max_pair_extra"] = float(extra)
        if extra > _amount(limits["max_extra"]):
            failed.append("extra_cost")
    for k in ("critical_missed", "missed", "false_positives", "reworks"):
        if None not in (A[k], B[k]) and B[k] > A[k]:
            failed.append(k)
    if B["score"] < A["score"] or B["accepted"] < A["accepted"]:
        failed.append("quality")
    if any(y["elapsed_s"] > x["elapsed_s"] for (_,x), (_,y) in zip(a,b)):
        failed.append("delivery_slower")
    decision = "insufficient" if missing else "keep_manual" if failed else "consider_optional"
    return dict(**result, decision=decision, missing=missing, failed=failed)


def report(trial):
    frozen, state = _load(trial)
    out = _status(frozen, state)
    out.update(limits=frozen["limits"], default="manual", cohorts=[])
    if state["status"] != "completed" or out["count"] != out["total"]:
        out["decision"] = "insufficient"
        return out
    groups = defaultdict(lambda: defaultdict(dict))
    receipts = set()
    for case, row in zip(frozen["cases"], state["results"]):
        need(row["code"] == case["code"] and (row["hint"] is not None) == (case["arm"]=="B"),
             "样本与冻结顺序不符")
        need(digest(_inside(_store(), trial, case["code"]+".mp4")) == row["sha256"], "试片已变更")
        receipt = row["receipt"]
        if receipt is not None:
            token = receipt["key"]
            need(receipt["unit"] == frozen["limits"]["unit"] and re.fullmatch("[0-9a-f]{64}", token)
                 and token not in receipts, "实付记录重复或单位不符")
            receipts.add(token)
        groups[(case["scope"],case["kind"])][case["pair"]][case["arm"]] = (case,row)
    out["cohorts"] = [_compare(scope, kind, pairs, frozen["limits"])
                      for (scope,kind), pairs in groups.items()]
    return out


def _dispatch(argv):
    p = argparse.ArgumentParser(prog="director.cmd trial", description="仅显式授权的本机盲测，不改变人工审片默认值")
    subs = p.add_subparsers(dest="cmd", required=True)
    subs.add_parser("status").add_argument("id", nargs="?")
    role = subs.add_parser("check-role")
    role.add_argument("--plan", required=True)
    role.add_argument("--annotator", required=True)
    for cmd in ("start","next","hint","mark","finish","stop","report"):
        q = subs.add_parser(cmd)
        q.add_argument("id")
        if cmd == "start":
            q.add_argument("--plan", required=True)
            q.add_argument("--truth", required=True)
            q.add_argument("--confirm", action="store_true")
        elif cmd in ("hint","finish"):
            q.add_argument("--record", required=True)
        elif cmd == "mark":
            q.add_argument("case")
            q.add_argument("kind", choices=sorted(ACTIVITIES))
            q.add_argument("action", choices=("begin","end"))
    args = p.parse_args(argv)
    if args.cmd == "status":
        return _status(*_load(args.id)) if args.id else {"status":"off", "default":"manual","auto_review":False}
    if args.cmd == "check-role":
        return check_role(_input(args.plan), args.annotator)
    if args.cmd == "start":
        need(args.confirm, "默认关闭，须显式确认本轮实验")
        return start(args.id, _input(args.plan), _input(args.truth), args.confirm)
    if args.cmd in ("hint","finish"):
        return (hint if args.cmd=="hint" else finish)(args.id, _input(args.record))
    if args.cmd == "mark":
        return mark(args.id, args.case, args.kind, args.action)
    return {"next":next_case, "stop":stop, "report":report}[args.cmd](args.id)


def cli(argv):
    try:
        out = _dispatch(argv)
    except _CHECK_ERRORS as err:
        # No filenames, prelabel values or raw input snippets in operator diagnostics.
        msg = str(err) if type(err) is ValueError and str(err)[:1].isascii() is False and "：" not in str(err) else "核对本机文件、授权、计时和试验记录"
        print(json.dumps({"error":msg, "default":"manual"}, ensure_ascii=False))
        return 2
    print(json.dumps(out, ensure_ascii=False, allow_nan=False))
    return 0
