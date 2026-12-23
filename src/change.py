"""One measured preview from an exact parent. Never install a draft or approve a cut."""
from contextlib import contextmanager
from pathlib import Path
import re
import time

import batch
import delivery
import editclock
import receipt
import review
import revision
from director import project_folder
from pipeline import ROOT, digest, ident, key, need, read, save


HOME = ROOT / ".local" / "skill" / "changes"
SCHEMA = "change/v1"
TEXT = {"reveal", "type", "metric", "chapter", "end", "gather", "column"}


def _file(token, name):
    need(re.fullmatch("[a-f0-9]{32}", token), "需要预检返回的修订编号")
    path = HOME / token / name
    need(path.resolve() == path, "修订记录不能重定向")
    return path


def _request(token):
    path = _file(token, "request.json")
    need(path.is_file() and path.stat().st_size < 100_000, "未找到有效的修订计划")
    request = read(path)
    need(request["schema"] == SCHEMA and key(request)[:32] == token, "修订计划已变化，需重新定位")
    return request


def _targets(project, hit, kind, query, name):
    seg = next(s for s in project["segments"] if s["id"] == hit["segment"])
    layers = []
    for layer in seg["layers"]:
        if (not layer.get("name") or not layer.get("enabled", True) or layer.get("intensity", 1) == 0
                or not editclock.overlaps(hit["segment_frames"], layer.get("at", [0, seg["frames"]]))):
            continue
        if (layer["kind"] in TEXT or kind == "moves" and layer["kind"] in {"focus","scoreflow","trail"} or
                kind == "edits" and layer["kind"] == "shot" and layer.get("text")):
            layers.append(dict(name=layer["name"], text=layer.get("text"), kind=layer["kind"]))
    if query:
        matches = [l for l in layers if l["text"] and review._normalize(query) in review._normalize(l["text"])]
        if matches:
            layers = matches
    if name:
        need(any(l["name"] == name for l in layers), "指定图层不属于该版本命中的可见范围")
        layers = [l for l in layers if l["name"] == name]
    return layers


def _draft(folder, request):
    parent = request["parent"]
    base = folder / "versions" / ident(parent)
    need(folder.name == request["project"] and base.resolve() == base and
         key(read(base / "result.json")) == request["binding"], "修订不属于指定父版或版本记录变化")
    plan, locks, report = revision._draft(folder, parent, **request["patch"])
    for name in ("sources.lock.json", "project.json"):
        path = folder / name
        need(path.resolve() == path and path.is_file(), "当前工作稿缺失或已重定向")
    current = read(folder / "project.json")
    need(read(folder / "sources.lock.json") == locks and current["assets"] == plan["assets"],
         "工作稿素材或许可已变化，不恢复旧授权")
    need(len(report["changes"]) == 1 and report["changes"][0]["segment"] == request["segment"],
         "修订超出指定段")
    if report["delta_frames"] and "shot_map" in plan:
        plan["initial_shot_map"] = plan.pop("shot_map")
    return plan, report


def _stamp(plan, report):
    # Ignore cache hits and elapsed time, but not source clocks, component versions or sound.
    return key([plan, [row["source_key"] for row in report["timeline"]], report["audio_key"]])


def _preview_key(request):
    # The same edit located by a timecode and by a label is still one cut.
    # Search terms and feedback belong to the request, not the render identity.
    return key([SCHEMA, request["project"], request["parent"], request["binding"], request["stamp"]])[:32]


