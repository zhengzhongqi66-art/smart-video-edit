"""Compile measured source matches to a local trial. Never read or render the reference."""
from bisect import bisect_right
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from director import project_folder
import inventory
import pipeline as p
from pipeline import need, ident
from soundtrack import RATE


def _seconds(v):
    need(type(v) in (int, float) and math.isfinite(v) and v >= 0, "需要有效的非负时间")
    return v


def _span(pair):
    a, b = pair
    need(_seconds(a) < _seconds(b), "区间为空或次序错误")
    return a, b


def _asset(root, item, ref_sha):
    relative = Path(item["path"])
    need(not relative.drive and not relative.root and ".." not in relative.parts
         and ":" not in str(relative), "素材须为源目录内的相对路径")
    need(item.get("role", "source") == "source" and item.get("use") != "analysis_only"
         and item.get("confirmed", True) is True and item.get("allowed_in_final", True) is True
         and not item.get("packaging_issue"), "参考、禁止或未确认素材不可用于试剪")
    path = root
    for part in relative.parts:
        need(not inventory.REFERENCE.search(part) and part.casefold() not in inventory.SKIP,
             "参考或禁用素材不可用于试剪")
        path /= part
        need(not inventory._redirected(path.lstat()), "不跟随素材重定向")
    path = p.local(root, item["path"])
    need(path.is_relative_to(root) and path.suffix.lower() in p.motion.VIDEO | p.AUDIO,
         "只接受源目录内的视频或音频")
    sha = p.digest(path)
    need(sha != ref_sha, "对标文件只供分析，不能回填")
    need(sha == item["sha256"], "匹配后素材已改变，请重新对位")
    # confirmed grants this local trial only; it is not an approval or publication right.
    return dict(path=path.as_posix(), role="source", confirmed=True, sha256=sha, scope="trial_only")


def _clock(path):
    # A non-grid -ss rounds forward. Seek just BEFORE the presentation timestamp
    # of the frame that contains the requested source time, also for VFR/B-frames.
    cmd = ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
           "-format_whitelist", inventory.FORMATS, "-select_streams", "v:0",
           "-show_entries", "packet=pts_time:stream=start_time:format=start_time",
           "-of", "json", str(path)]
    data = json.loads(subprocess.check_output(cmd, timeout=120))
    pts = sorted({float(x["pts_time"]) for x in data["packets"] if "pts_time" in x})
    need(pts, "源帧时间不可核实")
    origin = float(data["streams"][0].get("start_time", pts[0]))
    shift = origin - float(data["format"].get("start_time", origin))
    grid = [max(0., t-origin) for t in pts if t >= origin-.000001]
    need(grid and grid[0] < .001, "不能确定首帧时间")
    return grid, shift


def _pictures(parts, duration, fps, assets, meta, checks):
    clock, segments, rows = {}, [], []
    prev = 0.
    for index, part in enumerate(parts, 1):
        sid, src = f"cut{index:03}", part["src"]
        a, b = _span(part["program"])
        need(abs(a-prev) <= 1e-6 and b <= duration+1e-6, "画面缺口、交叠或超出节目")
        first, last = round(a*fps), round(b*fps)
        need(first < last, "片段不足一帧，不能无声删去")
        x, y = _span(part["source"])
        limit = meta[src]["duration"]
        need(limit and x < limit and y <= limit+.001, f"{sid} 画面源区间越界")
        if src not in clock:
            clock[src] = _clock(assets[src]["path"])
        grid, shift = clock[src]
        k = bisect_right(grid, x + 1e-6)-1
        need(k >= 0, f"{sid} 找不到可用源帧")
        pts = grid[k]
        pad = min(.0001, (pts-grid[k-1])/4) if k else 0
        seek = round(max(0, pts+shift-pad), 6)
        length = (last-first)/fps
        rate=part.get("measured_rate",1.)
        need(.75<=rate<=1.28 and (part["status"]=="retime")==("measured_rate" in part),
             "缺少实测速度或变速超出范围")
        if part["status"]=="retime":
            need(part.get("score",0)>=.85 and part.get("alignment_p90_frames",100)<=3,
                 "画面速度证据不足")
        available = min(y-pts, limit-pts, limit-seek)/rate
        shortage = max(0., length-available)
        raw_short = max(0., b-a-(y-x)/rate, _seconds(part.get("duration_shortfall_s", 0)))
        need(max(shortage, raw_short) < .100-1e-9 and shortage <= .01*length+1e-8
             and raw_short <= .01*(b-a)+1e-6, f"{sid} 画面短缺超过约束，禁止冻帧或大幅变速补齐")
        speed = rate * (1. if shortage < 1e-6 else max(.99, available/length))
        label = f"同源试剪 {index:02}"
        layer = dict(kind="media", src=src, start=seek, speed=speed, fit="contain")
        segments.append(dict(id=sid, label=label, frames=last-first, layers=[layer]))
        rows.append(dict(id=sid, src=src, status=part["status"], program=[a,b],
                         frames=[first,last], source=[x,y], seek_s=seek, first_pts_s=pts,
                         picture_speed=speed, score=part.get("score"),
                         alignment_p90_frames=part.get("alignment_p90_frames"),
                         delta_ms=[round(1000*(first/fps-a),3), round(1000*(last/fps-b),3)],
                         source_delta_ms=round((pts-x)*1000,3)))
        if part["status"] == "check":
            checks.append(dict(id=sid, program=[a,b], issue="画面对位不确定，核对源镜头与剪点"))
        if "measured_rate" in part:
            checks.append(dict(id=sid, program=[a,b], issue="按源帧轨迹拟合画面变速，声音独立，不随动",speed=speed))
        elif speed != 1:
            checks.append(dict(id=sid, program=[a,b], issue="仅画面轻微慢放，声音未变速", speed=speed))
        prev = b
    need(segments and abs(prev-duration) <= 1e-6, "画面未覆盖参考片尾，不补参考画面")
    return segments, rows


