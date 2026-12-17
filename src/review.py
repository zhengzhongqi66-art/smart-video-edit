"""Human-only M2 feedback. Bind to finished snapshots, never to the current draft."""
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import time
import unicodedata
import uuid
import wave

from editclock import locate
from pipeline import ROOT, check, digest, ident, key, need, read, save


def _path(folder, *parts):
    folder = Path(folder)
    p = folder.joinpath(*parts)
    need(folder == ROOT / "projects" / ident(folder.name) and p.resolve() == p
         and p.is_relative_to(folder), "审片只接受本项目内未重定向的路径")
    return p


def _mix_keys(folder, result):
    # Adjacent voice edits can change ducking on an otherwise untouched music cue.
    stems = result.get("stems")
    if not stems:
        return {}
    need(re.fullmatch("mix-[0-9a-f]{32}", stems["folder"]), "混音位置无效")
    path = _path(folder,"cache",stems["folder"],"mix.wav")
    need(digest(path)==stems["sha"]["mix.wav"], "版本混音已改变")
    step = 48000 // result["canvas"][2]
    hashes = {}
    try:
        with wave.open(str(path),"rb") as wav:
            need(wav.getparams()[:4]==(2,4,48000,result["frames"]*step), "混音时钟不一致")
            for seg in result["segments"]:
                h = hashlib.sha256()
                samples = step * seg["frames"]
                for k in range(0, samples, 48000):
                    count = min(48000, samples-k)
                    data = wav.readframes(count)
                    need(len(data)==8*count, "混音样本不足")
                    h.update(data)
                hashes[seg["id"]] = h.hexdigest()
    except (wave.Error,EOFError) as err:
        raise ValueError("混音格式无效") from err
    return hashes


def _cut(folder, version):
    version = ident(version)
    root = _path(folder, "versions", version)
    movie = _path(folder, "versions", version, "movie.mp4")
    r = read(_path(folder, "versions", version, "result.json"))
    need(r["version"] == version and r.get("status", "success") in ("completed","success")
         and digest(movie) == r["sha256"], "该版本未完成或成片摘要已改变")
    hashes = r.get("sidecars", {})
    need({"project.json","timeline.json","sources.lock.json"} <= set(hashes)
         <= {"project.json","timeline.json","sources.lock.json","captions.srt"},
         "缺少可核验的版本时间轴，历史片请保留原件并重出带时间轴的预览")
    for name, sha in hashes.items():
        need(digest(_path(folder, "versions", version, name)) == sha, "版本快照或时间轴已改变")
    p, tl, locks = [read(root / name) for name in ("project.json","timeline.json","sources.lock.json")]
    origin, fps = tl["global_offset"], tl["fps"]
    need(r["canvas"] == p["canvas"] and fps == r["canvas"][2] and fps in (24,25,30)
         and r["frames"] == tl["frames"] and len(tl["sections"]) == len(r["segments"])
         and r.get("global_offset",origin) == origin and p.get("parent") == r.get("parent"),
         "版本和时间轴不一致")
    specs = {}
    start = 0
    for part in p["segments"]:
        sid = ident(part["id"])
        need(sid not in specs, "段 ID 重复")
        specs[sid] = (part, start)
        start += part["frames"]
    expected = [r["only"]] if r.get("only") else list(specs)
    need(expected and expected == [s["id"] for s in tl["sections"]], "段落缺失或顺序不一致")
    mixes = _mix_keys(folder, r)
    cursor, sections, signatures = 0, {}, {}
    for seg, row in zip(tl["sections"], r["segments"]):
        sid = seg["id"]
        spec, global_frame = specs[sid]
        n = seg["frames"]
        need(row["id"] == sid and type(n) is int and n > 0 and n == spec["frames"] == row["frames"]
             and cursor == seg["offset"] == row["offset"] and cursor+origin == seg["global_frame"] == global_frame,
             "段落时码或长度不一致")
        # Only an unchanged video/sound/subtitle section can carry a direct ancestor's confirmation.
        if p.get("audio"):
            a = p["audio"]
            audio = [a, locks[a["src"]], global_frame]
        elif r.get("stems"):
            audio = [mixes[sid], [[cue, locks[cue["src"]]] for cue in spec.get("sound", [])]]
        else:
            audio = [r.get("audio_cache"),cursor] if r.get("audio_cache") else None
        signatures[sid] = key([r["canvas"], row["source"], n, audio, seg["captions"]])
        sections[sid] = seg
        cursor += n
    need(cursor == r["frames"], "总帧数不匹配")
    return dict(folder=folder, version=version, movie=movie, result=r, binding=key(r),
                timeline=tl, sections=sections, sig=signatures, fps=fps, origin=origin,
                project_order=list(specs))


