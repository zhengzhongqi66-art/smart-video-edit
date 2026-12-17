"""Compile explicit dialogue evidence into an M0 timeline. No inference or rendering."""
import argparse
import copy
import json
import math
from pathlib import Path
import re
import unicodedata

import pipeline as p
import soundtrack as st
from pipeline import need, ident, local, key
from references import SRT_TIME, _time
from components.bridge import map_to_program


def text(value, field):
    need(isinstance(value, str) and value.strip(), f"缺少{field}")
    return value


def number(value):
    need(type(value) in (int, float) and math.isfinite(value), "时间必须是有限秒数")
    return value


def span(pair):
    need(isinstance(pair, list) and len(pair) == 2, "需要 [源入秒, 源出秒]")
    a, b = map(number, pair)
    need(0 <= a < b, f"无效源区间 {pair}")
    return a, b


def frame(sec, fps):
    # Accept millisecond rounding of a frame boundary, never quietly stretch a clip.
    k = round(number(sec) * fps)
    need(abs(k / fps - sec) <= .000501, f"{sec}s 不在 {fps}fps 帧边界，请确认剪点")
    return k


def cues(base, spec):
    """Map subtitle text to explicitly offset source seconds, not to heard speech."""
    if "srt" not in spec:
        return []
    path = local(base, spec["srt"])
    need(path.suffix.lower() == ".srt" and path.stat().st_size <= 8_000_000, "仅支持本机 SRT（≤8MB）")
    data = path.read_bytes()
    enc = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    delta = number(spec.get("srt_offset", 0))
    rows = []
    for block in re.split(r"\n[ \t]*\n+", data.decode(enc).replace("\r\n", "\n").strip()):
        lines = block.strip().split("\n")
        if lines[0].strip().isdigit():
            lines.pop(0)
        m = SRT_TIME.fullmatch(lines[0].strip().encode()) if lines else None
        need(m, f"SRT 第 {len(rows)+1} 条时间格式无效")
        need(all(int(m.group(i)) < 60 for i in (2, 3, 6, 7)), "SRT 分秒超出范围")
        a, b = _time(m.groups()[:4]), _time(m.groups()[4:])
        interval = [round(a + delta, 6), round(b + delta, 6)]
        span(interval)
        rows.append(dict(id=f"cue{len(rows)+1}", source="srt", range=interval,
                         subtitle_range=[a, b], quote=text("\n".join(lines[1:]).strip(), "字幕正文")))
    return rows


def reference_report(ref, base):
    rows = cues(base, ref)
    for row in ref.get("events", []):
        span(row["range"])
        ident(row["id"])
        need(row["source"] in ("user", "session_video", "session_audio"), "参考事件须标注会话证据")
        need(row.get("fact") or row.get("quote") or row.get("inference"), "空参考事件")
        rows.append(row)
    by_id = {r["id"]: r for r in rows}
    need(len(rows) == len(by_id), "参考事件 ID 重复")
    for q in ref.get("key_quotes", []):
        need(q in by_id and by_id[q].get("quote"), f"关键原话缺失：{q}")
    paths = {k: ref[k] for k in ("video", "audio", "srt") if k in ref}
    for name in paths.values():
        local(base, name)
    for row in rows:
        if "audio" in paths and "audio_offset" in ref:
            # audio_offset = audio clock minus reference clock.
            row["audio_range"] = [round(x + number(ref["audio_offset"]), 6) for x in row["range"]]
            span(row["audio_range"])
    return dict(paths=paths, events=sorted(rows, key=lambda r: r["range"][0]),
                key_quotes=ref.get("key_quotes", []), product=ref.get("product"),
                review="仅整理所给证据；未自动阅片、听音或核对字幕。",
                gaps=ref.get("gaps", []), alignment="外音未对齐" if "audio" in paths and
                "audio_offset" not in ref else "偏移仅按输入记录；需人工核对")


# Literal guards supplement, not replace, Codex's semantic review and factual bindings.
_NUM = r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万半]+)"
_TERMS = re.compile(rf"[¥￥]{_NUM}|{_NUM}(?:元|块钱?|角|折|盒|瓶|包|袋|件|条|颗|罐|支|套|份|箱|枚|片|斤|公斤|千克|克|毫升|升|kg|g|ml|l|%)|(?:到手价?|售价|现价|买|送|拍|减){_NUM}", re.I)


