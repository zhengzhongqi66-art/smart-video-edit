"""Index a read-only reference folder. Never imports clips into an editing project."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
AUDIO = {".wav", ".mp3", ".aac", ".flac", ".m4a", ".ogg"}
DOCS = {".md", ".txt", ".docx", ".pdf", ".xlsx", ".csv", ".json"}
DOC_NAME = re.compile(r"反推|拆解|分镜|台词|口播|字幕|脚本|文案|镜头表|storyboard|transcript|breakdown", re.I)
SECRET = re.compile(r"password|credential|secret|token|api.?key|private.?key|密钥|密码|凭证|令牌", re.I)
OPENING = re.compile(r"片头|开场|开头|钩子|opening|hook|intro", re.I)
SRT_TIME = re.compile(rb"(?m)^[ \t]*(\d{1,3}):(\d\d):(\d\d)[,.](\d{3})[ \t]+-->[ \t]+(\d{1,3}):(\d\d):(\d\d)[,.](\d{3})")


def _local(path):
    p = Path(path).expanduser()
    if str(p).startswith(("//", "\\\\")):
        raise ValueError("需要本机路径")
    return p.resolve()


def _linked(p):
    return p.is_symlink() or bool(getattr(p.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _time(groups):
    h, m, s, ms = map(int, groups)
    return 3600*h + 60*m + s + ms/1000


def _subtitle(p):
    if p.stat().st_size > 8_000_000:
        return {"status": "subtitle_over_size_limit"}
    data = p.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        data = data.decode("utf-16").encode("utf-8")
    spans = [(_time(m.groups()[:4]), _time(m.groups()[4:])) for m in SRT_TIME.finditer(data)]
    return {"status": "timecodes_only" if spans else "no_readable_timecodes",
            "cue_count": len(spans), "start_s": min((a for a, _ in spans), default=None),
            "end_s": max((b for _, b in spans), default=None),
            "invalid_spans": sum(b <= a for a, b in spans)}


def _seconds(s):
    try:
        n = float(s)
        return n if math.isfinite(n) and n >= 0 else None
    except (TypeError, ValueError):
        return None


def _probe(exe, path):
    # Decoder metadata only: exclude playlists, remote protocols and user-supplied commands.
    args = [exe, "-v", "error", "-protocol_whitelist", "file", "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav,mp3,aac,flac,ogg",
            "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate,"
            "time_base,duration,start_time,sample_rate,channels,nb_frames:stream_side_data=rotation:"
            "stream_disposition=attached_pic:format=duration", "-of", "json", "-i", str(path)]
    m = json.loads(subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=25))
    streams = m.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video" and
                  not s.get("disposition", {}).get("attached_pic")), {})
    audios = [s for s in streams if s["codec_type"] == "audio"]
    duration = _seconds(m.get("format", {}).get("duration"))
    selected = video or (audios[0] if audios else {})
    info = dict(status="metadata_only" if selected else "no_media_stream",
                duration_s=_seconds(selected.get("duration")) or duration,
                container_duration_s=duration, audio_tracks=audios,
                time_base=selected.get("time_base"))
    if video:
        rot = next((x["rotation"] for x in video.get("side_data_list", []) if "rotation" in x), 0)
        w, h = video["width"], video["height"]
        if abs(rot) % 180 == 90:
            w, h = h, w
        ratio = Fraction(w, h)
        info.update(width=w, height=h, rotation=rot, codec=video.get("codec_name"),
                    aspect=f"{ratio.numerator}:{ratio.denominator}", fps=video.get("avg_frame_rate"),
                    frames=video.get("nb_frames"))
    return info


def _inventory(root):
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("本地缺少 ffprobe，不自动下载")
    items, dirs, skipped = [], set(), Counter()
    def visit(folder):
        for p in sorted(folder.iterdir(), key=lambda f: f.name.casefold()):
            if p.name.startswith(".") or SECRET.search(p.name) or _linked(p):
                skipped["excluded"] += 1
                continue
            if p.is_dir():
                dirs.add(p.relative_to(root))
                visit(p)
                continue
            ext = p.suffix.lower()
            if p.is_file() and ext in VIDEO | AUDIO | DOCS | {".srt"}:
                items.append(p.relative_to(root))
            else:
                skipped["archive" if ext in {".zip", ".7z", ".rar"} else "other"] += 1
    visit(root)
    media = [p for p in items if p.suffix.lower() in VIDEO | AUDIO]
    names = {p.with_suffix("") for p in media}
    cache, records = {}, {}
    for p in items:
        ext = p.suffix.lower()
        if ext in DOCS and not (DOC_NAME.search(p.stem) or p.with_suffix("") in names):
            skipped["unrelated_document"] += 1
            continue
        kind = ("video" if ext in VIDEO else "audio" if ext in AUDIO else
                "subtitle" if ext == ".srt" else "document")
        f = root / p
        before = f.stat()
        digest = _digest(f)
        if digest not in cache:
            try:
                cache[digest] = (_probe(exe, f) if kind in {"video", "audio"} else
                                 _subtitle(f) if kind == "subtitle" else {"status": "linked_only"})
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, ZeroDivisionError):
                cache[digest] = {"status": "probe_failed"}
        after = f.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise ValueError("素材在清点期间发生变化，请重试。")
        key = hashlib.sha256(p.as_posix().encode("utf8")).hexdigest()[:8]
        records[p] = dict(id=f"r{digest[:12]}-{key}", path=p.as_posix(), kind=kind,
                          sha256=digest, bytes=before.st_size, use="analysis_only",
                          allowed_in_final=False, **cache[digest])
    return records, dirs, skipped


def _link(records, dirs):
    videos = {p: item for p, item in records.items() if item["kind"] == "video"}
    count = Counter(p.parent for p in videos)
    for p, movie in videos.items():
        base = p.with_suffix("")
        movie["same_name_directory"] = base.as_posix() if base in dirs else None
        movie["evidence"] = []
        for q, record in records.items():
            kind = record["kind"]
            if p == q or kind == "video":
                continue
            if q.with_suffix("") == base:
                reason = "same_stem"
            elif q.parent == base:
                reason = "same_name_directory"
            elif q.parent == p.parent and kind == "document":
                reason = "folder_document"
            elif q.parent == p.parent and count[p.parent] == 1 and kind in {"subtitle","audio"}:
                reason = "only_video_in_folder"
            else:
                continue
            link = dict(id=record["id"], kind=kind, path=record["path"], basis=reason,
                        alignment="unverified")
            end = record.get("end_s") if kind == "subtitle" else record.get("duration_s")
            if end is not None and movie.get("duration_s") is not None:
                link["end_delta_s"] = round(end - movie["duration_s"], 6)
            movie["evidence"].append(link)
    groups = defaultdict(list)
    for p, record in videos.items():
        if OPENING.search(p.stem):
            groups["直接命名的开场"].append(record["id"])
        elif any(OPENING.search(part) for part in p.parent.parts):
            groups["开场目录候选：" + p.parent.as_posix()].append(record["id"])
    return [dict(label=key, member_ids=ids, basis="path_only", confirmed=False)
            for key, ids in groups.items()]


def _safe(text):
    return html.escape(text).replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;").replace("\n", " ")


def _sheet(index):
    assets = index["assets"]
    labels = {a["id"]: _safe(a["path"]) for a in assets}
    lines = ["# 参考片入库｜反推与创作工作表", "",
             "仅做文件与时间码清点，未观看、未听音、未转写。参考片和旁证只供分析，不对接出片。路径相对用户指定的参考根目录。", "",
             "## 开场候选（按命名分组，关系待确认）", ""]
    for group in index["opening_groups"]:
        lines.append("- " + _safe(group["label"]) + "：" + "、".join(
            f"[{labels[k]}](#{k})" for k in group["member_ids"]))
    lines += ["", "目录名不能证明内容相同、已获授权或可共用正文。独立确认每个片头的主体、尾帧、接话点和正文对应关系。",
              "", "## 反推记录｜一镜一行，可复制续填", "",
              "| 参考 ID / 源起止 | 已核画面事实（景别、人物、手、商品、数量、动作与反应） | 实听原话 / 停顿与声源 | 旁证 ID、时间码与冲突 | 推断（吸引点、动机、购买引导） | 未确认点 |",
              "|---|---|---|---|---|---|","| 待定位 | 未阅 | 未听 | 待核 | 待分析 | 待确认 |", "",
              "## 创作交接｜仅按明确要求填写，先确认叙事", "",
              "| 开场版本 / 对标 ID | 保留结构与动作 | 替换的人物与新品 | 新品事实来源、价量和活动 | 原话取舍、接正文位置、声音 | 缺镜 / 待确认 |",
              "|---|---|---|---|---|---|", "| 待定 | — | — | 未提供不展示 | — | — |", "",
              "## 文件定位", "", "同名仅表示候选关联。Δ = 独立音频时长或末条字幕结束时间 − 视频流时长；正值代表超出，不能据此直接截断或移轴。", "",
              "| 定位 ID | 相对路径 | 时长 / 画幅 / 帧率或字幕时间 | 旁证（未核对齐） |", "|---|---|---|---|"]
    for a in assets:
        k = a["id"]
        spec = []
        if a.get("duration_s") is not None:
            spec.append(f"{a['duration_s']:.3f}s")
        if "width" in a:
            spec.append(f"{a['width']}×{a['height']} · {a['fps']} fps")
        if a.get("cue_count"):
            spec.append(f"{a['cue_count']} 条 · {a['start_s']:.3f}–{a['end_s']:.3f}s")
        if not spec:
            spec.append("文档仅登记" if a["kind"]=="document" else "待核")
        side = []
        for link in a.get("evidence", []):
            lid = link["id"]
            delta = f" Δ{link['end_delta_s']:+.3f}s" if "end_delta_s" in link else ""
            side.append(f"[{labels[lid]}](#{lid}){delta}")
        if a.get("same_name_directory"):
            side.append("同名目录：" + _safe(a["same_name_directory"]))
        lines.append(f'| <a id="{k}"></a>{k} | {labels[k]} | {" · ".join(spec)} | {"；".join(side) or "—"} |')
    return "\n".join(lines)+"\n"


def build(root, out):
    root, out = _local(root), _local(out)
    if not root.is_dir() or out.is_relative_to(root) or root.is_relative_to(out):
        raise ValueError("参考目录必须存在，且输入与输出目录需互不包含")
    records, dirs, ignored = _inventory(root)
    groups = _link(records, dirs)
    assets = list(records.values())
    index = dict(schema="reference-index/v1", use="analysis_only", allowed_in_final=False,
                 review="not_watched_or_listened", evidence_policy="unverified_path_association",
                 counts=dict(Counter(a["kind"] for a in assets)), ignored=dict(ignored),
                 unique_contents=len({a["sha256"] for a in assets}),
                 opening_groups=groups, assets=assets)
    files = {"index.json": json.dumps(index, ensure_ascii=False, indent=2)+"\n",
             "反推与创作.md": _sheet(index)}
    out.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        dest = out / name
        if dest.exists() and (_linked(dest) or dest.read_bytes() != body.encode("utf8")):
            raise FileExistsError("目录已有差异版本或已填写工作表，请指定新输出目录")
    for name, body in files.items():
        dest = out / name
        if not dest.exists():
            with dest.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(body)
        if dest.read_bytes() != body.encode("utf8"):
            raise OSError("索引写入校验失败")
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="参考片只读入库，不进入成片")
    parser.add_argument("root")
    parser.add_argument("out")
    args = parser.parse_args()
    result = build(args.root, args.out)
    print(json.dumps({"counts":result["counts"], "opening_groups":[len(g["member_ids"]) for g in result["opening_groups"]],
                      "failed":sum(a["status"]=="probe_failed" for a in result["assets"])}))