def _span(cut, seg, a, b):
    need(0 <= a < b <= seg["frames"], "超出当前段，跨段意见请分别记录")
    begin = seg["offset"] + a
    end = seg["offset"] + b
    fps = cut["fps"]
    pos = locate(cut["timeline"], begin)
    return dict(**pos, segment_frames=[a,b], version_frames=[begin,end],
                local_s=round(begin/fps, 6), local_end_s=round(end/fps, 6),
                global_end_s=round((cut["origin"]+end)/fps, 6), label=seg["label"])


def _normalize(s):
    return "".join(c for c in unicodedata.normalize("NFKC", str(s)).casefold() if c.isalnum())


def _search(cut, at=None, text=None, end=None, choice=None):
    need((at is not None) != (text is not None), "请按成片秒数或内容择一定位")
    if at is not None:
        need(choice is None, "候选编号只能用于内容检索")
        fps = cut["fps"]
        stamp = Fraction(str(at)) * fps
        need(0 <= stamp < cut["result"]["frames"], "时间超出该版成片")
        a = int(stamp)
        until = Fraction(str(end))*fps if end is not None else a+1
        need(stamp < until <= cut["result"]["frames"], "结束时间须晚于起点，不超过片尾")
        seg = cut["sections"][locate(cut["timeline"], a)["segment"]]
        return [_span(cut, seg, a-seg["offset"], math.ceil(until)-seg["offset"])]
    query = _normalize(text)
    need(query and end is None, "请给非空内容检索词；结束秒数仅用于按秒定位")
    matches = {}
    for sid, seg in cut["sections"].items():
        labels = [(seg["label"], 0, seg["frames"])]
        labels += [(m["label"], m["frame"], m["frame"]+1) for m in seg["markers"]]
        labels += [(c["text"], *c["at"]) for c in seg["captions"]+seg["labels"]]
        for label, a, b in labels:
            if query in _normalize(label):
                code = key([cut["binding"],query,sid,a,b])[:16]
                matches[(sid,a,b)] = dict(**_span(cut, seg, a, b), matched=label, choice=code)
    if choice is not None:
        picked = [item for item in matches.values() if item["choice"]==choice]
        need(len(picked)==1, "该候选不属于本次检索或该版本")
        return picked
    return list(matches.values())


def find(folder, version, **where):
    hits = _search(_cut(folder, version), **where)
    return dict(version=version, candidates=hits, needs_clarification=len(hits)!=1)


def _events(folder):
    path = _path(folder, "review", "events.json")
    if not path.exists():
        return []
    data = read(path)
    need(data["schema"] == 1 and data["project"] == folder.name
         and key(data["events"]) == data["checksum"], "人工审片记录校验失败")
    return data["events"]


def _append(cut, events, action, **fields):
    folder = cut["folder"]
    record = dict(id=uuid.uuid4().hex, action=action, version=cut["version"], binding=cut["binding"],
                  utc=datetime.now(timezone.utc).isoformat(), **fields)
    path = _path(folder, "review", "events.json")
    path.parent.mkdir(exist_ok=True)
    need(_events(folder) == events, "审片记录有更新，请刷新后重试")
    rows = events + [record]
    save(path, dict(schema=1, project=folder.name, events=rows, checksum=key(rows)))
    return record


def note(folder, version, message, **where):
    cut = _cut(folder, version)
    hits = _search(cut, **where)
    if len(hits) != 1:
        return dict(version=version, recorded=False, candidates=hits, needs_clarification=True)
    need(isinstance(message,str) and 0<len(message.strip())<=500, "请简述本次明确的修改意见")
    record = _append(cut, _events(folder), "note", source="creator", position=hits[0], message=message)
    return dict(version=version, recorded=True, issue=record["id"], status="pending_change", **hits[0])


