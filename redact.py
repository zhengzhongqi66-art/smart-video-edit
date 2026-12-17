"""Fail-closed recording excerpts: crop approved source pixels *before* compositing.

No OCR, no automatic region discovery. An operator must approve the exact media
fingerprint and zero-based half-open frame ranges before running this module.
Only packed, inward-cropped tiles ever pass from the source decoder to Python.
"""
import argparse
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import stat
from tempfile import TemporaryDirectory
from time import monotonic

import cv2
import numpy as np
from PIL import Image, ImageDraw

from components import canvas as c

W, H = 1920, 1080
MASK = (894, 348, 882, 362)
LOCAL = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"]
FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
MAX_TILES = 8
SAFE_ENV = {k: v for k, v in os.environ.items() if k.upper() != "FFREPORT"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def local(path):
    raw = os.fspath(path)
    need(not raw.startswith(("//", "\\\\")) and ":" not in re.sub(r"^[a-zA-Z]:[/\\]", "", raw)
         and ".." not in Path(raw).parts, "只允许普通本机路径")
    p = Path(raw).absolute()
    for a in (*reversed(p.parents), p):
        if not a.exists():
            continue
        st = a.lstat()
        need(not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0)
             & stat.FILE_ATTRIBUTE_REPARSE_POINT, "不跟随目录链接或重定向")
    return p


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def box_in(rect, width, height):
    need(isinstance(rect, list) and len(rect) == 4 and all(type(n) is int for n in rect), "矩形需四个整数")
    x, y, w, h = rect
    need(0 <= x < x + w <= width and 0 <= y < y + h <= height, "矩形超出边界")
    return rect


def intersects(a, b):
    x, y, w, h = a
    u, v, p, q = b
    return x < u + p and x + w > u and y < v + q and y + h > v


def guarded(rect):
    # Drop at least two pixels on every edge, then align inward to chroma cells.
    x, y, w, h = rect
    left, top = (x + 3) // 2 * 2, (y + 3) // 2 * 2
    right, bottom = (x + w - 2) // 2 * 2, (y + h - 2) // 2 * 2
    need(left < right and top < bottom, "安全边距不足")
    return [left, top, right - left, bottom - top]


def compile_plan(config):
    need(config.get("schema") == "allowlist/v1", "需要显式像素白名单")
    source = config["source"]
    width, height, fps, frames = (source[k] for k in ("width", "height", "fps", "frames"))
    need(all(type(k) is int and k > 0 for k in (width, height, fps, frames))
         and width * height <= 40_000_000 and fps <= 120, "源规格不合法")
    need(re.fullmatch("[0-9a-f]{64}", source["sha256"]), "白名单须绑定源文件摘要")
    deny = [box_in(r, width, height) for r in config["deny"]]
    cursor, result = 0, []
    for scene in config["scenes"]:
        need(scene.keys() <= {"at", "step", "title", "note", "mask", "tiles"}, "未知场景字段")
        a, b = scene["at"]
        need(type(a) is type(b) is int and cursor == a < b <= frames, "帧范围必须精确覆盖且不可重叠")
        cursor = b
        tiles, occupied = [], [MASK] if scene.get("mask") else []
        need(isinstance(scene["tiles"], list) and len(scene["tiles"]) <= MAX_TILES, "切片配置错误")
        for patch in scene["tiles"]:
            need(patch.keys() <= {"src", "dst", "label"}, "未知切片字段")
            src = box_in(patch["src"], width, height)
            need(not any(intersects(src, block) for block in deny), "许可区碰触禁止区")
            dst = box_in(patch["dst"], W, H)
            need(not any(intersects(dst, area) for area in occupied), "输出区域不能叠放或盖住遮挡说明")
            occupied.append(dst)
            tiles.append(dict(**patch, effective=guarded(src)))
        result.append({**scene, "tiles": tiles})
    need(cursor == frames, "未覆盖所有源帧")
    return result


