"""Screen-space lighting, seeded emitters, plane projection and shutter integration."""
from functools import lru_cache
from math import radians, sin, cos
import re

import cv2 as cv
import numpy as np
from PIL import Image, ImageChops, ImageFilter

from components import bridge


CAMERA = dict(x=(0,-8192,8192),y=(0,-8192,8192),z=(0,-12000,12000),
              roll=(0,-3600,3600),focal=(1400,100,12000),focus=(0,-12000,12000),
              aperture=(0,0,120))
PLANE = dict(z=(0,-12000,12000),yaw=(0,-85,85),pitch=(0,-85,85))
LIGHTS = dict(
    light=dict(x=(0,-16384,16384),y=(0,-16384,16384),width=(120,1,8000),
               height=(120,1,8000),angle=(0,-3600,3600),amount=(1,0,5)),
    bloom=dict(radius=(12,0,48),threshold=(160,0,254),amount=(1,0,8)))


def tracks(spec, schema, count, controls):
    from components.scene import Track, fields
    fields(spec,set(schema))
    return {k:Track(spec.get(k,v),count,controls,(lo,hi)) for k,(v,lo,hi) in schema.items()}


def project(matrix, pivot, canvas, camera, plane):
    """Apply a local plane tilt in world axes, then a common pinhole camera."""
    from components.scene import require
    w,h=canvas[:2]
    cx,cy=w*.5,h*.5
    focal=camera["focal"]
    depth=focal+plane["z"]-camera["z"]
    require(depth>=32,"图层位于摄影机后方或太近")
    px,py,_=matrix @ [*pivot,1.]
    eye=np.array([cx+camera["x"],cy+camera["y"]])
    move=np.array([[1.,0.,-px],[0.,1.,-py],[0.,0.,1.]])
    yaw,pitch,roll=map(radians,(plane["yaw"],plane["pitch"],-camera["roll"]))
    # Rodrigues composes the same Y/X rotations for every point on a plane.
    rot=cv.Rodrigues(np.array([0.,yaw,0.]))[0] @ cv.Rodrigues(np.array([pitch,0.,0.]))[0]
    rot[:,2]=[px-eye[0],py-eye[1],depth]
    intrinsic=np.array([[focal*cos(roll),-focal*sin(roll),cx],
                        [focal*sin(roll),focal*cos(roll),cy],[0.,0.,1.]])
    transform=intrinsic @ rot @ move @ matrix
    blur=min(36.,camera["aperture"]*abs(plane["z"]-camera["focus"])/depth)
    return transform,blur,depth


@lru_cache(64)
def _exposure(angle,samples):
    return tuple(tuple(row) for row in bridge._batch(mode="exposure",angle=angle,samples=samples))


def shutter(spec):
    from components.scene import fields, number, require
    fields(spec,{"angle","samples"})
    samples=spec.get("samples",5)
    require(type(samples) is int and 2<=samples<=12,"快门采样须为 2–12")
    angle=number(spec.get("angle",180),0,360)
    return _exposure(angle,samples) if angle else ((0.,1.),)


def integrate(parts):
    """Average exposures in premultiplied RGBA. Empty samples retain their time weight."""
    if not parts:
        return None
    x=min(l for (_,l,t),weight in parts)
    y=min(t for (_,l,t),weight in parts)
    r=max(l+im.width for (im,l,t),weight in parts)
    b=max(t+im.height for (im,l,t),weight in parts)
    buf=np.zeros((b-y,r-x,4),np.float32)
    for (im,l,t),weight in parts:
        roi=buf[t-y:t-y+im.height,l-x:l-x+im.width]
        roi+=np.asarray(im.convert("RGBa"))*np.float32(weight)
    arr=np.clip(np.rint(buf),0,255).astype("uint8")
    return Image.frombytes("RGBa",(r-x,b-y),arr.tobytes()).convert("RGBA"),x,y


def defocus(im,radius):
    """Filter a scalar mask or premultiplied patch at the appropriate resolution."""
    factor=min(6,max(1,int(radius/3)))
    if factor==1 or min(im.size)<64:
        return im.filter(ImageFilter.GaussianBlur(radius))
    size=(round(im.width/factor),round(im.height/factor))
    pixels=cv.resize(np.asarray(im),size,interpolation=cv.INTER_AREA)
    small=Image.frombytes(im.mode,size,pixels.tobytes()).filter(ImageFilter.GaussianBlur(radius/factor))
    out=cv.resize(np.asarray(small),im.size,interpolation=cv.INTER_LINEAR)
    return Image.frombytes(im.mode,im.size,out.tobytes())