def _changed(old, new):
    left, right = old["sig"], new["sig"]
    if old["result"].get("only") or new["result"].get("only"):
        need(left.keys() & right.keys(), "两版局部试片没有相同段，不能自动对应")
        return [sid for sid in right if sid in left and left[sid] != right[sid]]
    before = [sid for sid in left if sid in right]
    after = [sid for sid in right if sid in left]
    moved = {a for a,b in zip(before,after) if a!=b}
    return [sid for sid in dict.fromkeys([*right,*left]) if left.get(sid)!=right.get(sid) or sid in moved]


def _deletions(old, new):
    """Attach a removed run to the surviving cut, not to unrelated unchanged shots."""
    if new["result"].get("only"):
        return {}  # An excerpt is not a deletion of the rest of the film.
    seams, pending, last = {}, [], None
    for sid in old["project_order"]:
        section = new["sections"].get(sid)
        if section is None:
            pending.append(sid)
            continue
        for removed in pending:
            seams[removed] = (sid, section["offset"])
        pending.clear()
        last = (sid, section["offset"] + section["frames"])
    if last is not None:
        for removed in pending:
            seams[removed] = last
    return seams


def pending_issue(cut, events, issue):
    """Resolve an existing note against the direct parent's current, not historical, clock."""
    matches = [i for item in _states(cut, events).values() for i in item["issues"]
               if i["issue"] == issue and i["status"] in _PENDING]
    need(len(matches) == 1, "指定父版没有这条尚待修改的意见")
    return matches[0]


def fixed(folder, version, new, issue):
    old, revised = _cut(folder, version), _cut(folder, new)
    need(version != new and revised["result"].get("parent")==version, "仅能关联指定父版的直接修订")
    events = _events(folder)
    sid = pending_issue(old, events, issue)["position"]["segment"]
    need(sid in revised["sections"] and sid in _changed(old, revised), "目标段没有可核实的改动或已换段，禁止套用")
    need(not any(e.get("issue")==issue and e["binding"]==revised["binding"] for e in events),
         "此意见已关联该版")
    need(not any(e["action"]=="confirm" and sid in e["segments"] and e["binding"]==revised["binding"]
                 for e in events), "该段已确认，不倒填修正记录")
    _append(revised, events, "fixed", source="operator", issue=issue, segment=sid,
            parent=version, parent_binding=old["binding"])
    return dict(version=new, parent=version, segment=sid, issue=issue, status="modified_not_confirmed")


_PENDING = {"pending_change", "modified_elsewhere"}


def _carry_issues(item, old, previous, cut, sid):
    active = [i for i in old["issues"] if i["status"] != "confirmed"]
    if not active:
        return
    if previous["sig"][sid] != cut["sig"][sid]:
        # Keep only a pointer for the operator. Do not transfer the old frame
        # or claim the edit fixed it without an explicit parent -> child link.
        item["unlinked_parent_issues"] = [i["issue"] for i in active]
        return
    for issue in active:
        moved = dict(issue, inherited_from=previous["version"])
        if "position" in issue:
            # Only segment-relative frames survive. Recompute all other clocks
            # from the current timeline and discard version-bound search choices.
            a, b = issue["position"]["segment_frames"]
            moved["position"] = _span(cut, cut["sections"][sid], a, b)
        item["issues"].append(moved)
    item["status"] = ("pending_change" if any(i["status"] in _PENDING for i in active)
                      else "modified_not_confirmed")


