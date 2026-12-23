"""Frame-addressable alpha-mask motion. No audio, MIDI or project IO."""
from functools import lru_cache
import math
import cv2 as cv
import numpy as np
from PIL import Image, ImageColor
from .canvas import glyph


def validate(layer, frames):
    x,y,w,h = layer["box"]
    if w < 96 or h < 48:
        raise ValueError("流动图层区域过小")
    for key,low,high in (("bend",-.2,.2),("dust",0,1),("softness",0,1)):
        if not low <= layer.get(key,0) <= high:
            raise ValueError("动效参数越界："+key)
    for name in ("ink","halo"):
        if len(ImageColor.getrgb(layer.get(name,"#ffffff"))) != 3:
            raise ValueError("流光颜色需要 RGB")
    if layer["kind"]=="printtone":
        if not 0<=layer.get("vignette",.3)<=.8:
            raise ValueError("暗角强度越界")
    elif layer["kind"]=="trail":
        if not 1<=layer.get("width",2)<=12:
            raise ValueError("引导线宽度越界")
    elif layer["kind"] == "scoreflow":
        events = layer["events"]
        if not 1 <= len(events) <= 20000 or any(
            len(e)!=3 or not all(math.isfinite(v) for v in e)
            or not 0<=e[0]<frames or not 0<=e[1]<=127 or int(e[1])!=e[1] or e[2]<=0
            for e in events) or any(a[0]>=b[0] for a,b in zip(events,events[1:])):
            raise ValueError("跟奏事件须在段内按时间递增")
    else:
        if not 0 < len(layer["text"]) <= 100 or not layer["text"].strip() or "\n" in layer["text"]:
            raise ValueError("聚字需要单行短文案")
        if not layer.get("font"):
            raise ValueError("聚字需要字体 ID")


def axis(x, bend):
    return bend*np.sin(2*np.pi*(x-.5))


def envelope(x):
    return np.clip((x-.04)/.34,0,1)*np.clip((.98-x)/.22,0,1)


@lru_cache(8)
def field(w,h,bend):
    x=np.arange(w,dtype="f")
    return np.tile(x,(h,1)), np.arange(h,dtype="f")[:,None]-h*axis(x/w,bend)


def shape_dust(mask, progress, strength, seed=0):
    """Gather into any grayscale silhouette. Zero progress is fully formed."""
    out=np.zeros_like(mask)
    if not strength or not 0<progress<1:
        return out
    h,w=mask.shape
    ys,xs=np.where(mask>120)
    if not len(xs):
        return out
    rng=np.random.default_rng(seed)
    idx=rng.integers(len(xs),size=min(1800,len(xs)))
    dx,dy,light=rng.random((3,len(idx)))
    x=(xs[idx]+progress*w*(.08+.42*dx)).astype(int)
    y=(ys[idx]+progress*h*(dy-.5)).astype(int)
    ok=(x<w)&(y>=0)&(y<h)
    out[y[ok],x[ok]]=np.uint8(255*strength*np.sin(progress*np.pi)*(.3+.7*light[ok]))
    return cv.dilate(out, np.ones((2,2),np.uint8))


@lru_cache(3)
def shade(w,h,amount):
    x=np.linspace(-1,1,w,dtype="f")
    y=np.linspace(-1,1,h,dtype="f")[:,None]
    return cv.merge([np.uint8(255*(1-amount*(x*x+y*y)/2))]*3)


def composite(frame, layer, i, n, opacity):
    x,y,w,h=layer["box"]
    if layer["kind"]=="printtone":
        base=frame.crop((x,y,x+w,y+h)).convert("RGB")
        # Low saturation, warm highlights. An independent layer so clean renders skip it.
        matrix=np.float32([[.91,.15,.02,-5],[.06,.96,.02,-5],[.06,.16,.78,-9]])
        rgb=cv.transform(np.asarray(base),matrix)
        tinted=Image.fromarray(cv.multiply(rgb,shade(w,h,layer.get("vignette",.3)),scale=1/255))
        frame.paste(Image.blend(base,tinted,opacity),(x,y))
        return
    if layer["kind"]=="trail":
        mask=np.zeros((h,w),np.uint8)
        tip=round((w-1)*i/max(1,n-1))
        cv.line(mask,(0,h//2),(tip,h//2),192,int(layer.get("width",2)),cv.LINE_AA)
        cv.circle(mask,(tip,h//2),max(3,h//22),255,-1,cv.LINE_AA)
        mask=cv.multiply(mask,np.broadcast_to(np.uint8(255*envelope(np.arange(w)/w)),mask.shape),scale=1/255)
    elif layer["kind"]=="scoreflow":
        from .scoreflow import strip
        mask=strip(layer,i,w,h)
    else:
        from .typefaces import weight_for
        art=glyph(layer["text"],min(160,h),weight_for(layer),"#ffffff",layer["font"])
        factor=min(.92*w/art.width,.62*h/art.height)
        alpha=art.getchannel("A").resize((max(1,int(art.width*factor)),max(1,int(art.height*factor))),Image.Resampling.LANCZOS)
        mask=np.zeros((h,w),np.uint8)
        l,t=(w-alpha.width)//2,(h-alpha.height)//2
        mask[t:t+alpha.height,l:l+alpha.width]=np.asarray(alpha)
        phase=max(0,1-i/max(1,min(n*.3,30)))
        dots=shape_dust(mask,phase,layer.get("dust",.8))
        mask=cv.max(cv.convertScaleAbs(mask,alpha=1-phase),dots)
    bend=layer.get("bend",0)
    if bend:
        mask=cv.remap(mask,*field(w,h,bend),cv.INTER_LINEAR)
    glow=cv.resize(cv.GaussianBlur(cv.resize(mask,(max(1,w//6),max(1,h//6)),interpolation=cv.INTER_AREA),(0,0),2),(w,h))
    base=frame.crop((x,y,x+w,y+h)).convert("RGB")
    for key,default,a,gain in (("halo","#427cd9",glow,layer.get("softness",.55)),("ink","#efcc91",mask,1)):
        base.paste(ImageColor.getrgb(layer.get(key,default)),(0,0,w,h),
                   Image.fromarray(cv.convertScaleAbs(a,alpha=gain*opacity)))
    frame.paste(base,(x,y))