def _sound(data, duration, fps, meta, segments, picture):
    """Preserve waveform offsets independently of the frame clock, including split cues."""
    step = RATE // fps
    total = sum(s["frames"] for s in segments)*step
    windows, gaps, offsets = [], [], []
    previous, cursor = 0., 0
    need(abs(data.get("duration", duration)-duration) <= 1e-6, "声音计划对应另一时长")
    holes = [_span(pair) for pair in data.get("gaps", [])]
    for span in data.get("spans", []):
        src = span["src"]
        a, b = _span(span["program"])
        x, y = _span(span["source"])
        need(previous <= a and b <= duration+1e-6 and abs((y-x)-(b-a)) < 1/RATE,
             "声音剪点交叠、越界或需要变速")
        need(all(a >= v or b <= u for u,v in holes), "匹配音轨不能覆盖标明的空缺")
        previous = b
        limit = meta[src]["audio"]
        need(limit and y <= limit+1/RATE, f"{src} 声音源区间越界")
        start = round(x*RATE)
        lo = round(a*RATE)
        hi = min(round(b*RATE), total, lo+round(limit*RATE)-start, lo+round(y*RATE)-start)
        if hi <= lo:
            continue
        if lo > cursor:
            gaps.append([cursor/RATE, lo/RATE])
        cursor = hi
        windows.append(dict(src=src, program=[lo/RATE,hi/RATE], samples=[lo,hi],
                            source=[start/RATE,(start+hi-lo)/RATE], confidence=span.get("confidence")))
        for seg, row in zip(segments, picture):
            first, last = (t*step for t in row["frames"])
            left, right = max(first,lo), min(last,hi)
            if left >= right:
                continue
            source = (start+left-lo)/RATE
            seg.setdefault("sound", []).append(dict(track="original", src=src, start=source,
                sample_at=[left-first,right-first], gain_db=0, locked=False))
            delta = None
            if src == row["src"]:
                delta = [round(1000*((start+t-lo)/RATE-row["first_pts_s"]-
                               (t-first)/RATE*row["picture_speed"]),3) for t in (left,right)]
            offsets.append(dict(id=seg["id"], program=[left/RATE,right/RATE], picture=row["src"],
                                sound=src, audio_minus_picture_ms=delta))
    if cursor < total:
        gaps.append([cursor/RATE, total/RATE])
    return windows, gaps, offsets


def _reuse(rows,version_ref,reference_sha):
    from delivery import verify
    from meter import event
    from shutil import copyfile
    source,version=map(ident,version_ref)
    base=project_folder(source)
    prior=base/"versions"/version
    old=p.read(prior/"project.json")
    need(old.get("conform",{}).get("reference_sha256")==reference_sha,"不能跨对标版本借用画面")
    verify(base,version)
    keys={s["source"] for s in p.read(prior/"result.json")["segments"]}
    count=0
    for entry in rows:
        key=entry["key"]
        if key not in keys or entry["file"].exists():continue
        before=p.cache_entry(base,key,"mp4")
        need(before["hit"] and before["file"].resolve().is_relative_to(base),"旧版缓存校验失败")
        expected=p.read(before["file"].with_suffix(".json"))["sha256"]
        def copy(target):
            copyfile(before["file"],target)
            need(p.digest(target)==expected,"复制旧版缓存时内容发生改变")
        p.cache_write(entry,copy)
        count+=1
        event("reuse_cache",segment=entry["seg"]["id"],copied_bytes=entry["file"].stat().st_size)
    return count