def _states(cut, events, seen=None):
    version = cut["version"]
    seen = set() if seen is None else seen
    need(version not in seen, "父版本循环")
    seen.add(version)
    sections = {sid:dict(segment=sid, approved=False, status="needs_review", issues=[])
                for sid in cut["sections"]}
    parent = cut["result"].get("parent")
    if parent and any(e["version"] != version for e in events):
        try:
            previous = _cut(cut["folder"], parent)
        except (ValueError, KeyError, OSError, TypeError):
            previous = None  # Missing/legacy ancestor: never infer a human decision.
        if previous is not None:
            inherited = _states(previous, events, seen)
            changed = set(_changed(previous, cut)) if previous["sig"].keys() & cut["sig"].keys() else set(sections)
            for removed, (sid, boundary) in _deletions(previous, cut).items():
                item = sections[sid]
                item.setdefault("seams", []).append(dict(removed=removed, frame=boundary,
                                                         seconds=round(boundary/cut["fps"], 6)))
                if sid not in changed:
                    item["status"] = "needs_seam_review"
                    changed.add(sid)
            for sid, item in sections.items():
                old = inherited.get(sid)
                if old and sid not in changed and old["approved"]:
                    item.update(status="confirmed_unchanged", approved=True,
                                approved_version=old["approved_version"], evidence=old["evidence"])
                elif old and not old["approved"]:
                    _carry_issues(item, old, previous, cut, sid)
    for e in events:
        if e["version"] != version:
            continue
        need(e["binding"]==cut["binding"], "该版本已改变，拒绝沿用旧审片记录")
        if e["action"]=="note":
            item = sections[e["position"]["segment"]]
            linked = [x["version"] for x in events if x.get("issue")==e["id"] and x["action"]=="fixed"]
            item.update(approved=False, status="pending_change")
            item.pop("approved_version", None)
            item.pop("evidence", None)
            item["issues"].append(dict(issue=e["id"], origin_version=version,
                                       message=e["message"], position=e["position"],
                                       status="modified_elsewhere" if linked else "pending_change", fixed_in=linked))
        elif e["action"]=="fixed":
            item = sections[e["segment"]]
            refs = item.get("unlinked_parent_issues", [])
            if e["issue"] in refs:
                refs.remove(e["issue"])
                if not refs:
                    del item["unlinked_parent_issues"]
            # A reordered shot may have identical pixels but a verified change
            # in sequence. Its linked note must not also remain pending.
            item["issues"] = [i for i in item["issues"] if i["issue"] != e["issue"]]
            item["issues"].append(dict(issue=e["issue"], parent=e["parent"], status="modified_not_confirmed"))
            pending = any(i["status"] in _PENDING for i in item["issues"])
            item.update(approved=False, status="pending_change" if pending else "modified_not_confirmed")
        elif e["action"]=="confirm":
            need(e.get("creator_confirmed") is True and e["source"]=="creator" and ident(e["evidence"]),
                 "缺少创作者明确确认依据")
            for sid in e["segments"]:
                item = sections[sid]
                # A later note on an ancestor must not be accepted by replaying
                # this cut's earlier confirmation. Legacy exceptions cover only
                # notes written on this version before that confirmation.
                for issue in item["issues"]:
                    if issue["status"] in _PENDING:
                        known = (issue["issue"] in e["accepted_issues"] if "accepted_issues" in e
                                 else issue["origin_version"] == version)
                        if not known or e.get("accept_as_is") is not True:
                            continue
                    issue["status"] = "confirmed"
                if not any(i["status"] in _PENDING for i in item["issues"]):
                    item.update(approved=True, status="confirmed", evidence=e["evidence"], approved_version=version)
    return sections


def status(folder, version):
    cut = _cut(folder, version)
    states = _states(cut, _events(folder))
    return dict(version=version, parent=cut["result"].get("parent"), movie=str(cut["movie"]),
                technical=cut["result"].get("technical"), only=cut["result"].get("only"),
                creator_approved=all(s["approved"] for s in states.values()),
                needs_review=[sid for sid,s in states.items() if not s["approved"]], sections=states)


def confirm(folder, version, *, creator_confirmed=False, evidence=None, segment=None,
            all_segments=False, accept_as_is=False):
    need(creator_confirmed is True and evidence, "须有创作者对该版的明确确认及匿名依据编号")
    need((segment is not None) != all_segments, "明确确认的段或整版范围")
    cut = _cut(folder, version)
    events = _events(folder)
    states = _states(cut, events)
    ids = list(states) if all_segments else [ident(segment)]
    need(all(sid in states for sid in ids), "未找到本版指定段")
    unresolved = [i["issue"] for sid in ids for i in states[sid]["issues"] if i["status"] in _PENDING]
    need(not unresolved or accept_as_is is True, "仍有待改意见，仅在创作者明确接受原状时记录例外")
    _append(cut, events, "confirm", source="creator", creator_confirmed=True, evidence=ident(evidence),
            segments=ids, accept_as_is=bool(accept_as_is), accepted_issues=unresolved)
    return status(folder, version)


