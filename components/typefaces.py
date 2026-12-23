"""Offline OFL catalogue. Project layers reference IDs, never arbitrary file paths."""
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


def configured(face):
    """Only absent optional families are skipped; incomplete installations fail validation."""
    spec = catalogue()[face]
    return not spec.get("optional") or (LIB / "fonts" / face).exists()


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


@lru_cache(4)
def content(face):
    data = checked(face)
    with TTFont(BytesIO(data), lazy=True) as font:
        axes = font["fvar"].axes if "fvar" in font else []
        wght = next((axis for axis in axes if axis.axisTag == "wght"), None)
        actual = ([wght.minValue, wght.maxValue] if wght else [font["OS/2"].usWeightClass]*2)
        if actual != catalogue()[face]["weights"]:
            raise ValueError(f"字体字重范围与原件不符：{face}")
    return data


@lru_cache(128)
def coverage(face):
    with TTFont(BytesIO(content(face)), lazy=True) as f:
        return frozenset(f.getBestCmap())


def missing(face, text):
    points = coverage(face)
    return "".join(dict.fromkeys(ch for ch in text if ord(ch) not in points))


@lru_cache(128)
def axes(face):
    """Do not assume that weight comes first (e.g. Inter starts with opsz)."""
    with TTFont(BytesIO(content(face)), lazy=True) as font:
        return tuple((ax.axisTag, ax.defaultValue) for ax in font["fvar"].axes) if "fvar" in font else ()


def weight_for(layer):
    """Static faces keep their authentic weight, including in old plans with a style weight."""
    face = layer["font"]
    low, high = catalogue()[face]["weights"]
    if low == high:
        return low
    default = {"chapter": 690, "gather": 500, "column": 400}.get(layer["kind"], 820)
    value = layer.get("weight", min(high, max(low, default)))
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{face} 可用字重 {low}–{high}，不合成或替换")
    return value


def preflight(layer):
    face = layer.get("font")
    if not isinstance(face, str) or not face:
        raise ValueError("字体 ID 必须为非空字符串")
    if layer["kind"] not in ("reveal","type","metric","chapter","end","gather","column") or "motif" in layer:
        raise ValueError("指定字体仅支持普通文字层，不用于预制图案或媒体")
    absent = missing(face, layer["text"])
    if absent:
        raise ValueError(f"字体 {face} 缺字：{absent}，请换用覆盖完整的字体")
    weight_for(layer)
    return face


def fingerprints(layers):
    # Check on every plan, even when a previous render warmed the glyph cache.
    faces = {preflight(l) for l in layers if "font" in l}
    for face in sorted(faces):
        checked(face)
    return {face: catalogue()[face]["sha256"] for face in sorted(faces)}


def evidence(layer, frames):
    """Record resolved typography at render time. Reporting never looks up a newer font."""
    face = layer["font"]
    spec = catalogue()[face]
    info = dict(name=layer.get("name"), kind=layer["kind"], at=layer.get("at",[0,frames]),
                box=layer.get("box"), font=face, weight=weight_for(layer),
                sha256=spec["sha256"], license_sha256=spec["license_sha256"])
    if "visual_phase" in layer:info["visual_phase"]=layer["visual_phase"]
    if "finish" in layer:info.update(finish=layer["finish"],size=layer["size"],color=layer["color"])
    return info


def cli(args):
    from .font_selection import cli as run
    return run(args)
