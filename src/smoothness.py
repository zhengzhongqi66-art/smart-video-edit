"""Model-free shot guard and post-encode cadence checks. Frames are zero based."""
import math
import subprocess as sp
import cv2 as cv
import numpy as np


MIN_SPEED, MAX_SPEED = .85, 1.15


def thumbnails(path, start=0, duration=None):
    # Keep native timestamps/order: normalizing fps here would hide short flashes.
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
            "-protocol_whitelist", "file,pipe", "-ss", str(start), "-i", str(path),
            "-map", "0:v:0", "-an", "-sn", "-filter_threads", "1"]
    if duration is not None:
        prefix = f"trim=duration={duration:.10f},"
    else:
        prefix = ""
    args += ["-vf", prefix+"scale=96:64:flags=area", "-fps_mode", "passthrough",
             "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    size = 96*64*3
    with sp.Popen(args, stdout=sp.PIPE) as proc:
        try:
            while raw := proc.stdout.read(size):
                if len(raw) != size:
                    raise ValueError("运动分析帧不完整")
                yield np.frombuffer(raw, np.uint8).reshape(64, 96, 3)
            if proc.wait():
                raise ValueError("运动分析解码失败")
        finally:
            if proc.poll() is None:
                proc.kill()


def difference(a, b):
    return float(cv.absdiff(a, b).mean())


def cut(a, b, delta):
    if delta < 20:
        return False
    # A pan may displace most pixels without replacing the palette.
    def palette(im):
        h = cv.calcHist([im], [0, 1, 2], None, [8]*3, [0, 256]*3)
        return cv.normalize(h, h, 1, 0, cv.NORM_L1)
    return delta >= 70 or cv.compareHist(palette(a), palette(b), cv.HISTCMP_BHATTACHARYYA) > .55


def inspect_shot(images):
    prev = None
    cuts = []
    fast = count = burst = 0
    for i, im in enumerate(images):
        gray = cv.cvtColor(im, cv.COLOR_RGB2GRAY)
        if prev is not None:
            d = difference(prev, im)
            if cut(prev, im, d):
                cuts.append(i)
                burst = 0
            elif d > 2:
                flow = cv.calcOpticalFlowFarneback(last, gray, None, .5, 3, 13, 2, 5, 1.1, 0)
                mag = cv.magnitude(flow[:,:,0], flow[:,:,1])
                burst = burst + 1 if np.mean(mag > 2.8) > .12 else 0
                fast = max(fast, burst)
            else:
                burst = 0
        last, prev = gray, im
        count += 1
    return dict(cuts=cuts, fast=fast >= 3, frames=count)


def choose_take(segment, assets, fps):
    """Only equivalent, pre-approved windows. Try all real-time takes first."""
    options = segment["takes"]
    if not isinstance(options, list) or not options:
        raise ValueError("缺少可替换镜头")
    length = segment["frames"]/fps
    layer = segment["layers"][0]
    candidates = []
    for item in options:
        src, start, end = item["src"], item["start"], item["end"]
        asset = assets[src]
        if not (asset["duration"] and 0 <= start < end <= asset["duration"]+.001):
            raise ValueError(src + " 候选区间越界")
        speed = min(1., (end-start)/length)
        if math.isclose(speed, 1):
            speed = 1.
        if speed >= MIN_SPEED - 1e-9 and (speed == 1 or layer.get("action") != "fast"):
            candidates.append((max(MIN_SPEED, speed),src,start))
    for speed,src,start in sorted(candidates, key=lambda x: -x[0]):
        shot = inspect_shot(thumbnails(assets[src]["path"], start, length*speed))
        if shot["cuts"] or not shot["frames"] or (speed < 1 and (shot["fast"] or shot["frames"] < 3)):
            continue
        return dict(layer, src=src, start=start, speed=speed)
    raise ValueError(segment["id"] + " 无足够长的安全候选，请补镜头")


def guard(segment, assets, fps, commerce):
    checks = []
    for i, layer in enumerate(segment["layers"]):
        if layer["kind"] != "media" or "still" in layer or "time_map" in layer:
            continue
        asset = assets[layer["src"]]
        speed = layer.get("speed", 1)
        forced = layer.get("action") == "fast"
        if asset["duration"] is None or (speed == 1 and not forced and
                (not commerce or segment.get("protect") or "layer_policy" in segment)):
            continue
        name = segment["id"] + "/" + layer["src"]
        if not MIN_SPEED <= speed <= MAX_SPEED:
            raise ValueError(name + " 超出 0.85–1.15 倍速，请换镜头，不自动改时钟")
        a, b = layer.get("at", [0, segment["frames"]])
        start = layer.get("start", 0)
        shot = inspect_shot(thumbnails(asset["path"], start, (b-a)*speed/fps))
        if shot["cuts"]:
            raise ValueError(f"{name} 选区内源帧 {shot['cuts'][:8]} 疑似切镜，请拆段或换镜头")
        if (forced or shot["fast"]) and speed != 1:
            raise ValueError(name + " 高速动作需要原速，请延长同镜头可用区间或换镜头")
        if not shot["frames"] or (speed != 1 and shot["frames"] < 3):
            raise ValueError(name + " 可用源帧不足，请换镜头")
        method = "mci" if speed != 1 else "sample"
        checks.append(dict(layer=i, at=[a,b], speed=speed, method=method, **shot))
    return checks


def cadence(images, fps, boundaries, interpolated):
    """Short holds, hard cuts and isolated excursions. Findings are review cues."""
    events = []
    prev = older = None
    hold = count = 0
    last_cut = None
    last_d = 0
    def flag(kind, frame, length=1):
        events.append(dict(kind=kind, frame=frame, seconds=round(frame/fps, 4), frames=length))
    def flush(end):
        if hold:
            flag("freeze" if hold >= 3 else "repeat", end-hold, hold)
    for i, im in enumerate(images):
        count += 1
        if prev is not None:
            d = difference(prev, im)
            if d < .35 and i not in boundaries:
                hold += 1
            else:
                flush(i)
                hold = 0
            change = cut(prev, im, d)
            if change or i in boundaries:
                if change and i not in boundaries:
                    flag("internal_cut", i)
                if last_cut is not None and i-last_cut <= max(2, round(.12*fps)):
                    flag("flash", last_cut, i-last_cut)
                last_cut = i
            if older is not None and i-1 in interpolated and i not in boundaries and i-1 not in boundaries:
                if min(d, last_d) > 4 and difference(older, im) < min(d,last_d)*.45:
                    flag("interpolation_spike", i-1)
            last_d = d
        older, prev = prev, im
    flush(count)
    return dict(frames=count, events=events)


def verify(path, rows, fps, n):
    edges, flow, shots = set(), set(), []
    for row in rows:
        start = row["offset"] - rows[0]["offset"]
        edges.add(start)
        for item in row.get("motion_checks", []):
            shots.append(dict(segment=row["seg"]["id"], **item))
            a,b = item["at"]
            if item["method"] == "mci":
                flow.update(range(start+a, start+b))
    report = cadence(thumbnails(path), fps, edges, flow)
    if report["frames"] != n:
        raise ValueError("流畅度复检解码帧数不符")
    report["shots"] = shots
    return report
