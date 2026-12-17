"""Small region effects. RGBA group compositing uses the backdrop's real coverage."""
from functools import lru_cache
from math import ceil

import cv2 as cv
import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

from components import bridge, canvas as c
from components.scene import require

BLENDS = ("normal","screen","multiply","soft_light","dodge","overlay")
MASKS = ("rect","ellipse")


def composite(dst, patch, x, y, mode):
    if mode == "normal":
        if dst.mode=="RGBA":
            dst.alpha_composite(patch,(x,y))
        else:
            dst.paste(patch,(x,y),patch.getchannel("A"))
        return
    base = dst.crop((x,y,x+patch.width,y+patch.height))
    back, source = base.convert("RGB"),patch.convert("RGB")
    if mode=="dodge":
        b = np.asarray(back,dtype=np.float32)
        s = np.asarray(source,dtype=np.float32)
        color = np.where(b==0,0,np.minimum(255,b*255/np.maximum(1e-6,255-s)))
        mixed = Image.fromarray(np.rint(color).astype(np.uint8))
    else:
        ops = dict(screen=ImageChops.screen,multiply=ImageChops.multiply,
                   soft_light=ImageChops.soft_light,overlay=ImageChops.overlay)
        mixed = ops[mode](back,source)
    if dst.mode=="RGBA":
        # In a transparent group the first layer must not disappear on multiply.
        mixed = Image.composite(mixed,source,base.getchannel("A"))
        mixed.putalpha(patch.getchannel("A"))
        dst.alpha_composite(mixed,(x,y))
    else:
        dst.paste(mixed,(x,y),patch.getchannel("A"))


def mask_patch(patch,x,y,mask):
    """Screen-space, post-effects clip. Padding preserves soft boundaries across ROIs."""
    radius = mask["feather"]
    pad = ceil(radius*3)+2
    buf = np.zeros((patch.height+2*pad,patch.width+2*pad),np.uint8)
    left,top = mask["x"]-x+pad,mask["y"]-y+pad
    w,h = mask["w"],mask["h"]
    if w>0 and h>0:
        if mask["kind"]=="ellipse":
            cv.ellipse(buf,(round((left+w/2)*16),round((top+h/2)*16)),
                       (round(w*8),round(h*8)),0,0,360,255,-1,cv.LINE_AA,4)
        else:
            x1,y1 = max(0,round(left)),max(0,round(top))
            x2,y2 = min(buf.shape[1],round(left+w)),min(buf.shape[0],round(top+h))
            if x1<x2 and y1<y2:
                buf[y1:y2,x1:x2]=255
    alpha=Image.fromarray(buf)
    if radius:
        alpha=alpha.filter(ImageFilter.GaussianBlur(radius))
    alpha=alpha.crop((pad,pad,pad+patch.width,pad+patch.height))
    if mask["invert"]:
        alpha=ImageOps.invert(alpha)
    patch.putalpha(ImageChops.multiply(patch.getchannel("A"),alpha))


@lru_cache(256)
def clusters(text):
    # Use the same local Node runtime as the motion bridge, one batch per distinct line.
    lengths = bridge._batch(mode="clusters", codes=list(map(ord,text)))
    require(all(isinstance(n,int) and n>0 for n in lengths) and sum(lengths)==len(text),
            "字素分段结果无效")
    return tuple(np.cumsum(lengths).tolist())


def letter_sprite(layer,size,accent,style):
    """Slice the actual shaped line at grapheme advances, retaining its baseline."""
    from motion import copy_layout, ease
    x,y,w,h = layer["box"]
    lines,pt,weight,k,gap = copy_layout(layer,w,h)
    font = c.font(pt,weight,layer.get("font"))
    color = layer.get("color","#f6f7f3")
    images = []
    for line in lines:
        im = c.glyph(line,pt,weight,accent if color=="accent" else color,layer.get("font"))
        im = c.re(im,im.width*k,im.height*k)
        images.append((line,im,clusters(line)))
    total=sum(len(cuts) for _,_,cuts in images)
    pos=style["progress"]
    top=round(y+(h-sum(im.height for _,im,_ in images)-gap*(len(lines)-1))/2)
    out=Image.new("RGBA",size)
    j=0
    for line,im,cuts in images:
        left=round(x+(w-im.width)*layer.get("align",0))
        offsets=[0]+[min(im.width,round(font.getlength(line[:i])*k)) for i in cuts[:-1]]+[im.width]
        for a,b in zip(offsets,offsets[1:]):
            z=j/max(1,total-1)
            if total>1 and style["order"]=="reverse":
                z=1-z
            if total>1 and style["order"]=="center":
                z=abs(2*z-1)
            j+=1
            f=ease((pos-style["stagger"]*z)/(1-style["stagger"]),"quick")
            if b<=a or f<=0:
                continue
            tile=im.crop((a,0,b,im.height))
            if f<1:
                factor=1+(style["scale"]-1)*(1-f)
                tile=tile.convert("RGBa")
                tile=tile.resize((max(1,round(tile.width*factor)),max(1,round(tile.height*factor))),
                                 Image.Resampling.BICUBIC)
                tile=tile.rotate(style["turn"]*(1-f),Image.Resampling.BICUBIC,expand=True).convert("RGBA")
                tile.putalpha(c.alpha(tile.getchannel("A"),f))
            dx=round(left+(a+b-tile.width)/2)
            dy=round(top+(im.height-tile.height)/2+style["lift"]*(1-f))
            out.alpha_composite(tile,(dx,dy))
        top+=im.height+gap
    return out