def plan_change(a):
    folder = project_folder(a.project)
    cut = review._cut(folder, a.version)
    parent = cut["result"]
    need(parent["variant"] == "design" and not parent.get("only") and parent.get("motion_mode") == "full",
         "请用完整包装版修订，净版、降级或局部预览先定位原版")
    where = dict(at=a.at, text=a.find, choice=a.choice)
    response = dict(project=a.project, parent=a.version, rendered_now=False, draft_changed=False)
    if a.clip is not None:
        need(a.at is not None, "差异片仅按所给片内秒数定位，不能混用整版内容检索")
        clock = review.clip_clock(cut, a.clip, a.at)
        where["at"] = clock["version_at"]
        response["clip_clock"] = clock
    if a.issue is not None:
        need(a.feedback is None and a.choice is None, "已有意见不能再记一条反馈或重选其他位置")
        note = review.pending_issue(cut, review._events(folder), a.issue)
        where = dict(issue=a.issue, binding=key([note["position"], note["message"]]))
        hits = [note["position"]]
        response["issue"] = a.issue
    else:
        hits = review._search(cut, **where)
    if len(hits) != 1:
        return dict(response, needs_clarification=True, candidates=hits,
                    reason="请核实同一版本内的具体位置" if hits else "本版没有对应段名、标题、字幕或标记")
    hit, = hits
    if a.clip is not None and clock["region"] != "changed":
        return dict(response, needs_clarification=True, position=hit,
                    reason="这里是上下文或删段接缝。先确认是否要改这个位置，再按已核实的整版时间操作")
    sid = hit["segment"]
    part = cut["sections"][sid]
    patch = dict(edits=[], moves=[], deltas=[])
    if a.delta is not None:
        need(not a.layer and a.delta != 0, "调整段长不能指定图层或零帧")
        patch["deltas"] = [f"{sid}={a.delta:+d}"]
    else:
        original = read(cut["movie"].parent / "project.json")
        op = "edits" if a.replace is not None else "moves"
        layers = _targets(original, hit, op, a.find, a.layer)
        if a.find and not a.layer and op == "edits" and len(layers) == 1 and (
                review._normalize(a.find) not in review._normalize(layers[0]["text"] or "")):
            return dict(response, needs_clarification=True, position=hit, layers=layers,
                        reason="只匹配到段名、标记或字幕，不能把未命中的包装文字当成原文。请核对目标图层")
        if len(layers) != 1:
            return dict(response, needs_clarification=True, position=hit, layers=layers,
                        reason="请明确目标图层" if layers else "这里没有能改的命名包装层，不修改素材内已烧录的文字")
        layer, = layers
        if a.replace is not None:
            need(a.replace != layer["text"] and len(a.replace) <= 100, "新文案未变或超出长度")
        else:
            need(re.fullmatch(r"[+-]?\d{1,5},[+-]?\d{1,5}", a.move) and
                 any(int(v) for v in a.move.split(",")), "请输入非零的 dx,dy 整像素位移")
        patch[op] = [layer["name"] + "=" + (a.replace if op == "edits" else a.move)]
    if a.feedback is not None:
        need(0 < len(a.feedback.strip()) <= 500, "请给出准确的简短反馈")
    request = dict(schema=SCHEMA, project=a.project, parent=a.version, binding=cut["binding"],
                   segment=sid, where=where, feedback=a.feedback, patch=patch)
    if a.clip is not None:
        request["clip"] = dict(ref=a.clip, at=a.at)
    plan, impact = _draft(folder, request)
    before = {s["id"]: s["source"] for s in parent["segments"]}
    changes = [s["id"] for s in impact["timeline"] if before[s["id"]] != s["source_key"]]
    need(changes == [sid], "画面未变或其它段渲染条件也变了，不能按单段改动预览")
    need(impact["delta_frames"] or impact["audio_key"] == parent["audio_cache"],
         "只改包装不能更换或重算声音来源")
    request["stamp"] = _stamp(plan, impact)
    token = key(request)[:32]
    path = _file(token, "request.json")
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        save(path, request)
    need(_request(token) == request, "修订记录不一致")
    span = [part["offset"] / cut["fps"], (part["offset"] + part["frames"]) / cut["fps"]]
    return dict(response, needs_clarification=False, change=token, preview_key=_preview_key(request), position=hit,
                affected_parent_s=span, impact=impact, feedback_recorded=False)


def materialize(folder, token):
    """Called by the measured renderer. Rebuild from the validated snapshot, not arbitrary JSON."""
    request = _request(token)
    if "issue" in request["where"]:
        cut = review._cut(folder, request["parent"])
        note = review.pending_issue(cut, review._events(folder), request["where"]["issue"])
        need(key([note["position"], note["message"]]) == request["where"]["binding"],
             "对应意见或时码已改变，需重新定位")
    if "clip" in request:
        cut = review._cut(folder, request["parent"])
        clock = review.clip_clock(cut, request["clip"]["ref"], request["clip"]["at"])
        need(clock["region"] == "changed" and clock["version_at"] == request["where"]["at"],
             "预检后差异片或定位已改变，需重新确认")
    plan, impact = _draft(folder, request)
    need(_stamp(plan, impact) == request["stamp"], "预检后成片条件已变，需重新预检")
    plan["change_ref"] = _preview_key(request)
    return plan


@contextmanager
def _exclusive(path):
    # A short local OS lease, released on cancellation even if the file stays on disk.
    with path.open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError("该次修订正在运行，请等原任务返回") from exc
        yield


def _completed(folder, token, base, parent):
    # Recover a finished movie if interrupted after the renderer and before the skill receipt.
    if base.exists():
        prior = read(base)
        need(prior["preview_key"] == token, "已有回执与修订编号不符")
        return ident(prior["version"])
    found = []
    for version in receipt.completed(folder):
        path = folder / "versions" / ident(version) / "project.json"
        if path.resolve() == path and path.is_file():
            snapshot = read(path)
            if snapshot.get("change_ref") == token and snapshot.get("parent") == parent:
                found.append(version)
    need(len(found) <= 1, "同一修订已有多个预览，不能猜测采用哪版")
    return found[0] if found else None