def require_approved(folder, version):
    try:
        data = status(folder, version)
        need(not data["only"], "局部试片不是全片确认")
        need(data["creator_approved"], "尚缺创作者确认："+"、".join(data["needs_review"]))
        return data
    except (OSError,KeyError,IndexError,TypeError) as err:
        raise ValueError("缺少可核验的人工确认记录或完整版本") from err


def _clip_ref(cut, clip):
    # Content address the exact excerpt, including its immutable master and integer clock.
    payload = {k: v for k, v in clip.items() if k != "clip_ref"}
    token = key(["clip/v1", cut["folder"].name, cut["binding"], payload])[:32]
    return Path(clip["movie"]).parent.name + "." + token


def clip_clock(cut, ref, seconds):
    """Convert a displayed difference movie's time to its own version, never to latest."""
    need(isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{32}", ref),
         "请使用该侧差异片的 clip_ref 而不是文件名或修订编号")
    parts = ("review", "comparisons", ref.split(".")[0])
    report = read(_path(cut["folder"], *parts, "comparison.json"))
    # A deletion run may legitimately share one new seam among several old excerpts.
    matches = [(side, item) for pair in report["comparisons"] for side in ("old", "new")
               if (item := pair[side]) and item.get("clip_ref") == ref]
    need(matches and all(m == matches[0] for m in matches), "没有唯一匹配的差异片回执")
    side, clip = matches[0]
    need(report[side] == clip["version"] == cut["version"] and _clip_ref(cut, clip) == ref,
         "差异片不属于指定版本，或时钟回执已改变")
    name = Path(clip["movie"]).name
    need(re.fullmatch(r"[0-9]{3,}-(old|new|seam)\.mp4", name), "差异片文件名不符合回执")
    seam = name.endswith("-seam.mp4")
    need(side == ("old" if name.endswith("-old.mp4") else "new"), "差异片新旧侧不一致")
    path = _path(cut["folder"], *parts, name)
    need(str(path) == clip["movie"] and digest(path) == clip["sha256"], "差异片已改变，不能定位")
    fps = cut["fps"]
    start, stop = clip["version_frames"]
    left, right = clip["context_frames"]
    need(clip["fps"] == fps and 0 <= start < stop <= cut["result"]["frames"]
         and stop - start == clip["frames"] and 0 <= left <= stop - start - right <= stop - start,
         "差异片帧区间不匹配")
    try:
        stamp = Fraction(str(seconds)) * fps
    except (ValueError, ZeroDivisionError) as err:
        raise ValueError("差异片需要有效的片内秒数") from err
    need(0 <= stamp < clip["frames"], "时间超出该侧差异片，不吸附到边界")
    local = int(stamp)
    frame = start + local
    region = ("seam" if seam else "before" if local < left else
              "after" if local >= clip["frames"] - right else "changed")
    return dict(clip_ref=ref, version=cut["version"], side=side, region=region,
                clip_frame=local, fps=fps, version_frame=frame, global_frame=cut["origin"] + frame,
                version_at=str(Fraction(frame, fps)))


def _excerpt(cut, sid, path, *, seam=None):
    seg = cut["sections"][sid]
    fps = cut["fps"]
    start = seg["offset"] if seam is None else seam
    stop = start + seg["frames"] if seam is None else seam
    a = max(0, start - 2*fps)
    b = min(cut["result"]["frames"], stop + 2*fps)
    sound = any(row["codec_type"]=="audio" for row in cut["result"]["streams"])
    args = ["ffmpeg","-nostdin","-v","error","-xerror","-n","-protocol_whitelist","file,pipe",
            "-i",str(cut["movie"]),"-map","0:v:0","-map_metadata","-1","-map_chapters","-1",
            "-vf",f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS",
            "-c:v","libx264","-crf","14","-preset","veryfast","-bf","0","-r",str(fps),
            "-fps_mode","cfr","-pix_fmt","yuv420p"]
    if sound:
        args += ["-map","0:a:0","-af",f"atrim=start={a/fps:.9f}:end={b/fps:.9f},asetpts=PTS-STARTPTS",
                 "-ar","48000","-c:a","aac","-b:a","256k"]
    subprocess.run(args+[str(path)], check=True)
    check(path, cut["result"]["canvas"], b-a, sound)
    origin = cut["origin"]
    seconds = lambda x,y: [round(x/fps,6),round(y/fps,6)]
    clip = dict(version=cut["version"], movie=str(path), sha256=digest(path), fps=fps, frames=b-a,
                version_s=seconds(a,b), global_s=seconds(origin+a,origin+b),
                changed_local_s=seconds(start-a,stop-a), changed_global_s=seconds(origin+start,origin+stop),
                context_frames=[start-a,b-stop], version_frames=[a,b])
    clip["clip_ref"] = _clip_ref(cut, clip)
    return clip