def lighting(patch, fx, color, origin):
    """A directional pool of light, or highlight-only bloom. Color never replaces coverage."""
    alpha=patch.getchannel("A")
    if fx["kind"]=="light":
        x,y=origin
        a=radians(fx["angle"])
        xx=np.arange(patch.width,dtype=np.float32)[None,:]+x-fx["x"]
        yy=np.arange(patch.height,dtype=np.float32)[:,None]+y-fx["y"]
        u=(xx*cos(a)+yy*sin(a))/fx["width"]
        v=(yy*cos(a)-xx*sin(a))/fx["height"]
        mask=Image.fromarray(np.minimum(255,255*fx["amount"]*np.exp(-.5*(u*u+v*v))).astype("uint8"))
        out=ImageChops.screen(patch.convert("RGB"),Image.new("RGB",patch.size,color))
        out=Image.composite(out,patch.convert("RGB"),mask)
        out.putalpha(alpha)
        return out
    threshold=fx["threshold"]
    bright=patch.convert("L").point(lambda v:max(0,(v-threshold)*255/(255-threshold)))
    bright=ImageChops.multiply(bright,alpha)
    radius=fx["radius"]
    core=defocus(bright,radius*.32)
    halo=defocus(bright,radius)
    mask=Image.blend(core,halo,.65).point(lambda v:min(255,round(v*fx["amount"])))
    glow=Image.new("RGBA",patch.size,color)
    glow.putalpha(mask)
    return Image.alpha_composite(patch,glow)


def emitter(layer):
    from components.scene import fields, number, require
    cfg=layer.get("emitter",{})
    fields(cfg,{"count","seed","life","size","speed","gravity","angle","spread","mode","origin","color"})
    count,seed=cfg.get("count",96),cfg.get("seed",1)
    require(type(count) is int and 1<=count<=1600 and type(seed) is int and 0<=seed<2**31,
            "粒子数量或随机种子无效")
    mode=cfg.get("mode","dust")
    require(mode in ("dust","jet","burst"),"未知发射模式")
    origin=cfg.get("origin",[.5,.5])
    require(isinstance(origin,list) and len(origin)==2,"粒子原点应为两个比例数")
    for v in origin:
        number(v,0,1)
    color=cfg.get("color","accent")
    require(isinstance(color,str) and (color=="accent" or re.fullmatch("#[a-fA-F0-9]{6}",color)),
            "粒子颜色无效")
    return dict(count=count,seed=seed,life=number(cfg.get("life",3),.25,60),
                size=number(cfg.get("size",3),.25,48),speed=number(cfg.get("speed",80),0,6000),
                gravity=number(cfg.get("gravity",0),-4000,4000),angle=number(cfg.get("angle",-90),-3600,3600),
                spread=number(cfg.get("spread",360),0,360),mode=mode,origin=origin,color=color)


@lru_cache(64)
def _seeds(count,seed,cycle):
    return np.array(bridge._batch(mode="emitter",count=count,seed=seed,cycle=cycle),dtype=float)


def particles(layer,w,h,seconds,accent):
    cfg=emitter(layer)
    n,seed=cfg["count"],cfg["seed"]
    t=seconds/cfg["life"]
    cycle=int(t)
    data=_seeds(n,seed,cycle)
    if cfg["mode"]=="burst":
        if t>=1:
            return Image.new("RGBA",(w,h))
        age=np.full(n,t)
    else:
        age=data[:,0]+(t-cycle)
        renew=age>=1
        if renew.any():
            data=np.where(renew[:,None],_seeds(n,seed,cycle+1),data)
        age%=1
    _,u,v,s,d,sz,power=data.T
    if cfg["mode"]=="dust":
        x,y=w*u,h*v
    else:
        x,y=w*cfg["origin"][0],h*cfg["origin"][1]
    angle=np.deg2rad(cfg["angle"]+(d-.5)*cfg["spread"])
    elapsed=age*cfg["life"]
    length=elapsed*cfg["speed"]*(.45+.8*s)
    x=x+length*np.cos(angle)
    y=y+length*np.sin(angle)+.5*cfg["gravity"]*elapsed**2
    fade=np.clip(np.minimum(age*12,(1-age)*3),0,1)
    radius=np.maximum(5,np.rint((.3+sz)*cfg["size"]*16)).astype(int)
    alpha=np.rint(255*(.28+.72*power)*fade).astype(int)
    mask=np.zeros((h,w),np.uint8)
    ok=(x>=-64)&(y>=-64)&(x<w+64)&(y<h+64)&(alpha>0)
    for j in np.argsort(alpha):
        if ok[j]:
            cv.circle(mask,(round(x[j]*16),round(y[j]*16)),int(radius[j]),int(alpha[j]),-1,cv.LINE_AA,4)
    color=cfg["color"]
    im=Image.new("RGBA",(w,h),accent if color=="accent" else color)
    im.putalpha(Image.fromarray(mask))
    return im
