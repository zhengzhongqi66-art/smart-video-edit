"""Paint a local glyph edge, not a darkened shot. Accents live inside the measured cell."""
from functools import lru_cache

import cv2 as cv
import numpy as np
from PIL import Image, ImageColor, ImageDraw

from components import art_direction, vertical
from pipeline import need


def validate(layer):
    spec = layer["finish"]
    need(layer["kind"] in ("reveal","column") and "font" in layer and
         isinstance(spec,dict) and set(spec)-{"motif"}=={"ink","edge","accent"} and
         all(art_direction.color(spec[k]) for k in ("ink","edge")) and
         spec["ink"]==layer["color"] and art_direction.contrast(spec["ink"],spec["edge"])>=4.5 and
         ("visual_phase" in layer or "mv_phase" in layer),"文字边缘与核定色或动效不符")
    if "motif" in spec:
        from components import vector
        path=spec["motif"]
        need(isinstance(path,dict) and set(path)-{"width"}=={"d","stroke","viewBox"}
             and path.get("stroke")==spec["accent"] and art_direction.color(spec["accent"]),
             "必须使用核准的单色装饰")
        vector.validate(path)
    if spec["accent"] is not None:
        need(art_direction.color(spec["accent"]) and layer["kind"]=="column" and
             layer["box"][3]>=vertical.measure(layer)[1]+art_direction.mark_space(spec,layer["size"]),"点睛色或预留字框无效")


@lru_cache(256)
def masks(w,h,kind,text,font,weight,size,align,tracking,mark):
    from motion import paint
    gap = round(size*.7) if mark is True else mark[0] if mark else 0
    mask = Image.new("RGB",(w,h))
    row = dict(kind=kind,box=[0,gap,w,h-gap],text=text,font=font,size=size,weight=weight,
               min_size=size,align=align,tracking=tracking,color="#ffffff",rise=0,fall=0)
    paint(mask,row,0,1,"#ffffff",None)
    ink = mask.getchannel("R")
    # A narrow solid edge plus soft penumbra follows only the visible strokes.
    alpha = np.asarray(ink)
    r = max(1,round(size*.029))
    edge = cv.dilate(alpha,cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*r+1,2*r+1)))
    shadow = cv.GaussianBlur(edge,(0,0),max(1,size*.047))
    outline = Image.fromarray(np.maximum(edge,shadow//2))
    motif = None
    if isinstance(mark,tuple):
        from components import vector
        gap,d,view,thickness=mark
        target=max(1,round(gap*.9))
        image=vector.raster(dict(d=d,viewBox=list(view),stroke="#ffffff",width=thickness),w,target,"#ffffff")
        motif=Image.new("L",(w,h))
        motif.paste(image.getchannel("A"),(0,0))
    elif mark:
        # Abstract terminal, deliberately not the vector/path from an earlier project.
        motif = Image.new("L",(w*3,h*3))
        pen = ImageDraw.Draw(motif)
        x,y,s = round(1.5*w),round(1.13*gap),max(4,round(.21*size))
        pen.polygon([(x,y-s),(x+s,y),(x,y+s),(x-s,y)],255)
        pen.line([(x,y+s),(x,round(gap*2.68))],255,width=max(2,s//3))
        motif = motif.resize((w,h),Image.Resampling.LANCZOS)
    return ink,outline,motif


def apply(patch,layer):
    w,h = patch.size
    spec = layer["finish"]
    ornament=bool(spec["accent"])
    if "motif" in spec:
        path=spec["motif"]
        ornament=(art_direction.mark_space(spec,layer["size"]),path["d"],tuple(path["viewBox"]),path.get("width",3))
    ink,edge,mark = masks(w,h,layer["kind"],layer["text"],layer["font"],layer["weight"],
                         layer["size"],layer.get("align",0),layer.get("tracking",0),ornament)
    box = (0,0,w,h)
    patch.paste(ImageColor.getrgb(spec["edge"]),box,edge)
    patch.paste(ImageColor.getrgb(spec["ink"]),box,ink)
    if mark:patch.paste(ImageColor.getrgb(spec["accent"]),box,mark)


def travel(before,patch,progress,vertical):
    """Feathered directional reveal. Never retime individual characters."""
    w,h = patch.size
    axis = (np.arange(h if vertical else w,dtype=np.float32)+.5)/(h if vertical else w)
    amount = np.clip((progress*1.42-axis)/.42,0,1)
    curve = np.uint8(255*amount*amount*(3-2*amount))
    mask = Image.fromarray(curve[:,None] if vertical else curve[None,:]).resize((w,h),Image.Resampling.NEAREST)
    return Image.composite(patch,before,mask)
