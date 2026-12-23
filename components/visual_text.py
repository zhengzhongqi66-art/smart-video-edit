"""Text segmentation, reading budgets and exact compositor bounds, independent of genre."""
import math
import re

from components import canvas, vertical
from motion import copy_layout
from pipeline import need


def parts(line,split_at=None):
    """Preserve reading order. Only promote an exact contiguous word or clause."""
    t = line["text"]
    fact = line.get("focus")
    if split_at is not None:
        k = split_at
        chunks = [t[:k],t[k:]]
    elif "\n" in t:
        chunks = t.splitlines(True)
    elif fact:
        i = t.index(fact)
        chunks = [t[:i],fact,t[i+len(fact):]]
    else:
        # Preserve Latin words and numeric units as runs, not isolated punctuation or glyphs.
        runs = list(re.finditer(r"[A-Za-z0-9]+(?:[ .:/%'-][A-Za-z0-9]+)*%?",t))
        if len(runs)==1 and re.search(r"[\u3400-\u9fff]",t):
            start,end = runs[0].span()
            line["script_runs"] = True
            return [v.strip() for v in (t[:start],t[start:end],t[end:]) if v.strip()]
        pauses = [m.end() for m in re.finditer(r"[，、。！？；,:;!?…—]\s*|\s+",t)
                  if t[:m.end()].strip() and t[m.end():].strip()]
        short_call = re.match(r"^[\u3400-\u9fff]\s+[\u3400-\u9fff]",t)
        if pauses and (short_call or len(t)>=6 or any(c in t for c in "，、。！？；")):
            k = min(pauses,key=lambda i:abs(i-len(t)/2))
            chunks = [t[:k],t[k:]]
        else:
            chunks = [t]
    parts = [s.strip() for s in chunks if s.strip()]
    need("".join(t.split())=="".join("".join(parts).split()),"文字分组改变文字")
    if fact:
        need(any(fact in s for s in parts),"落点切断了指定重点")
    return parts


def reading_frames(texts,fps):
    # Count Latin words, number groups, pauses and ideographs separately.
    tokens = re.findall(r"[A-Za-z]+|\d+(?:[.,]\d+)*|[^\s]", " ".join(texts))
    units = sum(1.5 if t[0].isdigit() else 1.3 if t[0].isascii() and t[0].isalpha()
                else .55 if t in "，。、；：！？,.;:!?" else 1 for t in tokens)
    return math.ceil(fps*max(.8,.32+units/6.5+.14*(len(texts)-1)))


def measure(layer, width, upright):
    """Measure the exact face; never allow the compositor to silently shrink a hierarchy."""
    size = layer["size"]
    if upright:
        layer.update(kind="column",tracking=round(size*.12))
        w,h,_ = vertical.measure(layer)
        return w+6,h+6
    layer.update(kind="reveal",min_size=size)
    f = canvas.font(size,layer["weight"],layer["font"])
    def bounds(line):
        l,t,r,b = f.getbbox(line)
        return r-l+4,b-t+4
    w,h = bounds(layer["text"])
    if w+14<=width:
        return w+14,math.ceil(h/.9)+4
    # Line breaks are delegated to the same punctuation/word-aware wrapper used for rendering.
    plan = copy_layout(layer,width,3*size)
    if plan and len(plan[0])==2:
        return width,sum(bounds(line)[1] for line in plan[0])+plan[-1]+4
    return None
