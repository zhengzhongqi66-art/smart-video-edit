"""Shared 2x drawing space, procedural demo artwork and media adapters."""
from importlib import import_module
from functools import lru_cache
from math import pi, sin, cos, tau, exp, sqrt, atan2
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from components.shotpaint import c, word, stamp, solid, blend, go, pop, sat, span, zoom

ink="#101320"
milk="#f6f0df"
heat="#ff503b"
lime="#d8ff59"
cyan="#62ede5"
violet="#9682ff"
gold="#ffb443"
navy="#20263c"
pink="#ff72af"
blue="#224de9"


def mix(a,b,q):return a+(b-a)*q


def ease(t,a=0,b=1):
    x=span(t,a,b)
    return x*x*(3-2*x)


def rgb(col):return np.array(Image.new("RGB",(1,1),col).getpixel((0,0)),np.float32)


def gradient(im,colors,field):
    v=np.clip(field,0,1)*(len(colors)-1)
    out=np.stack([np.interp(v,range(len(colors)),channel) for channel in np.array([rgb(k) for k in colors]).T],axis=2)
    im.paste(c.re(Image.fromarray(out.astype("uint8")),*im.size))


def warp(im,src,corners):
    """Project into an arbitrary quad, clipped to its screen footprint."""
    p=np.float32(corners)*2
    lo=np.maximum(np.floor(p.min(0)).astype(int),0)
    hi=np.minimum(np.ceil(p.max(0)).astype(int),im.size)
    if min(hi-lo)<2 or abs(cv2.contourArea(p))<5:return
    if max(hi-lo)<max(src.size)*.7:
        f=max(hi-lo)/max(src.size)
        src=c.re(src,src.width*f,src.height*f)
    w,h=src.size
    mat=cv2.getPerspectiveTransform(np.float32([[0,0],[w,0],[w,h],[0,h]]),np.float32(p-lo))
    rgba=cv2.warpPerspective(np.asarray(src.convert("RGBA")),mat,tuple(hi-lo))
    card=Image.fromarray(rgba)
    im.paste(card,tuple(lo),card.getchannel(3))


@lru_cache(6)
def poster(size,alt):
    # Original prints: heliograph and tape. No external artwork or text.
    w,h=size;x=w/2;y=h/2;u=min(w,h)
    im=solid(size,"#112249" if alt else "#ff7148")
    d=ImageDraw.Draw(im)
    if alt:
        for j in range(-22,23):
            c.line(im,x+j*u*.105,0,x+j*u*.105-h*.24,h,"#26416a",2)
        for j in range(17):
            r=u*(.76-j*.031)
            c.circ(im,x,y,r,None,blend("#1e5487",cyan,j/20),4)
        for j in range(44):
            a=tau*j/44
            c.line(im,x+u*.41*cos(a),y+u*.41*sin(a),x+u*.46*cos(a),y+u*.46*sin(a),milk,4)
        for f,col in [(.409,ink),(.39,cyan),(.34,ink),(.29,milk),(.24,blue),(.11,ink),(.065,milk)]:
            c.circ(im,x,y,u*f,col)
        for j in range(8):
            a=j*tau/8
            c.circ(im,x+u*.175*cos(a),y+u*.175*sin(a),.046*u,ink)
        c.circ(im,x,y,u*.026,ink)
    else:
        for j in range(24):
            a=j*tau/24
            d.polygon([(x,y),(x+2*w*cos(a),y+2*w*sin(a)),(x+2*w*cos(a+.108),y+2*w*sin(a+.108))],fill="#ff8552")
        c.circ(im,x,y,u*.406,"#ffe798")
        for j in range(30):
            c.circ(im,x,y,(.42+j*.01)*u,None,"#ffe798",2)
        for j in range(14):
            a=tau*j/14
            pts=[(x+u*.357*cos(a+z*.13),y+u*.357*sin(a+z*.13)) for z in (-1,0,1)]
            pts.append((x+u*.088*cos(a+.33),y+u*.088*sin(a+.33)))
            d.polygon(pts,fill="#bd2039" if j%2 else ink)
        c.circ(im,x,y,u*.155,ink)
        c.circ(im,x,y,u*.112,milk)
        c.circ(im,x,y,u*.053,heat)
    return im


def plate(size,t,alt=False):
    img=poster(size,alt)
    return zoom(img,1.04+.09*ease(t),(.5+.24*sin(t*5),.45))


