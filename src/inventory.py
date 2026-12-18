"""Read-only measurements for new source media, never an authorization or edit.

scan(root) returns relative paths and content IDs. Ranges are seconds, half-open
and local to the selected stream. Long takes have explicit unsampled gaps.
Pixels and decoded audio are processed in memory only and never returned.
"""
from collections import Counter
from fractions import Fraction
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess as sp

import cv2
import numpy as np
from PIL import Image

from references import AUDIO, VIDEO, SECRET, SRT_TIME, _digest, _probe, _time

IMAGES = {".jpg", ".jpeg", ".webp", ".png", ".bmp"}
EXTS = VIDEO | AUDIO | IMAGES | {".srt"}
UNAPPROVED = {"草稿", "待确认", "未授权", "禁止使用", "仅供参考"}
SKIP = UNAPPROVED | {"__pycache__", "node_modules", "venv", "cache", "caches", "tmp", "temp",
        "versions", "usage", "build", "dist", "renders", "outputs", "output",
        "system volume information", "$recycle.bin", "备份", "缓存", "临时文件"}
REFERENCE = re.compile(r"参考|对标|竞品|(?:^|[ ._-])(?:refs?|references?|benchmarks?)(?:$|[ ._\d-])", re.I)
FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav,mp3,aac,flac,ogg"
SAMPLE_FPS = 5
AUDIO_RATE = 8000
PROBE_ERRORS = (OSError, ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError,
                sp.SubprocessError, Image.DecompressionBombError, cv2.error)


def _redirected(info):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _root(value):
    raw = os.fspath(value)
    if (raw.startswith(("//", "\\\\")) or ":" in re.sub(r"^[a-zA-Z]:[/\\]", "", raw)
            or ".." in Path(raw).parts):
        raise ValueError("只接受本机素材目录，不接受协议、共享路径或上级跳转")
    root = Path(raw).absolute()
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) == 4:
            raise ValueError("不能扫描网络映射盘")
    if root == root.parent or any(REFERENCE.search(p) or p in UNAPPROVED for p in root.parts):
        raise ValueError("请指定可剪源素材目录；参考片请单独索引")
    for p in (*reversed(root.parents), root):
        info = p.lstat()
        if _redirected(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("只允许普通本机目录，不跟随目录链接或重定向")
    return root


def _walk(folder, ignored):
    for p in folder.iterdir():
        if p.name.startswith((".", "~", "$")) or p.name.casefold() in SKIP or SECRET.search(p.name):
            ignored["excluded"] += 1
            continue
        if REFERENCE.search(p.name):
            ignored["reference"] += 1
            continue
        try:
            info = p.lstat()
            if (_redirected(info) or getattr(info, "st_file_attributes", 0) &
                    (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_OFFLINE)):
                ignored["excluded"] += 1
            elif stat.S_ISDIR(info.st_mode):
                yield from _walk(p, ignored)
            elif stat.S_ISREG(info.st_mode) and p.suffix.lower() in EXTS:
                yield p, info
            else:
                ignored["other"] += 1
        except OSError:
            ignored["unreadable"] += 1


def _windows(seconds):
    if not seconds or seconds <= 0:
        return []
    if seconds <= 24:
        return [(0.0, seconds)]
    return [(a, 6.0) for a in (0.0, (seconds - 6) / 2, seconds - 6)]


def _decode(ff, path, start, length, video):
    args = [ff, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
            "-format_whitelist", FORMATS, "-threads", "2", "-filter_threads", "1", "-ss", str(start),
            "-i", str(path), "-t", str(length), "-sn", "-dn"]
    if video:
        args += ["-map", "0:V:0", "-an", "-vf",
                 f"setpts=PTS-STARTPTS,fps={SAMPLE_FPS}:round=up:eof_action=pass,scale=64:36:flags=area",
                 "-frames:v", str(math.ceil(length * SAMPLE_FPS)), "-pix_fmt", "rgb24", "-f", "rawvideo"]
    else:
        args += ["-map", "0:a:0", "-vn", "-ar", str(AUDIO_RATE), "-ac", "2", "-f", "s16le"]
    raw = sp.check_output(args + ["pipe:1"], stderr=sp.DEVNULL, timeout=45)
    if not raw:
        raise ValueError("empty decode")
    if video:
        return np.frombuffer(raw, np.uint8).reshape(-1, 36, 64, 3)
    return np.frombuffer(raw, "<i2").reshape(-1, 2)


def _runs(flags, start, step, minimum):
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False]))
    return [[round(start + a * step, 6), round(start + b * step, 6)]
            for a, b in edges.reshape(-1, 2).tolist() if (b - a) * step >= minimum]