def amounts(line):
    return set(_TERMS.findall(re.sub(r"\s+", "", unicodedata.normalize("NFKC", line).lower())))


def check_copy(shot, product, note):
    if not product:
        return
    selected = {}
    for name in shot.get("claims", []):
        fact = product.get("facts", {}).get(name, {})
        need(fact.get("product") == product["id"] and fact.get("confirmed") is True
             and fact.get("source") and fact.get("value"), f"{note}：{name} 缺本品已确认依据")
        selected[name] = text(fact["value"], "事实值")
    allowed = set().union(*(amounts(v) for v in selected.values()))
    for field in ("line", "action", "prompt", "text"):
        extra = amounts(shot.get(field, "")) - allowed
        need(not extra, f"{note}：价量缺本品依据 {sorted(extra)}，核对口播或更换素材")
    for layer in shot.get("effects", []):
        need(not (amounts(layer.get("text", "")) - allowed), f"{note}：包装价量缺本品依据")


def preserve_quotes(board, ref, shots):
    lookup = {r["id"]: r for r in ref["events"]}
    changes = board.get("quote_changes", {})
    for q in ref["key_quotes"]:
        row = lookup[q]
        where = f"{q} {row['range']}「{row['quote']}」"
        change = changes.get(q)
        if change is not None:
            need(change.get("approved") is True and change.get("reason") and "replacement" in change,
                 where + "：更换或删除原话需明确授权及原因")
            line = change["replacement"]
            if line != row["quote"]:
                need(not any(t.get("locked") and t["track"] in ("original", "voice")
                             for s in shots for t in s.get("sound", [])),
                     where + "：锁音和改词冲突，请确认新音轨")
        else:
            line = row["quote"]
        if line == "":
            continue
        use = [s for s in shots if q in s.get("quotes", []) and text(line, "原话") in s.get("line", "")]
        need(use, where + "：关键原话未保留，请确认改词或换素材")
        product = board.get("product")
        if product and line == row["quote"]:
            for s in use:
                check_copy(s, product, where)
                for name, value in row.get("claims", {}).items():
                    need(name in s.get("claims", []) and product["facts"][name]["value"] == value,
                         where + f"：{name} 与新品冲突，请改词或换素材")


def source_gate(item, product, interval=None):
    need(item.get("role") == "source" and item.get("confirmed") is True and
         item.get("allowed_in_final", True) is True and item.get("use") != "analysis_only",
         "未确认可剪或仅供参考")
    need(not item.get("packaging_issue"), "实体包装有疑点，待核对")
    if product:
        need(item.get("product") == product["id"], "换品须重绑素材与声音")
    if interval:
        a, b = interval
        if "allow" in item:
            x, y = span(item["allow"])
            need(x <= a < b <= y, "不在授权区间")
        for pair in item.get("exclude", []):
            x, y = span(pair)
            need(b <= x or a >= y, "碰到禁用区间")


def decisions(shot, board):
    reason = text(shot.get("reason"), "选镜理由")
    need(shot.get("evidence") in ("user", "session_video", "session_audio", "srt", "metadata"),
         "须注明候选证据来源")
    choices = []
    for alt in shot.get("alternatives", []):
        reason_alt = text(alt.get("reason"), "备选差异或排除原因")
        status = alt["status"]
        need(status in ("backup", "excluded"), "备选状态错误")
        ident(alt["src"])
        r = span(alt["range"])
        need(status != "backup" or (alt["src"], r) != (shot["src"], span(shot["range"])),
             "同一片段不能充当自己的备选")
        try:
            source_gate(board["assets"].get(alt["src"], {}), board.get("product"), r)
        except ValueError as e:
            status, reason_alt = "excluded", f"{e}；{reason_alt}"
        choices.append({**alt, "status": status, "reason": reason_alt})
    return dict(id=shot["id"], src=shot["src"], range=shot["range"], evidence=shot["evidence"],
                reason=reason, alternatives=choices, claims=shot.get("claims", []),
                line=shot.get("line"), action=shot.get("action"))


def _boundary(t, fps):
    """Undo only millisecond rounding of a frame edge (not arbitrary sub-frame times)."""
    t = number(t)
    edge = round(t*fps) / fps
    return edge if abs(round(t, 3)-t) < 1e-10 and abs(edge-t) <= .000501 else t