def create(pid, root, report, kind="commerce", *, headroom_db=0, reuse=None):
    """Compile and preflight only a NEW authorized trial; no rendering or adoption."""
    dest = project_folder(ident(pid))
    need(not dest.exists() and not dest.is_symlink(), "项目已存在，不覆盖")
    root = inventory._root(root).resolve()
    need(not root.is_relative_to(dest) and not dest.is_relative_to(root), "源目录与项目须独立")
    need(kind in p.TYPES and report["status"] in ("analyzed", "picture_map"), "类型无效或无同源匹配")
    need(report.get("reference_use") == "analysis_only" and
         re.fullmatch("[0-9a-f]{64}", report["reference_sha256"]), "缺少可核验的分析用参考标识")
    ref = report["reference"]
    duration = _seconds(ref["duration"])
    need(duration > 0 and min(ref["width"], ref["height"], ref["fps"]) > 0, "参考片参数无效")
    fps = 30 if ref["fps"] >= 27.5 else 25
    canvas = [1080,1920,fps] if ref["height"] > ref["width"] else [1920,1080,fps]
    need(all(x.get("src") and x.get("status") in ("match","check","retime") for x in report["parts"]),
         "存在未匹配画面缺口，不能用参考片补齐")
    need(not ref["audio"] or isinstance(report.get("sound"), dict), "参考片有声，需先完成独立音轨匹配")
    audio = report.get("sound", {})
    need(ref["audio"] or not audio.get("spans"), "无声参考不能自动加音轨")
    refs = {ident(x["src"]) for x in [*report["parts"], *audio.get("spans", [])]}
    need(refs <= report["sources"].keys(), "未登记的素材 ID")
    assets = {k:_asset(root, report["sources"][k], report["reference_sha256"]) for k in sorted(refs)}
    meta = {k:p.media_info(Path(v["path"])) for k,v in assets.items()}
    review = []
    segments, picture = _pictures(report["parts"], duration, fps, assets, meta, review)
    windows, gaps, offsets = _sound(audio, duration, fps, meta, segments, picture)
    need(0<=headroom_db<=6,"统一电平预留范围无效")
    if headroom_db and windows:
        for seg in segments:
            for cue in seg.get("sound",[]):cue["gain_db"]=-headroom_db
        review.append(dict(issue="匹配原声仅统一降低电平，防转码削波",gain_db=-headroom_db))
    if ref["audio"] and gaps:
        review.append(dict(issue="声音未匹配区间留空，不用参考音轨填补", program=gaps))
    if not ref["audio"]:
        gaps = []
    frames = sum(s["frames"] for s in segments)
    timing = dict(reference_s=duration, output_s=frames/fps, delta_ms=round(1000*(frames/fps-duration),3),
                  picture=picture, sound=windows, gaps=gaps, av_offsets=offsets, sample_rate=RATE,
                  note="按参考绝对时间取最近画帧；原声按独立采样位拼接，空缺不补。偏差为同源音频减画面源秒的毫秒值，异源不可比较。")
    description = dict(status="trial_plan", human_approved=False, expects_audio=ref["audio"], reference_sha256=report["reference_sha256"],
                       timing=timing, review=review, notice="仅技术定位，未验证动作、听感、授权范围及商品事实，不等于已审片或定版。")
    project = dict(schema=1, project_id=pid, title="同源对标试剪 "+pid, type=kind, canvas=canvas,
                   accent="#ffc978", assets=assets, audio=None, segments=segments, conform=description)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".conform-") as temp:
        staged = Path(temp)/"project"
        staged.mkdir()
        p.save(staged/"project.json", project)
        p.bind(staged, project)
        rows, mix, _, count = p.plan(staged, p.read(staged/"project.json"))
        need(count == frames and len(rows) == len(segments) and bool(mix) == bool(windows), "试剪计划回读不一致")
        if reuse:
            description["reuse"]=dict(project=reuse[0],version=reuse[1],
                segments=_reuse(rows,reuse,report["reference_sha256"]))
            p.save(staged/"project.json",project)
        need(not dest.exists() and not dest.is_symlink(), "项目已被占用")
        staged.rename(dest)
    return dict(project=(dest/"project.json").as_posix(), id=pid, frames=frames, fps=fps,
                seconds=frames/fps, **description)