def _motion(data, start, record):
    # RGB, not just luma: a palette change may be a cut even at matched luma.
    diff = np.array([cv2.absdiff(a, b).mean() for a, b in zip(data, data[1:])]) / 255
    for i in np.flatnonzero(diff >= .16).tolist():
        record["cuts"].append(round(start + (i + 1) / SAMPLE_FPS, 6))
    record["still_ranges"].extend(_runs(diff <= .006, start, 1 / SAMPLE_FPS, .6))


def _volume(data, start, record):
    block = AUDIO_RATE // 10
    if len(data) < block:
        return
    x = data[:len(data) // block * block].reshape(-1, block, 2).astype(np.float32) / 32768
    # Use the louder channel rather than cancelling opposite-phase tracks.
    power = np.max(np.mean(x * x, axis=1), axis=1)
    levels = 10 * np.log10(np.maximum(power, 1e-12))
    threshold = max(-45., min(-28., float(np.percentile(levels, 85)) - 24))
    record["quiet_ranges"].extend(_runs(levels <= threshold, start, .1, .4))
    record["volume_windows"].append(dict(start=round(start, 6), threshold_dbfs=round(threshold, 2),
                                         peak_dbfs=round(20 * math.log10(max(float(np.abs(x).max()), 1e-6)), 2)))


def _sample(ff, path, record, video, full=False):
    duration = record["duration" if video else "audio"]
    ranges = record["decode_ranges" if video else "audio_decode_ranges"]
    rate = SAMPLE_FPS if video else AUDIO_RATE
    windows=_windows(duration)
    if full and video and duration>24:
        # One sample of overlap catches a transition exactly on a chunk boundary.
        windows=[(max(0,t-1/rate),min(duration,t+24)-max(0,t-1/rate))
                 for t in range(0,math.ceil(duration),24)]
    for start, length in windows:
        try:
            data = _decode(ff, path, start, length, video)
            (_motion if video else _volume)(data, start, record)
            measured = len(data) / rate
            ranges.append([round(start, 6), round(start + min(length, measured), 6)])
            if length - measured <= (1 / rate if video else .04):
                continue
        except PROBE_ERRORS:
            pass
        record["issues"].append({"stream": "video" if video else "audio",
                                 "window": [round(start, 6), round(start + length, 6)],
                                 "reason": "incomplete_decode"})


def _seconds(value, default=None):
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else default
    except (ValueError, TypeError):
        return default


def _av(path, item, tools, full=False):
    info = _probe(tools["ffprobe"], path)
    audio = info["audio_tracks"]
    if "width" in info:
        dims = [info["width"], info["height"]]
        rot = info["rotation"]
        fraction = info.get("fps")
        try:
            fps = _seconds(Fraction(fraction))
        except (TypeError, ValueError, ZeroDivisionError):
            fps = None
        item.update(kind="video", dims=dims, coded_dims=dims[::-1] if abs(rot) % 180 == 90 else dims,
                    rotation=rot, fps=fps, fps_fraction=fraction, codec=info.get("codec"))
    elif audio:
        item["kind"] = "audio"
    else:
        raise ValueError("missing media stream")
    item.update(duration=info["duration_s"], audio_tracks=audio, time_base=info["time_base"])
    if audio:
        item["audio"] = _seconds(audio[0].get("duration"), info["container_duration_s"])
    if not item["duration"]:
        raise ValueError("duration unavailable")
    if item["kind"] == "video":
        _sample(tools["ffmpeg"], path, item, True, full)
    if item["audio"]:
        _sample(tools["ffmpeg"], path, item, False)
    elif audio:
        item["issues"].append({"stream": "audio", "reason": "unknown_duration"})
    if item["kind"] == "audio":
        item["decode_ranges"] = item["audio_decode_ranges"].copy()
    if not item["decode_ranges"]:
        item["status"] = "failed"
    elif item["issues"]:
        item["status"] = "partial"
    else:
        item.update(status="sampled", usable=True)


def _image(path, item):
    with Image.open(path, formats=("PNG", "BMP", "JPEG", "WEBP")) as im:
        if getattr(im, "is_animated", False) or im.width * im.height > 50_000_000:
            raise ValueError("not a supported still")
        im.load()
        orientation = im.getexif().get(274, 1)
        dims = list(im.size)
        item.update(status="decoded", usable=True, coded_dims=dims, exif_orientation=orientation,
                    rotation={3: 180, 5: 90, 6: 90, 7: 270, 8: 270}.get(orientation, 0),
                    dims=dims[::-1] if orientation in (5, 6, 7, 8) else dims)


def _srt(path, item):
    if item["bytes"] > 8_000_000:
        raise ValueError("subtitle too large")
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raw = raw.decode("utf-16").encode("utf8")
    pairs = [(_time(m.groups()[:4]), _time(m.groups()[4:])) for m in SRT_TIME.finditer(raw.removeprefix(b"\xef\xbb\xbf"))]
    spans = [[a, b] for a, b in pairs if b > a]
    if not spans:
        raise ValueError("missing subtitle timecodes")
    item.update(status="timecodes_only", cue_count=len(spans), timecodes=spans, time_base="1/1000",
                invalid_cues=len(pairs) - len(spans))


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def scan(root: Path, *, cached=False, full=False):
    """Only declared source directories. Do not select, authorize or cut clips."""
    root = _root(root)
    hits=0
    if cached:
        from components.shotpool import Measurements
        memo=Measurements(root,full)
    ignored, groups, assets = Counter(), {}, {}
    for path, before in _walk(root, ignored):
        try:
            digest = _digest(path)
        except OSError:
            ignored["unreadable"] += 1
            continue
        if _identity(before) != _identity(path.lstat()):
            raise ValueError("文件在读取时变化，请重新扫描")
        groups.setdefault(digest, []).append((path, before))
    tools = {}
    for digest, files in sorted(groups.items()):
        mid = "m" + digest[:16]
        if mid in assets:
            raise ValueError("内容短 ID 冲突，请保留原目录并核对素材")
        files.sort(key=lambda pair: (pair[0].as_posix().casefold(), pair[0].as_posix()))
        path, before = files[0]
        ext = path.suffix.lower()
        kind = "image" if ext in IMAGES else "srt" if ext == ".srt" else "audio" if ext in AUDIO else "video"
        item = dict(id=mid, path=path.relative_to(root).as_posix(), sha256=digest, bytes=before.st_size,
                    aliases=[p.relative_to(root).as_posix() for p, _ in files[1:]],
                    kind=kind, confirmed=False, usable=False, duration=None, dims=None, audio=None,
                    rotation=0, coded_dims=None, time_base=None, fps=None, fps_fraction=None, audio_tracks=[],
                    decode_ranges=[], audio_decode_ranges=[], cuts=[], still_ranges=[], quiet_ranges=[],
                    volume_windows=[], issues=[], status="failed")
        if kind in ("audio", "video") and not tools:
            for exe in ("ffprobe", "ffmpeg"):
                tool = shutil.which(exe)
                if not tool or Path(tool).resolve().is_relative_to(root):
                    raise RuntimeError(f"需要素材目录以外的本机 {exe}，不自动下载")
                tools[exe] = tool
        token=memo.token(digest,kind,tools) if cached else None
        reused=cached and memo.restore(token,item)
        if reused:
            hits+=1
        else:
            try:
                if kind == "image":
                    _image(path, item)
                elif kind == "srt":
                    _srt(path, item)
                else:
                    _av(path, item, tools, full)
            except PROBE_ERRORS:
                item["issues"].append({"reason": "metadata_or_decode_failed"})
        for p, original in files:
            if _identity(original) != _identity(p.lstat()):
                raise ValueError("文件在扫描时变化，请重新扫描")
        if cached and not reused and not item["issues"]:
            memo.store(token,item)
        assets[mid] = item
    return dict(schema="source-inventory/v1", assets=assets,
                counts=dict(Counter(a["kind"] for a in assets.values())), ignored=dict(ignored),
                duplicate_files=sum(len(a["aliases"]) for a in assets.values()),
                measurement=dict(visual_fps=SAMPLE_FPS, audio_step_s=.1, audio_track="first",
                                 windows="video full sampled; audio sparse" if full else "<=24s whole; longer: 6s head/middle/tail",
                                 cache_hits=hits,measured=len(assets)-hits,
                                 ranges="sampled windows only; not full-frame validation",
                                 meaning="technical candidates only; no speech, semantic or editorial judgment",
                                 automatic_deletions=False))