class Stage:
    def __init__(self,im,l,t,i,n,A,a,b):
        self.im=im
        self.w,self.h=(v/2 for v in im.size)
        self.x,self.y=self.w/2,self.h/2
        self.t,self.i,self.n=t,i,n
        self.a,self.b,self.A=a,b,A
        self.text=l.get("text","")
        self.items=l.get("items",[])
        self.value=l.get("value")
        self.demo=l.get("demo",False)
        self.k=l["shot"]
        self.d=ImageDraw.Draw(im)

    def bg(self,col=ink):self.im.paste(col,(0,0,*self.im.size))

    def txt(self,s,x,y,size,col=milk,weight=800,limit=0,align=.5,o=1):
        if not s or o<=0:return
        m=word(s,size*2,col,weight,(limit or self.w*.9)*2)
        stamp(self.im,m,x*2+(.5-align)*m.width,y*2,o)

    def rect(self,x,y,w,h,col=None,r=0,edge=None,sw=1):
        if min(w,h)>0:c.box(self.im,x*2,y*2,w*2,h*2,r*2,col,edge,max(1,round(sw*2)))

    def dot(self,x,y,r,col=None,edge=None,sw=1):
        if r>0:c.circ(self.im,x*2,y*2,r*2,col,edge,max(1,round(sw*2)))

    def line(self,x,y,u,v,col=milk,sw=1):c.line(self.im,2*x,2*y,2*u,2*v,col,max(1,round(2*sw)))

    def poly(self,pts,col):self.d.polygon([(round(x*2),round(y*2)) for x,y in pts],col)

    def path(self,pts,col,sw=1):
        if len(pts)>1:self.d.line([(round(x*2),round(y*2)) for x,y in pts],col,round(2*sw),joint="curve")

    def arc(self,x,y,r,a,b,col,sw=2):
        if b>a and r>0:self.d.arc(c.rr(((x-r)*2,(y-r)*2,(x+r)*2,(y+r)*2)),a,b,col,round(2*sw))

    def card(self,src,x,y,w,h,r=8,o=1):
        if min(w,h)>1 and o>0:c.tile(self.im,src,(x-w/2)*2,(y-h/2)*2,w*2,h*2,r*2,o=o)

    def glow(self,x,y,r,col,q=1):
        if q<=0 or r<2:return
        a,b,u,v=c.rr((max(0,2*(x-r)),max(0,2*(y-r)),min(self.w*2,2*(x+r)),min(self.h*2,2*(y+r))))
        if u<=a or v<=b:return
        yy,xx=np.mgrid[0:60,0:60]
        f=((xx/59*(u-a)+a-2*x)**2+(yy/59*(v-b)+b-2*y)**2)/(4*r*r)
        mask=Image.fromarray(np.uint8(np.clip(255*q*np.maximum(0,1-f)**3,0,255)))
        self.im.paste(col,(a,b,u,v),c.re(mask,u-a,v-b))

    def grid(self,gap=40,col=navy):
        for j in range(-20,21):
            self.line(self.x+j*gap,0,self.x+j*gap,self.h,col,.5)
            self.line(0,self.y+j*gap,self.w,self.y+j*gap,col,.5)

    def rails(self,spec):
        w,h=self.w,self.h
        for y in (0,h-32):self.rect(0,y,w,32,"#0a0d15")
        self.txt(str(spec["number"]).zfill(3),18,16,15,lime,840,50,0)
        self.txt(spec["label"],73,16,14,milk,700,200,0)
        self.txt(spec["group"].upper()+("   /   03" if spec["number"]>111 else "   /   02"),w-18,16,11,cyan,660,180,1)
        self.txt(spec["id"],18,h-16,11,milk,580,w*.54,0)
        self.line(w*.62,h-16,w-18,h-16,navy,2)
        self.line(w*.62,h-16,w*.62+(w*.38-18)*self.t,h-16,lime,2)


def render(im,l,spec,t,i,n,A,read):
    example=plate
    if spec["number"]>111 and l.get("demo"):
        from components.spatial import artwork as example
    a=b=None
    if "media" in spec["inputs"] or "pair" in spec["inputs"]:
        a=example(im.size,t) if l.get("demo") else im.copy()
        if "pair" in spec["inputs"]:
            if l.get("demo"):b=example(im.size,t,True)
            else:
                raw=read(i)
                b=solid(im.size,ink)
                f=min(im.width/raw.width,im.height/raw.height)
                tile=c.re(raw,f*raw.width,f*raw.height)
                b.paste(tile,((im.width-tile.width)//2,(im.height-tile.height)//2))
    s=Stage(im,l,t,i,n,A,a,b)
    s.bg()
    import_module("components.shot_"+spec["group"]).draw(s)
    if s.demo:s.rails(spec)
