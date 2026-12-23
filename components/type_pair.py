"""Reusable type pairing: project palette, exact glyph optics and same-family fallback."""
from functools import lru_cache
import re
import unicodedata

import cv2 as cv
import numpy as np

from components import canvas, typefaces


def script(text):
    if re.search(r"[ぁ-ヿ]",text):return "jp"
    if re.search(r"[\u3400-\u9fff]",text):return "han"
    if re.search(r"\d",text) and not any(c.isalpha() for c in text):return "number"
    return "latin"


def system(lines,requested):
    """One main voice and one accent per script. Do not pick random faces per scene."""
    spoken = [c for c in lines if not c.get("rest")]
    count = max(1,len(spoken))
    quiet = sum(c["mood"]=="quiet" for c in spoken)/count
    force = sum(c["mood"]=="tense" or c["energy"]>.72 for c in spoken)/count
    style = requested
    if style=="auto":
        style = "ink" if quiet>=.44 and force<.25 else "modern" if force>=.53 else "editorial"
    palette = dict(style=style,requested=requested,quiet=round(quiet,3),force=round(force,3),
                han={"ink":["notoserifsc","wenkai"],"modern":["notosanssc","smileysans"],
                     "editorial":["notosanssc","notoserifsc"]}[style],
                latin=["inter",{"ink":"lora","modern":"montserrat","editorial":"fraunces"}[style]],
                number=["robotomono","robotomono"],jp=["murecho","shipporiminchob1"])

    # Distributed core stays offline. Only an absent optional face can be skipped.
    for group in ("han","latin","jp","number"):
        first,second=palette[group]
        palette[group]=[f if typefaces.configured(f) else fallback
                        for f,fallback in ((first,"wenkai" if group=="latin" else "notosanssc"),
                                           (second,"wenkai"))]
    return palette


def select(text,palette,lead,strong,mix,quiet,group=None):
    group = group or script(text)
    face = palette[group][int(lead and mix)]
    if strong and typefaces.catalogue()[face]["weights"][1]<500:
        face = palette[group][0]
    target = (710 if strong else 575 if quiet else 625) if lead else (
              530 if strong else 300 if quiet else 390)
    if typefaces.missing(face,text):
        # Keep the other voice if it covers the entire run, then try neutral fallbacks.
        face = next((f for f in (*palette[group],"notosanssc","notoserifsc")
                     if typefaces.configured(f) and not typefaces.missing(f,text)),None)
        if not face:return None
    lo,hi = typefaces.catalogue()[face]["weights"]
    return face,max(lo,min(target,hi))


@lru_cache(2048)
def optics(face,weight,size,text):
    """Measure glyph ink, not em boxes. Punctuation is still painted, not used as cap height."""
    f = canvas.font(size,weight,face)
    heights,densities,strokes = [],[],[]
    # A bounded representative set keeps planning long captions inexpensive.
    chars = [ch for ch in dict.fromkeys(text) if unicodedata.category(ch)[0] in ("L","N")]
    for ch in chars[:12]:
        mask = f.getmask(ch,mode="L")
        box = mask.getbbox()
        if not box:continue
        l,t,r,b = box
        pix = np.asarray(mask,dtype=np.uint8).reshape(mask.size[::-1])[t:b,l:r]
        heights.append(b-t)
        densities.append(float(pix.mean()/255))
        edges,_ = cv.findContours(cv.copyMakeBorder((pix>80).astype(np.uint8),1,1,1,1,
                                                      cv.BORDER_CONSTANT),cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)
        perimeter = sum(cv.arcLength(c,True) for c in edges)
        strokes.append(2*float(pix.sum())/255/max(perimeter,1))
    # Canvas.glyph always allocates two extra pixels above and below this same box.
    _,top,_,bottom = f.getbbox(text,anchor="ls")
    return dict(ink_height=round(float(np.median(heights)) if heights else size*.75,2),
                density=round(float(np.median(densities)) if densities else .24,3),
                stroke_px=round(float(np.median(strokes)) if strokes else size*.04,2),
                baseline=2-top,glyph_height=bottom-top+4)


def adapt(text,face,weight,nominal):
    """Normalize visible height without stretching the outlines or simulating missing weights."""
    initial = optics(face,weight,nominal,text)
    target = nominal*(.89 if script(text) in ("han","jp") else .75)
    ratio = min(1.16,max(.89,target/max(1,initial["ink_height"])))
    px = round(nominal*ratio)
    return px,optics(face,weight,px,text)


def baseline(row,measurement):
    h = row["box"][3]
    return round((h-measurement["glyph_height"])/2)+measurement["baseline"]


def review(layers,measurements,lead,*,hierarchy=False):
    """A focal word must read first, but shouldn't turn a line into two competing headlines."""
    faces = list(dict.fromkeys(l["font"] for l in layers))
    pair = len(faces)>1
    pressure = [m["density"]*m["ink_height"] for m in measurements]
    if len(faces)>2:return None
    if lead is not None and len(layers)>1:
        rest = [v for i,v in enumerate(pressure) if i!=lead]
        ratio = pressure[lead]/max(.01,float(np.median(rest)))
        if hierarchy:
            # A headline may be more prominent than an index, never weaker than its support.
            if pressure[lead]<=max(rest)*1.03:return None
        elif pair and not 1.03<=ratio<=3.25:return None
    else:
        ratio = max(pressure)/max(.01,min(pressure))
    return dict(faces=faces,mixed=pair,lead=lead,ink_ratio=round(ratio,3),
                min_stroke_px=min(m["stroke_px"] for m in measurements),optics=measurements)
