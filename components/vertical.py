"""Upright caption and title columns. Geometry is measured once, not reflowed on a cut."""
from functools import lru_cache
import re
import unicodedata
from . import canvas, typefaces


@lru_cache(256)
def _plan(text, face, weight, size, tracking, offsets):
    font = canvas.font(size, weight, face)
    cells = []
    y = 0
    left = right = 0
    for char in text:
        if char == " ":
            y += size
            continue
        l,t,r,b = font.getbbox(char)
        width, height = r-l+4, b-t+4
        cell = max(size, height)
        x = offsets[len(cells)]-width//2
        cells.append((char, x, y+(cell-height)//2))
        left, right = min(left,x), max(right,x+width)
        y += cell + tracking
    return right-left, y-tracking, tuple((ch,x-left,top) for ch,x,top in cells)


def measure(layer):
    text = layer.get("text")
    if (not isinstance(text,str) or not 1 <= len(text) <= 100 or text != text.strip()
            or not text.isprintable() or any(unicodedata.category(ch).startswith("M") for ch in text)):
        raise ValueError("直排只支持独立正立字符，词组间可用普通空格")
    face = typefaces.preflight(layer)
    weight = typefaces.weight_for(layer)
    if layer.get("weight",weight) != weight:
        raise ValueError("直排指定字重与字体原件不符")
    size = layer.get("size",48)
    tracking = layer.get("tracking",0)
    count = len(text.replace(" ",""))
    offsets = layer.get("offsets",[0]*count)
    if (type(size) is not int or not 12<=size<=512 or type(tracking) is not int or not 0<=tracking<=2*size
            or not isinstance(offsets,list) or len(offsets)!=count
            or any(type(x) is not int or abs(x)>1920 for x in offsets)):
        raise ValueError("直排字号、字距或逐字偏移不合法，偏移只计非空格字符")
    return _plan(text,face,weight,size,tracking,tuple(offsets))


def validate(layer, frames):
    if "box" not in layer:
        raise ValueError("直排请明确图层框")
    w,h,_ = measure(layer)
    if w > layer["box"][2] or h > layer["box"][3]:
        raise ValueError("直排超出图层框，不自动缩小字号")
    rise, fall = layer.get("rise",0), layer.get("fall",0)
    if any(type(v) is not int or v<0 for v in (rise,fall)) or rise+fall>=frames:
        raise ValueError("直排淡入淡出需要保留完整显示帧")
    keys = layer.get("color_keys",[])
    if not isinstance(keys,list) or len(keys)>frames:
        raise ValueError("直排换色须按帧指定")
    prev = -1
    for pair in [[0,layer.get("color","#f6f7f3")],*keys]:
        if (not isinstance(pair,list) or len(pair)!=2 or type(pair[0]) is not int or not prev<pair[0]<frames
                or not isinstance(pair[1],str) or not re.fullmatch(r"#[0-9a-fA-F]{6}|accent",pair[1])):
            raise ValueError("直排换色应为递增的层内帧及 RGB 色值，首帧使用 color")
        prev = pair[0]


def paint(frame, layer, index, accent, opacity):
    if opacity<=0:
        return
    x,y,w,h = layer["box"]
    width,height,cells = measure(layer)
    left,top = x+(w-width)//2,y+(h-height)//2
    color = layer.get("color","#f6f7f3")
    for at,value in layer.get("color_keys",[]):
        if index < at:
            break
        color = value
    for ch,dx,dy in cells:
        art = canvas.glyph(ch,layer.get("size",48),typefaces.weight_for(layer),
                           accent if color=="accent" else color,layer["font"])
        frame.paste(art,(left+dx,top+dy),canvas.alpha(art.getchannel("A"),opacity))