def _sound_windows(shot, fps):
    """Half-open positions on the uncut source clock, in 48 kHz samples."""
    first, last = (frame(t, fps) for t in span(shot["range"]))
    step = st.RATE // fps
    for cue in shot.get("sound", []):
        precise = "sample_at" in cue
        need(not precise or ("at" not in cue and cue.get("locked", False) is False),
             "sample_at 不可与 at 或锁原声混用")
        at = cue.get("sample_at", cue.get("at", [0, last-first]))
        unit = 1 if precise else step
        need(isinstance(at, list) and len(at) == 2 and all(type(t) is int for t in at)
             and 0 <= at[0] < at[1] <= (last-first)*step//unit, "声音区间超出镜头")
        a, b = (first*step + t*unit for t in at)
        start = number(cue.get("start", a/st.RATE if cue["src"] == shot["src"] else 0))
        need(start >= 0, "声音源入点无效")
        yield {**cue, "start": start}, a, b, round(start*st.RATE)


def _check_removed_audio(shot, fps, skipped, bind, assets):
    """Validate even discarded cues. Never infer an edit from quiet audio alone."""
    if not skipped or not shot.get("sound"):
        return
    start, end = (frame(t, fps) for t in span(shot["range"]))
    sounds = []
    for cue, a, b, x in _sound_windows(shot, fps):
        bind(cue["src"], [x/st.RATE, (x+b-a)/st.RATE])
        sounds.append(cue)
    seg = dict(frames=end-start, layers=[dict(kind="media", src=shot["src"], start=start/fps)],
               sound=sounds)
    spec = st.prepare([dict(seg=seg, offset=0)], assets, fps)
    sources = None
    removed = [0] * len(spec["clips"])
    for gap in skipped:
        lo, hi = (round(t*st.RATE) - start*(st.RATE//fps) for t in gap["range"])
        for index, clip in enumerate(spec["clips"]):
            a, b = max(lo, clip["begin"]), min(hi, clip["end"])
            if a >= b:
                continue
            need(not clip["locked"] and clip["track"] not in ("voice", "sfx"),
                 "不能跳过锁定原声、配音或音效，请分段核对")
            removed[index] += b-a
            need(removed[index] < clip["end"]-clip["begin"], "不能无声删除整条声音，请明确移除或重选等待")
            if clip["track"] != "original":
                continue
            # Same decoder and channel layout as the mixer, not sampled timestamps
            # or a mono sum (opposite-phase stereo would cancel).
            if sources is None:
                sources = st._inputs(spec, assets)
            cut = dict(clip, begin=a, end=b, source_sample=clip["source_sample"] + a-clip["begin"])
            peak = 0
            with st._decoder(cut, sources[clip["src"]]) as read_block:
                for t in range(a, b, st.RATE):
                    pcm = read_block(min(st.RATE, b-t))
                    peak = max(peak, abs(int(pcm.min())), abs(int(pcm.max())))
            need(peak == 0, f"{shot['id']} {gap['range']} 等待含原声信号，先核对音频或改剪点")
            gap.setdefault("checked_original", []).append(dict(src=clip["src"], samples=b-a, peak=peak))


def pieces(shot, fps):
    """Split first; only interior, explicitly confirmed invalid waits may disappear."""
    a, b = (frame(x, fps) for x in span(shot["range"]))
    need(a < b, "段落不足一帧")
    need(type(shot.get("protect", False)) is bool, "保护标记须为布尔值")
    cursor = a
    for pause in sorted(shot.get("pauses", []), key=lambda r: r["range"][0]):
        x, y = (frame(v, fps) for v in span(pause["range"]))
        kind = pause["kind"]
        need(kind in ("product", "work", "reading", "emotion", "unknown", "wait"), "未知留白分类")
        need(cursor <= x < y <= b, "留白重复、越界或重叠")
        if cursor < x:
            yield cursor, x, "normal"
        if kind == "wait" and pause.get("confirmed") is True:
            need(not shot.get("protect") and a < x < y < b, "不能删除保护内容或首尾操作")
            yield x, y, "skip"
        else:
            yield x, y, kind
        cursor = y
    if cursor < b:
        yield cursor, b, "normal"


def split_shot(shot, fps, base, product, cursor):
    """All source windows are half-open. Keep sound, captions and motion on the same cut."""
    sid = ident(shot["id"])
    src = ident(shot["src"])
    segments, mapping, skipped = [], [], []
    parts = list(pieces(shot, fps))
    start, end = parts[0][0], parts[-1][1]
    step = st.RATE // fps
    sounds = list(_sound_windows(shot, fps))
    for a, b, kind in parts:
        if kind == "skip":
            skipped.append(dict(shot=sid, src=src, range=[a / fps, b / fps], at_frame=cursor,
                                reason="已明确无效等待，跳时"))
            continue
        k = len(segments) + 1
        name = ident(sid if k == 1 else f"{sid}_{k}")
        seg = dict(id=name, label=shot.get("label", sid), frames=b-a,
                   protect=kind != "normal" or shot.get("protect", False),
                   layers=[dict(kind="media", src=src, start=a / fps, fit="contain")])
        if "avoid" in shot:
            need(all("at" not in r for r in shot["avoid"]), "避让区按整镜指定，请勿混用段内时间")
            seg["avoid"] = shot["avoid"]
        for sound, x, y, source in sounds:
            i, j = max(a*step, x), min(b*step, y)
            if i >= j:
                continue
            unit, field = (1, "sample_at") if "sample_at" in sound else (step, "at")
            cue = {**sound, "start": (source+i-x)/st.RATE, field: [(i-a*step)//unit, (j-a*step)//unit]}
            seg.setdefault("sound", []).append(cue)
        segments.append(seg)
        mapping.append(dict(id=name, src=src, kind=kind, source=[a / fps, b / fps],
                            program_frames=[cursor, cursor+b-a]))
        cursor += b-a

    def place(t, u=None):
        for seg, m in zip(segments, mapping):
            a, b = m["source"]
            if a <= t < b and (u is None or u <= b):
                return seg, a
        raise ValueError(f"{sid} {t}s：锚点、动效或话句越界、跨剪点或被跳过")

    for sound, x, y, _ in sounds:
        if sound["track"] in ("voice", "sfx") or sound.get("locked"):
            need(not any(kind == "skip" and x < b*step and a*step < y for a, b, kind in parts),
                 "不能跳过锁定原声、配音或音效，请分段核对")
    for effect in shot.get("effects", []):
        x, y = span(effect["range"])
        x, y = frame(x, fps), frame(y, fps)
        seg, a = place(x/fps, y/fps)
        need("src" not in effect and "at" not in effect and effect["kind"] not in ("media", "seam"),
             "包装使用无素材图层和源秒 range")
        need(not seg["protect"], "动作、阅读或留白保护段不能叠字或加动效")
        layer = effect.copy()
        del layer["range"]
        layer["at"] = [x-round(a*fps), y-round(a*fps)]
        seg["layers"].append(layer)

    anchors = shot.get("markers", []).copy()
    for cue in cues(base, shot):
        x, y = (_boundary(v, fps) for v in cue["range"])
        if y <= start/fps or x >= end/fps:
            continue
        seg, a = place(x, y)
        check_copy({"line": cue["quote"], "claims": shot.get("claims", [])}, product, cue["id"])
        anchors.append(dict(label=cue["quote"], source_s=x, source="srt", range=[x,y],
                            subtitle_range=cue["subtitle_range"]))
        if shot.get("captions"):
            at = [round((x-a)*fps), round((y-a)*fps)]
            need(at[0] < at[1], f"{cue['id']} 字幕取整后不足一帧")
            seg.setdefault("captions", []).append(dict(text=cue["quote"], at=at))
    need(not shot.get("captions") or any(s.get("captions") for s in segments), "已请求外挂字幕，镜头内没有有效字幕")
    clips = [(*m["source"], m["program_frames"][0]/fps, 1) for m in mapping]
    for mark in anchors:
        label = text(mark.get("label"), "锚点标签")
        t = _boundary(mark["source_s"], fps)
        seg, _ = place(t)
        for field in ("window", "range"):
            if field not in mark:
                continue
            lo, hi = (_boundary(v, fps) for v in span(mark[field]))
            need(lo <= t < hi, f"{sid} {label} 偏离预标窗口")
            need(start/fps <= lo and hi <= end/fps and
                 all(hi <= gap["range"][0] or lo >= gap["range"][1] for gap in skipped),
                 f"{sid} {label} 动作或口播窗口被截断")
        mapped = map_to_program(clips, t)
        need(mapped is not None, f"{label} 已被剪去")
        seg.setdefault("markers", []).append({**mark, "source_s": t, "layer": 0})
        m = next(m for m in mapping if m["id"] == seg["id"])
        anchor = dict(label=label, source_s=t, program_s=mapped, source=mark.get("source", "marker"))
        if "range" in mark:
            anchor["program_range"] = [mapped + (_boundary(v, fps)-t) for v in mark["range"]]
        if "subtitle_range" in mark:
            anchor.update(subtitle_range=mark["subtitle_range"], offset_s=shot.get("srt_offset", 0))
        m.setdefault("anchors", []).append(anchor)
    return segments, mapping, skipped


def compile_story(board, *, base, opening=None):
    from editclock import layout, project_timeline
    board = copy.deepcopy(board)
    base = Path(base)
    mode = board["mode"]
    need(mode in ("reverse", "script", "prompt", "cut"), "需明确交付到哪一步")
    ref = reference_report(board.get("reference", {}), base)
    result = dict(mode=mode, project=None, reference=ref)
    if mode == "reverse":
        need(ref["events"] or ref["paths"], "没有可整理的参考证据")
        return result
    if mode == "prompt" and board.get("reference"):
        need(board.get("understanding") in ("confirmed", "skip_requested", "approved_template"),
             "新参考转提示词前先确认理解，或记录用户明确跳过")
    genre = board["type"]
    need(genre in p.TYPES, "项目类型错误")
    product = board.get("product")
    if genre == "commerce":
        text((product or {}).get("id"), "当前商品 ID")
    if product:
        # Never carry another product's ledger into the target.
        product["facts"] = {k: v for k, v in product.get("facts", {}).items()
                            if v.get("product") == product["id"]}
    default = p.read(p.ROOT / "templates" / f"{genre}.json")
    canvas = board.get("canvas", default["canvas"])
    w, h, fps = canvas
    need([w, h] in ([1080, 1920], [1920, 1080]) and type(fps) == int and fps in (24, 25, 30),
         "需全高清 24/25/30 fps")
    body = board.get("body", [])
    openings = board.get("openings", {})
    need(body or openings, "缺镜头，不自动补素材")
    if openings:
        need(opening in openings or (mode != "cut" and opening is None), "请选择明确的 --opening")
    else:
        need(opening is None, "未提供开场")
    for label, shots in openings.items():
        ident(label)
        need(shots, f"开场 {label} 缺镜")
    variants = {}
    for label, head in (openings or {"body": []}).items():
        sequence = head + body
        preserve_quotes(board, ref, sequence)
        for shot in sequence:
            check_copy(shot, product, ident(shot["id"]))
            if mode == "script":
                need(shot.get("line") or shot.get("action"), "缺脚本内容")
            if mode == "prompt":
                text(shot.get("prompt"), "提示词")
        if head:
            n = sum(b-a for s in head for a, b, k in pieces(s, fps) if k != "skip")
            variants[label] = dict(frames=n, seconds=n / fps,
                lines=[s.get("line", "") for s in head], sources=[s.get("src") for s in head])
    result.update(openings=variants, body_key=key([body, product, canvas]), product=product,
                  quote_changes=board.get("quote_changes", {}))
    if mode != "cut":
        result.update(body=body, drafts=openings, status="仅整理文稿，未生成或剪辑")
        return result
    title = text(board.get("title"), "项目名")
    project = dict(schema=1, title=title, type=genre, canvas=canvas,
                   accent=board.get("accent", default["accent"]), assets={}, audio=None, segments=[])
    need(re.fullmatch(r"#[0-9a-fA-F]{6}", project["accent"]), "主题色应为 #RRGGBB")
    need(not board.get("audio"), "请将声音明确绑定到镜头 sound，避免跳时后全片音轨错位")
    inspected, decisions_log, timeline, skips, rows = {}, [], [], [], []
    reference_files = {local(base, name) for name in ref["paths"].values()}

    def bind_source(src, bounds):
        item = board["assets"].get(ident(src), {})
        source_gate(item, product, bounds)
        if src not in inspected:
            file = local(base, item["path"])
            need(file not in reference_files, "参考文件不能复用为成片素材")
            sha = p.digest(file)
            need(item.get("sha256", sha) == sha, f"{src} 与给定的素材指纹不一致")
            inspected[src] = dict(path=file, sha256=sha, **p.media_info(file))
            project["assets"][src] = {**item, "path": file.as_posix(), "sha256": sha}

    cursor = 0
    head_len = len(openings.get(opening, []))
    body_start = None
    for index, shot in enumerate(openings.get(opening, []) + body):
        if index == head_len:
            body_start = len(rows)
        decisions_log.append(decisions(shot, board))
        segments, mapping, skipped = split_shot(shot, fps, base, product, cursor)
        _check_removed_audio(shot, fps, skipped, bind_source, inspected)
        timeline.extend(mapping)
        skips.extend(skipped)
        for seg, m in zip(segments, mapping):
            bind_source(m["src"], m["source"])
            for cue in seg.get("sound", []):
                at, unit = (cue["sample_at"], st.RATE) if "sample_at" in cue else (cue["at"], fps)
                a, b = at
                bounds = [cue["start"], cue["start"] + (b-a)/unit]
                bind_source(cue["src"], bounds)
                m.setdefault("sound", []).append(dict(track=cue["track"], src=cue["src"], source=bounds,
                    program_samples=[cursor*(st.RATE//fps) + t*(st.RATE//unit) for t in at]))
            layout(copy.deepcopy(seg), canvas, False)
            p.validate(seg, canvas, inspected)
            rows.append(dict(seg=seg, offset=cursor))
            project["segments"].append(seg)
            cursor += seg["frames"]
    need(len({s["id"] for s in project["segments"]}) == len(rows), "段 ID 重复，请更换")
    project_timeline(rows, canvas, inspected)
    if any(r["seg"].get("sound") for r in rows):
        clips = st.prepare(rows, inspected, fps)["clips"]
        # The mixer suppresses voice whenever original is active. Reject accidental
        # loss of narration here instead of shipping an apparently aligned marker.
        last = {}
        for clip in clips:
            track = clip["track"]
            if track in ("original", "voice"):
                other = "voice" if track == "original" else "original"
                need(last.get(other, 0) <= clip["begin"], "原声与配音重叠会静音配音，请确认主轨与时段")
                last[track] = clip["end"]
    body_ids = {s["src"] for s in body} | {t["src"] for s in body for t in s.get("sound", [])}
    result["body_key"] = key([result["body_key"], {i: inspected[i]["sha256"] for i in body_ids},
                              project["accent"], project["segments"][body_start:] if body else []])
    pending = [dict(id=r["id"], src=r["src"], source=r["source"], program_frames=r["program_frames"],
                    issue="留白未知或等待未确认，已完整保留，请复核")
               for r in timeline if r["kind"] in ("unknown", "wait")]
    for part in timeline:
        for mark in part.get("anchors", []):
            if "subtitle_range" not in mark:
                continue
            lo, hi = (round(t*st.RATE) for t in mark["program_range"])
            if not any(c["track"] in ("voice", "original") and c["program_samples"][0] < hi
                       and c["program_samples"][1] > lo for c in part.get("sound", [])):
                pending.append(dict(id=part["id"], source=mark["subtitle_range"],
                                    program=mark["program_range"], offset_s=mark["offset_s"],
                                    issue="字幕区间没有重叠的配音或原声轨，未自动移轴，请核对"))
    result.update(opening=opening, decisions=decisions_log, timeline=timeline, skipped=skips, pending=pending,
                  frames=cursor, review="仅编译及技术预检，画面、原声和文案待人审")
    project["initial_assembly"] = {k: v for k, v in result.items() if k != "project"}
    result["project"] = project
    return result


def cli(argv):
    parser = argparse.ArgumentParser(prog="director.cmd storyboard")
    parser.add_argument("id", type=ident)
    parser.add_argument("story")
    parser.add_argument("--opening")
    parser.add_argument("--pitch")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    path = local(Path.cwd(), args.story)
    need(path.suffix.lower() == ".json", "请指定本机故事板 JSON")
    result = compile_story(p.read(path), base=path.parent, opening=args.opening)
    project = result.pop("project")
    if project and not args.check:
        if args.pitch or project["type"]=="tutorial":
            from planning import load
            load(args.id,args.pitch,project["type"])
        from director import project_folder
        folder = project_folder(args.id)
        folder.mkdir(parents=True, exist_ok=False)
        p.save(folder / "project.json", project)
        result["created"] = str(folder / "project.json")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