def diff(folder, version, new, segment=None):
    tick = time.monotonic()
    need(version!=new, "请给出两个不同的已完成版本")
    old, revised = _cut(folder, version), _cut(folder, new)
    changed = _changed(old, revised)
    if segment is not None:
        need(segment in changed, "指定段无变更或不在此次比较范围")
        changed = [segment]
    pairs = []
    if changed:
        base = _path(folder, "review","comparisons",uuid.uuid4().hex)
        base.mkdir(parents=True)
        deletions, excerpts = _deletions(old, revised), {}
        for n,sid in enumerate(changed):
            pair = dict(segment=sid)
            for name, cut in (("old",old),("new",revised)):
                pair[name] = (_excerpt(cut,sid,base/f"{n:03}-{name}.mp4")
                              if sid in cut["sections"] else None)
            if sid in deletions:
                anchor, boundary = deletions[sid]
                if boundary not in excerpts:
                    excerpts[boundary] = _excerpt(revised, anchor, base/f"{n:03}-seam.mp4", seam=boundary)
                pair.update(new=excerpts[boundary], seam_segment=anchor, removed=True)
            pairs.append(pair)
    report = dict(old=version, new=new, comparisons=pairs, elapsed_s=round(time.monotonic()-tick,4),
                  cost=None, tokens=None)
    if changed:
        save(base/"comparison.json", report)
    return report


def cli(argv):
    p = argparse.ArgumentParser(prog="director.cmd review",description="固定版本的人工审片，绝不自动确认")
    subs = p.add_subparsers(dest="action",required=True)
    for name in ("status","find","note","fixed","confirm","diff"):
        cmd = subs.add_parser(name)
        cmd.add_argument("project")
        cmd.add_argument("version")
        if name in ("find","note"):
            pos = cmd.add_mutually_exclusive_group(required=True)
            pos.add_argument("--at",help="当前预览内的秒数")
            pos.add_argument("--text",help="段名、标记、字幕或图层文案的内容片段")
            cmd.add_argument("--end")
            cmd.add_argument("--choice",help="创作者选择的本版内容候选编号")
            if name=="note":
                cmd.add_argument("--message",required=True)
        if name in ("fixed","diff"):
            cmd.add_argument("--new",required=True)
            cmd.add_argument("--issue" if name=="fixed" else "--segment",required=name=="fixed")
        if name=="confirm":
            target = cmd.add_mutually_exclusive_group(required=True)
            target.add_argument("--segment")
            target.add_argument("--all",dest="all_segments",action="store_true")
            cmd.add_argument("--creator-confirmed",action="store_true",help="仅在本轮创作者明确确认后使用")
            cmd.add_argument("--evidence",help="创作者确认的匿名引用码")
            cmd.add_argument("--accept-as-is",action="store_true",help="仅在明确接受待改原状后使用")
    opts = vars(p.parse_args(argv))
    try:
        action = opts.pop("action")
        folder = ROOT/"projects"/ident(opts.pop("project"))
        fn = dict(status=status,find=find,note=note,fixed=fixed,confirm=confirm,diff=diff)[action]
        result = fn(folder=folder, **opts)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return 0
    except (OSError,KeyError,TypeError,ValueError,ArithmeticError,IndexError,subprocess.SubprocessError) as err:
        print(json.dumps(dict(error=str(err) if isinstance(err,ValueError)
                              else "请检查指定版本、时间轴和本机媒体文件，未确认交付"),ensure_ascii=False))
        return 2