def probe(path, expected, output=False):
    entries = ("stream=index,codec_type,codec_name,width,height,avg_frame_rate,pix_fmt,time_base,nb_frames:"
               "stream_side_data=rotation:frame=pts:chapter=id")
    if output:
        entries += ":format_tags:stream_tags"
    cmd = ["ffprobe", "-v", "error", *LOCAL, "-select_streams", "v:0", "-show_entries", entries,
           "-of", "json", "-i", str(path)]
    def inspect(argv):
        return json.loads(sp.check_output(argv, env=SAFE_ENV, stderr=sp.DEVNULL, timeout=180))
    info = inspect(cmd)
    v, = info["streams"]
    fps, count = expected["fps"], expected["frames"]
    times = info["frames"]
    need((v["width"], v["height"]) == (expected["width"], expected["height"])
         and Fraction(v["avg_frame_rate"]) == fps and len(times) == count
         and not any(s.get("rotation", 0) for s in v.get("side_data_list", [])), "分辨率、方向、帧率或帧数不符")
    base = Fraction(v["time_base"])
    need(all(abs(int(item["pts"]) * base - Fraction(i, fps)) <= base / 2
             for i, item in enumerate(times)), "帧序或时间轴不符，禁止套用遮挡")
    if output:
        all_tracks = inspect(["ffprobe", "-v", "error", *LOCAL, "-show_entries",
                              "stream=codec_type,codec_name:chapter=id:format_tags:stream_tags",
                              "-of", "json", "-i", str(path)])
        tracks = all_tracks["streams"]
        need(len(tracks) == 1 and tracks[0]["codec_type"] == "video" and v["codec_name"] == "h264"
             and v["pix_fmt"] == "yuv420p" and not all_tracks.get("chapters"), "存在额外内容或视频编码错误")
        need(set(all_tracks["format"].get("tags", {})) <= {"major_brand", "minor_version", "compatible_brands"}
             and set(tracks[0].get("tags", {})) <= {"language", "handler_name", "vendor_id"},
             "输出包含未经批准的元数据")


def _filter(scene):
    """The decoder emits only cropped windows, packed vertically without resizing."""
    start, stop = scene["at"]
    boxes = [t["effective"] for t in scene["tiles"]]
    width, height = max(b[2] for b in boxes), sum(b[3] for b in boxes)
    count = len(boxes)
    graph = f"[0:v:0]trim=start_frame={start}:end_frame={stop},setpts=PTS-STARTPTS"
    if count == 1:
        graph += "[s0]"
    else:
        graph += f",split={count}" + "".join(f"[s{i}]" for i in range(count))
    for i, (x, y, w, h) in enumerate(boxes):
        graph += f";[s{i}]crop={w}:{h}:{x}:{y}:exact=1,format=rgb24,pad={width}:{h}:0:0"
        graph += f"[t{i}]" if count > 1 else "[out]"
    if count > 1:
        graph += ";" + "".join(f"[t{i}]" for i in range(count)) + f"vstack=inputs={count}:shortest=1[out]"
    return graph, width, height