def _feedback(folder, request, version):
    parent = request["parent"]
    if "issue" in request["where"]:
        issue = request["where"]["issue"]
        if not any(e["action"] == "fixed" and e["version"] == version and e.get("issue") == issue
                   for e in review._events(folder)):
            review.fixed(folder, parent, version, issue)
        return issue
    message = request["feedback"]
    if not message:
        return None
    pos, = review.find(folder, parent, **request["where"])["candidates"]
    events = review._events(folder)
    note = next((e for e in events if e["binding"] == request["binding"] and e["action"] == "note"
                 and e["message"] == message and e["position"] == pos), None)
    if note and any(e.get("issue") == note["id"] and e["version"] == version for e in events):
        return note["id"]
    need(not review.status(folder, version)["sections"][pos["segment"]]["approved"],
         "相同修订已有人工确认，不能补记旧版意见；请按已确认的版本定位")
    issue = note["id"] if note else review.note(folder, parent, message, **request["where"])["issue"]
    review.fixed(folder, parent, version, issue)
    return issue


def _compare(folder, token, request, version):
    location = _file(token, "comparison.json")
    if location.exists():
        row = read(location)
        report = row["report"]
        need(key(report) == row["digest"] and report["old"] == request["parent"] and
             report["new"] == version, "对比回执与父版或新版不符")
        need(request["segment"] in {p["segment"] for p in report["comparisons"]}, "差异段不符")
        for item in (p[side] for p in report["comparisons"] for side in ("old", "new")):
            path = Path(item["movie"])
            need(path.resolve() == path and path.is_relative_to(folder / "review" / "comparisons")
                 and digest(path) == item["sha256"], "差异片已变动，不能复用")
        return dict(reused=True, report=report)
    # A duration edit may shift a continuous bed under otherwise unchanged pictures.
    report = review.diff(folder, request["parent"], version)
    need(request["segment"] in {p["segment"] for p in report["comparisons"]}, "目标段没有可核实的差异")
    save(location, dict(digest=key(report), report=report))
    return dict(reused=False, report=report)


def preview_change(token, diff):
    started = time.monotonic()
    request = _request(token)
    folder = project_folder(request["project"])
    output = _preview_key(request)
    _file(output, "active.lock").parent.mkdir(exist_ok=True)
    with _exclusive(_file(output, "active.lock")):
        plan = materialize(folder, token)
        parent = request["parent"]
        check = delivery.verify(folder, parent)
        need(not (check.get("continuity") or {}).get("blocked"), "父版声音存在风险，先核对音轨")
        base = _file(output, "completed.json")
        version = _completed(folder, output, base, parent)
        reused = bool(version)
        if not reused:
            version = batch._render(folder, None, change=token)
        named = folder / "versions" / version
        need(read(named / "project.json") == plan, "完成版与目标修订不一致，不自动重试")
        preview = batch._preview(folder, version)
        result = dict(preview_key=output, project=folder.name, parent=parent, version=version, sha256=preview["sha256"])
        if base.exists():
            need(read(base) == result, "完成版与原回执不符，不重复渲染")
        else:
            save(base, result)
        issue = _feedback(folder, request, version)
        review_state = review.status(folder, version)
        preview["human_approved"] = review_state["creator_approved"]
        result.update(change=token, rendered_now=not reused, draft_changed=False, issue=issue, preview=preview,
                      needs_review=review_state["needs_review"], creator_approved=review_state["creator_approved"],
                      redrawn=preview["redrawn"], reused=preview["reused"], audio_reused=preview["audio_reused"],
                      new_render_usage=None if reused else preview["usage"])
        result["open_feedback"] = {
            sid: dict(issues=[i for i in state["issues"] if i["status"] != "confirmed"],
                      unlinked_parent_issues=state.get("unlinked_parent_issues", []))
            for sid, state in review_state["sections"].items() if not state["approved"]
            and (state["issues"] or state.get("unlinked_parent_issues"))}
        if diff:
            result["difference"] = _compare(folder, output, request, version)
        result["elapsed_s"] = round(time.monotonic() - started, 4)
        return result


def add_commands(sub):
    c = sub.add_parser("change", help="按指定成片的时间或内容预检单处修订，不改工作稿", allow_abbrev=False)
    c.add_argument("project", type=ident)
    c.add_argument("version", type=ident)
    where = c.add_mutually_exclusive_group(required=True)
    where.add_argument("--at")
    where.add_argument("--find")
    where.add_argument("--issue", help="沿用该版尚未解决的审片意见编号，不重复登记")
    c.add_argument("--clip", help="与 --at 连用：已交付的旧或新差异片 clip_ref，按片内时间定位")
    c.add_argument("--choice")
    c.add_argument("--layer")
    op = c.add_mutually_exclusive_group(required=True)
    op.add_argument("--replace")
    op.add_argument("--move", help="dx,dy，负值写成 --move=-20,0")
    op.add_argument("--delta", type=int, help="段长增减帧数")
    c.add_argument("--feedback", help="仅在有明确创作者反馈时记录，预检阶段不入审片记录")
    render = sub.add_parser("preview-change", help="按修订编号另出本地预览", allow_abbrev=False)
    render.add_argument("change")
    render.add_argument("--preview", action="store_true", required=True)
    render.add_argument("--diff", action="store_true")


def change_cli(args):
    if args.action == "change":
        return plan_change(args)
    return preview_change(args.change, args.diff)
