"""Offline OFL catalogue. Project layers reference IDs, never arbitrary file paths."""
import argparse
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "library"
SYSTEM_FONT = Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")


def default_font():
    if SYSTEM_FONT.is_file():
        return SYSTEM_FONT
    content("notosanssc")
    return LIB/"fonts"/"notosanssc"/catalogue()["notosanssc"]["file"]


@lru_cache(1)
def catalogue():
    return json.loads((LIB / "fonts.json").read_text("utf8"))


def checked(face):
    if not isinstance(face, str) or not re.fullmatch("[a-z0-9-]+", face) or face not in catalogue():
        raise ValueError(f"未知字体 ID：{face}，请查 director.cmd fonts")
    spec = catalogue()[face]
    if spec["license"] != "OFL-1.1" or not re.fullmatch(r"[A-Za-z0-9_-]+\.ttf", spec["file"]):
        raise ValueError("字体清单不合法")
    def read(name, expected):
        path = LIB / "fonts" / face / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"缺少本机字体或许可原件：{face}/{name}")
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"字体或许可摘要不匹配：{face}/{name}")
        return data
    read("OFL.txt", spec["license_sha256"])
    return read(spec["file"], spec["sha256"])


@lru_cache(10)
def content(face):
    return checked(face)


@lru_cache(10)
def coverage(face):
    with TTFont(BytesIO(content(face)), lazy=True) as f:
        return frozenset(f.getBestCmap())


def missing(face, text):
    points = coverage(face)
    return "".join(dict.fromkeys(ch for ch in text if ord(ch) not in points))


def preflight(layer):
    face = layer.get("font")
    if not isinstance(face, str) or not face:
        raise ValueError("字体 ID 必须为非空字符串")
    if layer["kind"] not in ("reveal","type","metric","chapter","end","gather") or "motif" in layer:
        raise ValueError("指定字体仅支持普通文字层，不用于预制图案或媒体")
    absent = missing(face, layer["text"])
    if absent:
        raise ValueError(f"字体 {face} 缺字：{absent}，请换用覆盖完整的字体")
    return face


def fingerprints(layers):
    # Check on every plan, even when a previous render warmed the glyph cache.
    faces = {preflight(l) for l in layers if "font" in l}
    for face in sorted(faces):
        checked(face)
    return {face: catalogue()[face]["sha256"] for face in sorted(faces)}


def cli(args):
    parser = argparse.ArgumentParser(description="本地字体与文字覆盖检查")
    parser.add_argument("--text", default="等你下课")
    parser.add_argument("--specimen", action="store_true", help="生成本机字样对照，不覆盖旧文件")
    opts = parser.parse_args(args)
    if not opts.text.strip() or len(opts.text)>100 or not opts.text.isprintable():
        parser.error("请输入 1–100 个可见字符")
    available = []
    for face, item in catalogue().items():
        try:
            absent = missing(face,opts.text)
            state = "缺字：" + absent if absent else "覆盖完整"
            if not absent:
                available.append(face)
        except ValueError as exc:
            state = str(exc)
        print(face, item["name"], item["style"], item["license"], state)
    if opts.specimen and available:
        from components import canvas as c
        from PIL import Image
        from uuid import uuid4
        sheet = Image.new("RGB",(1580,140*len(available)+36),"#13272B")
        for j,face in enumerate(available):
            y = 88+j*140
            c.text(sheet,catalogue()[face]["name"],46,y-18,31,"#FFDB96",550)
            c.text(sheet,face,46,y+22,19,"#ABC5C3",400)
            c.text(sheet,opts.text,340,y,91,"#FFF9ED",400,limit=1195,face=face)
            if j: c.line(sheet,40,y-70,1540,y-70,"#35484B",1)
        target = ROOT/"work"/"typeproofs"/(uuid4().hex+".png")
        target.parent.mkdir(parents=True,exist_ok=True)
        sheet.save(target)
        print(target)
    return 0 if available else 1