@contextmanager
def _frames(path, scene):
    if not scene["tiles"]:
        yield lambda: []
        return
    filters, width, height = _filter(scene)
    cmd = FF + [*LOCAL, "-noautorotate", "-threads", "4", "-i", str(path), "-filter_complex_threads", "2",
                "-filter_complex", filters, "-map", "[out]", "-an", "-sn", "-dn", "-fps_mode", "passthrough",
                "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    with sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.DEVNULL, env=SAFE_ENV) as proc:
        try:
            def pull():
                raw = proc.stdout.read(width * height * 3)
                need(len(raw) == width * height * 3, "裁切帧不足，停止交付")
                frame = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
                y, tiles = 0, []
                for tile in scene["tiles"]:
                    w, h = tile["effective"][2:]
                    tiles.append(frame[y:y+h, :w])
                    y += h
                return tiles
            yield pull
            need(not proc.stdout.read(1) and proc.wait() == 0, "裁切帧数不符")
        finally:
            if proc.poll() is None:
                proc.kill()


def _card(scene):
    image = Image.new("RGB", (W, H), "#0d1b27")
    white, accent, soft = "#f0f6ff", "#71eaca", "#bfcedc"
    c.box(image, 840, 64, 990, 952, 40, "#192e40", "#274155")
    c.box(image, 96, 112, 10, 40, 5, accent)
    c.text(image, "安全操作摘录", 128, 132, 32, soft, 630)
    c.text(image, scene["step"], 98, 288, 41, accent, 700, limit=650)
    c.text(image, scene["title"], 94, 393, 78, white, 840, limit=685)
    c.text(image, scene["note"], 98, 499, 33, soft, 530, limit=675)
    c.line(image, 98, 912, 729, 912, "#2a4454", 2)
    c.text(image, "原录屏局部放大   /   未展示区域已移除", 98, 960, 26, soft, 520, limit=670)
    for patch in scene["tiles"]:
        if patch.get("label"):
            x, y, w, h = patch["dst"]
            c.text(image, patch["label"], x+w/2, y-37, 24, soft, 600, ax=.5, limit=w)
    if scene.get("mask"):
        x, y, w, h = MASK
        cx = x + w // 2
        c.box(image, x, y, w, h, 28, "#102232")
        draw = ImageDraw.Draw(image)
        draw.arc((cx-34, y+68, cx+34, y+139), 180, 360, fill=accent, width=8)
        c.box(image, cx-53, y+103, 106, 83, 15, accent)
        c.circ(image, cx, y+137, 10, "#102232")
        c.line(image, cx, y+137, cx, y+160, "#102232", 7)
        c.text(image, scene["mask"], cx, y+262, 46, white, 670, ax=.5, limit=w-70)
    return np.array(image)


def _paint(plate, tiles, pixels):
    frame = plate.copy()
    for tile, patch in zip(tiles, pixels, strict=True):
        x, y, w, h = tile["dst"]
        ratio = min(w / patch.shape[1], h / patch.shape[0])
        dw, dh = max(1, round(patch.shape[1] * ratio)), max(1, round(patch.shape[0] * ratio))
        u, v = x + (w-dw)//2, y + (h-dh)//2
        frame[v:v+dh, u:u+dw] = cv2.resize(patch, (dw, dh), interpolation=cv2.INTER_CUBIC)
    return frame


def _encode(source, scenes, dest, fps):
    cmd = FF + ["-n", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(fps),
                "-i", "pipe:0", "-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "-1",
                "-map_chapters", "-1", "-metadata:s:v:0", "encoder=", "-fflags", "+bitexact", "-flags:v", "+bitexact",
                "-c:v", "libx264", "-qp", "0", "-preset", "veryfast", "-threads", "4",
                "-bsf:v", "filter_units=remove_types=6", "-movflags", "+faststart", str(dest)]
    hashes = []
    with sp.Popen(cmd, stdin=sp.PIPE, env=SAFE_ENV) as encoder:
        try:
            for scene in scenes:
                plate = _card(scene)
                mask = np.full((H, W), 255, np.uint8)
                for patch in scene["tiles"]:
                    x, y, w, h = patch["dst"]
                    mask[y:y+h, x:x+w] = 0
                with _frames(source, scene) as pull:
                    for _ in range(*scene["at"]):
                        frame = _paint(plate, scene["tiles"], pull())
                        need(cv2.norm(frame, plate, cv2.NORM_INF, mask) == 0, "遮罩外像素不一致")
                        yuv = cv2.cvtColor(frame, cv2.COLOR_RGB2YUV_I420)
                        hashes.append(hashlib.sha256(yuv).digest())
                        encoder.stdin.write(yuv.tobytes())
            encoder.stdin.close()
            need(encoder.wait() == 0, "编码失败")
        finally:
            if encoder.poll() is None:
                encoder.kill()
    return hashes


def _remove_encoder_tag(path):
    """Empty only our own muxer's fixed-size VisualSampleEntry.compressorname."""
    with path.open("r+b") as f:
        header = f.read(16384)
        # faststart single video track, one stsd entry. Never search or edit frame payloads.
        tag = header.index(b"stsd\x00\x00\x00\x00\x00\x00\x00\x01")
        start = tag + 12
        need(header[start+4:start+8] == b"avc1" and
             header[start+90:start+94] == b"avcC", "不支持的本机封装布局")
        value = header[start+50:start+82]
        need(value in (bytes(32), b"\x0cLavc libx264".ljust(32, b"\x00")), "未识别的编码器标记")
        f.seek(start + 50)
        f.write(bytes(32))


def _verify(path, hashes):
    cmd = FF + [*LOCAL, "-i", str(path), "-map", "0:v:0", "-fps_mode", "passthrough",
                "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"]
    with sp.Popen(cmd, stdout=sp.PIPE, env=SAFE_ENV) as proc:
        try:
            for expected in hashes:
                data = proc.stdout.read(W * H * 3 // 2)
                need(hashlib.sha256(data).digest() == expected, "输出解码帧与已验证遮罩画面不符")
            need(not proc.stdout.read(1) and proc.wait() == 0, "输出存在额外帧或解码失败")
        finally:
            if proc.poll() is None:
                proc.kill()


def render(source, config, target, report):
    started = monotonic()
    source, target, report = map(local, (source, target, report))
    need(target.suffix.lower() == ".mp4" and report.suffix.lower() == ".json", "需要 MP4 与 JSON 输出")
    need(not target.exists() and not report.exists(), "不覆盖已有输出")
    scenes = compile_plan(config)
    expected = config["source"]
    need(digest(source) == expected["sha256"], "源内容与白名单不匹配")
    probe(source, expected)
    target.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as staging:
        dest = Path(staging) / "checked.mp4"
        hashes = _encode(source, scenes, dest, expected["fps"])
        need(len(hashes) == expected["frames"], "生成帧数不符")
        _remove_encoder_tag(dest)
        probe(dest, dict(expected, width=W, height=H), output=True)
        _verify(dest, hashes)
        need(digest(source) == expected["sha256"], "源内容在处理期间发生变化")
        result = dict(schema=config["schema"], source_sha256=expected["sha256"],
                      program_sha256=digest(Path(__file__)), config_sha256=hashlib.sha256(
                          json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                      output_sha256=digest(dest), output_bytes=dest.stat().st_size,
                      verified_frames=len(hashes), fully_hidden_frames=sum(
                          s["at"][1]-s["at"][0] for s in scenes if not s["tiles"]),
                      canvas=[W, H, expected["fps"]], seconds=len(hashes)/expected["fps"],
                      tracks=["h264"], audio=False, subtitles=False, chapters=False,
                      metadata="container defaults only", frames_sha256=hashlib.sha256(b"".join(hashes)).hexdigest(),
                      scenes=scenes, mask="source crop then opaque replacement; decoded I420 exact",
                      scope="仅核对授权几何范围与技术输出；未识别内容，不代表人工隐私复核或完整教学验收",
                      elapsed_s=round(monotonic()-started, 6), tokens=None, actual_cost=None)
        need(not target.exists() and not report.exists(), "输出已存在")
        with report.open("x", encoding="utf8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        dest.rename(target)
    return result


def cli(argv):
    parser = argparse.ArgumentParser(description="本机白名单硬遮挡；只交经过逐帧核对的操作摘录")
    for name in ("source", "config", "target", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(argv)
    settings = json.loads(local(args.config).read_text("utf-8-sig"))
    info = render(args.source, settings, args.target, args.report)
    print(json.dumps({k: info[k] for k in ("verified_frames", "fully_hidden_frames", "elapsed_s", "output_sha256")}))

if __name__ == "__main__":
    cli(None)
