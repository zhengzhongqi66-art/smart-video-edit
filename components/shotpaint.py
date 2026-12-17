"""Deterministic shared stage for local shot recipes. Artwork is synthetic in demo mode only."""
from functools import lru_cache
from math import cos, sin, pi, hypot, tau
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageColor, ImageOps
from components import canvas as c
from components.shotlib import SHOTS, medium, reel3
from motion import ease

D="#0b101c"
F="#f6f5e9"
L="#bcfa67"
R="#ff694a"
B="#89bfff"
V="#b8a3ff"
T="#abb6c9"
sat=c.sat


def span(t,a,b):
    return sat((t-a)/(b-a))


def go(t,a=0,b=1,curve="quick"):
    return ease(span(t,a,b),curve)


def pop(t,a=0,b=1):
    z=span(t,a,b)-1
    return 1+2.45*z*z*z+1.45*z*z


def blend(x,y,t):
    return tuple(round(a+(b-a)*sat(t)) for a,b in zip(ImageColor.getrgb(x),ImageColor.getrgb(y)))


def solid(size,color):
    return Image.new("RGB",size,color)


def stamp(im,m,x,y,opacity=1):
    if opacity<=0:return
    im.paste(m,c.rr((x-m.width*.5,y-m.height*.5)),c.alpha(m.getchannel(3),opacity))


def word(s,size,col=F,weight=840,limit=None):
    glyph=c.glyph(s,max(1,round(size)),int(weight),col)
    if limit and glyph.width>limit:
        return c.re(glyph,limit,glyph.height*limit/glyph.width)
    return glyph


def circle_mask(size,x,y,r):
    mask=Image.new("L",size)
    c.circ(mask,x,y,r,255)
    return mask


def zoom(im,z,anchor):
    w,h=im.size
    z=max(1,z)
    x,y=anchor
    l=round((w-w/z)*x);top=round((h-h/z)*y)
    return c.re(im.crop((l,top,l+round(w/z),top+round(h/z))),w,h)


def fit(im,w,h):
    scale=min(w/im.width,h/im.height)
    return c.re(im,im.width*scale,im.height*scale)


def brackets(im,x,y,w,h,col,stroke=6):
    for a in (-1,1):
        for b in (-1,1):
            u=x+a*w/2;v=y+b*h/2;d=min(w,h)*.14
            c.line(im,u,v,u-d*a,v,col,stroke)
            c.line(im,u,v,u,v-d*b,col,stroke)


@lru_cache(4)
def _disc(size,other):
    w,h=size
    x,y=w*.5,h*.5
    u=min(w,h)
    ink,base,fill=(D,"#ff744f","#ffc595") if other else (F,"#28244a","#9c8af7")
    im=solid(size,base)
    for j in range(-13,14):
        a=j*u*.07+x
        c.line(im,a+h*.3,0,a-h*.3,h,blend(base,ink,.115),2)
    for j in range(7):
        r=u*(.455-j*.024)
        c.circ(im,x,y,r,None,blend(base,ink,.24),2)
    c.circ(im,x,y,.30*u,D)
    for j in range(24):
        c.circ(im,x,y,u*(.291-j*.007),None,blend(D,fill,.31+j*.009),2)
    c.circ(im,x,y,.117*u,fill)
    c.circ(im,x,y,.022*u,D)
    return im


def specimen(size,t,other=False):
    """A moving calibration target, not a claim about a user's product."""
    im=_disc(size,other).copy()
    w,h=size; x,y=w/2,h/2; u=min(size)
    d=ImageDraw.Draw(im)
    ink=D if other else F
    for j in range(3):
        r=u*(.32+.045*j)
        a=t*290*(1 if j%2 else -1)+j*90
        d.arc((x-r,y-r,x+r,y+r),a,a+60,fill=ink,width=5)
        c.circ(im,x+r*cos(a*pi/180),y+r*sin(a*pi/180),11,ink)
    a=t*tau*2
    c.circ(im,x+u*.073*cos(a),y+u*.073*sin(a),u*.014,F)
    return im


def paint_shot(im,Lyr,i,n,accent,read):
    from importlib import import_module
    spec=SHOTS[Lyr["shot"]]
    w,h=im.size
    demo=Lyr.get("demo",False)
    t=i/max(n-1,1)
    a=b=None
    if spec["group"] in medium.GROUPS+reel3.GROUPS:
        from components.stage import render
        render(im,Lyr,spec,t,i,n,accent,read)
        return
    if demo and ("media" in spec["inputs"] or "pair" in spec["inputs"]):
        local=t
        if spec["id"]=="freeze-annotate":
            left,right=round(n*.32),round(n*.63)
            local=(i if i<left else left if i<right else i-right+left+1)/max(n-1,1)
        a=specimen(im.size,local)
        if "pair" in spec["inputs"]:b=specimen(im.size,t,True)
    else:
        if "media" in spec["inputs"] or "pair" in spec["inputs"]:
            # Composite onto an empty stage, never onto a second copy of the
            # incoming shot (otherwise a reveal of a static input is invisible).
            a=im.copy()
            im.paste(D,(0,0,w,h))
        if read is not None:
            b=solid(im.size,D)
            incoming=fit(read(i),w,h)
            b.paste(incoming,((w-incoming.width)//2,(h-incoming.height)//2))
    # Only built-in groups from the local registry, never a module supplied by a project.
    group=spec["group"]
    module={"type":"shot_type","cut":"shot_cut","light":"shot_light","ui":"shot_ui"}[group]
    import_module("components."+module).draw(im,Lyr,t,i,n,accent,a,b)
    if demo:
        # ID and clock rails belong to the showcase, never to a production shot.
        width=72 if w>h else 88
        d=ImageDraw.Draw(im)
        d.rectangle((0,0,w,width),fill=D)
        d.rectangle((0,h-width,w,h),fill=D)
        x=52
        c.text(im,f'{spec["number"]:02d}   /   40',x,width/2,29,L,800)
        c.text(im,spec["label"],x+195,width/2,32,F,750)
        c.text(im,"样本   ·   "+spec["group"].upper(),w-x,width/2,24,T,620,1)
        c.text(im,spec["id"],x,h-width/2,26,F,650)
        c.line(im,w*.58,h-width/2,w-x,h-width/2,"#303950",4)
        c.line(im,w*.58,h-width/2,w*.58+(w*.42-x)*t,h-width/2,L,4)
