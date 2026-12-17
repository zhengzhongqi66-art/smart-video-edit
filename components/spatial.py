"""Local perspective projection, outline drawing, procedural plates and particle primitives."""
from functools import lru_cache
from math import sin,cos,pi,tau
from PIL import Image,ImageDraw
import numpy as np
import cv2
from components.stage import c, gradient, blend, solid, mix, sat, ease, rgb, word, stamp, zoom

midnight="#090a19"
ice="#99f7ec"
brass="#ffd790"
rose="#ff5d66"
parchment="#ffefcb"
space="#23203c"


@lru_cache(4)
def art(size,alt):
    w,h=size
    im=solid(size,midnight)
    yy,xx=np.mgrid[0:216,0:384]
    v=yy/216;u=xx/384
    if not alt:
        gradient(im,["#070c22","#203887","#ea82bd","#fa634c"],v*.66+.19*u)
        for j in range(280):
            c.circ(im,(j*.61803%1)*w,(j*.4281%1)*h*.62,1+j%3*.41,"#c0ddff")
        x=w*.52;y=h*.42;r=min(w,h)*.261
        for j in range(4):
            c.circ(im,x,y,r*(1.16+j*.29),None,"#7989d5",1)
        c.circ(im,x,y,r,"#ffeacc")
        for m in range(210):
            p=m/209
            col=blend("#55fffa","#6341ba",p) if p<.68 else blend("#8763ec","#130937",(p-.68)/.32)
            pts=[]
            for j in range(-2,w+8,6):
                z=j/w
                height=.54+.45*p+.102*sin(z*8.7+3*p)+.062*sin(13*z-2*p)+.019*sin(35*z+6*p)
                pts.append((j,round(h*height)))
            d=ImageDraw.Draw(im)
            d.polygon(pts+[(w,h),(0,h)],fill="#110e32")
            d.line(pts,fill=col,width=2 if m%7==0 else 1)
    else:
        gradient(im,["#510a3e","#e93748","#ffac54","#ffe8a2"],v*1.09+.115*u)
        x=w*.45;y=h*.41;r=min(w,h)*.241
        for j in range(15):c.circ(im,x,y,r*(1.05+j*.064),None,"#ffac79",2)
        c.circ(im,x,y,r,"#ffe8a3")
        for j,col in enumerate(("#ce3034","#9b2045","#671139","#37102e","#190f29")):
            pts=[(i,round(h*(.52+.081*j+.094*sin(i/w*6+1.4*j)+.039*sin(i/w*12-1.7*j)))) for i in range(0,w+6,5)]
            ImageDraw.Draw(im).polygon(pts+[(w,h),(0,h)],fill=col)
            ImageDraw.Draw(im).line(pts,"#fd965c",3)
        for j in range(6):
            u=w*(.34+j*.046);v=h*(.31+.07*cos(2*j))
            ImageDraw.Draw(im).line(c.rr((u-17,v-7,u,v+4,u+15,v-8)),midnight,4)
    return im


def artwork(size,t,alt=False):
    return zoom(art(size,alt),1+.07*ease(t),(.4+.13*sin(5*t),.47))


def project(x,y,w,h,yaw=0,pitch=0,roll=0,z=0,lens=950):
    """Rotate a front-facing rectangle about its centre, then project from a pinhole."""
    pts=[]
    for u,v in ((-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)):
        a=u*cos(yaw)+v*sin(pitch)*sin(yaw)
        b=v*cos(pitch)
        depth=z+u*sin(yaw)-v*sin(pitch)*cos(yaw)
        q=lens/max(90,lens+depth)
        pts.append((x+q*(a*cos(roll)-b*sin(roll)),y+q*(b*cos(roll)+a*sin(roll))))
    return pts


def plane(s,src,pts):
    p=np.float32(pts)*2
    if abs(cv2.contourArea(p))<2:return
    lo=np.maximum(np.floor(p.min(0)).astype(int),0)
    hi=np.minimum(np.ceil(p.max(0)).astype(int),s.im.size)
    if min(hi-lo)<2:return
    w,h=src.size
    mat=cv2.getPerspectiveTransform(np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]]),np.float32(p-lo))
    pix=cv2.warpPerspective(np.asarray(src),mat,tuple(hi-lo),borderMode=cv2.BORDER_REPLICATE)
    mask=np.zeros(pix.shape[:2],"uint8")
    cv2.fillConvexPoly(mask,np.rint(p-lo).astype("int32"),255,lineType=cv2.LINE_AA)
    s.im.paste(Image.fromarray(pix),tuple(lo),Image.fromarray(mask))


def trace(s,pts,p,col,sw=2):
    if p<=0:return
    q=sat(p)*(len(pts)-1)
    j=int(q)
    end=pts[j] if j==len(pts)-1 else tuple(mix(a,b,q-j) for a,b in zip(pts[j],pts[j+1]))
    s.path(pts[:j+1]+[end],col,sw)
    return end


def wire(s,pts,col=ice,q=1,sw=2):
    return trace(s,pts+[pts[0]],q,col,sw)


def frame(s,src,x,y,w,h,yaw=0,pitch=0,roll=0,z=0,edge=None):
    if min(w,h)<1:return
    pts=project(x,y,w,h,yaw,pitch,roll,z)
    plane(s,src,pts)
    if edge:wire(s,pts,edge,1,1)
    return pts


def pieces(src,n,m):
    w,h=src.size
    return [src.crop(c.rr((j*w/n,i*h/m,(j+1)*w/n,(i+1)*h/m))) for i in range(m) for j in range(n)]


def tiles(src,w=384):
    return c.re(src,w,w*src.height/src.width)


def glint(s,u,v,r,col=brass,angle=0):
    if r<1:return
    s.glow(u,v,r*1.4,col,.61)
    for j in range(4):
        a=angle+pi*j/2
        f=r*(1 if j%2==0 else .62)
        s.poly([(u-4*sin(a),v+4*cos(a)),(u+cos(a)*f,v+sin(a)*f),(u+4*sin(a),v-4*cos(a))],"#fffbe9")
    s.dot(u,v,3,"#ffffff")


def sparks(s,count=120,col=brass):
    for j in range(count):
        u=s.w*((j*.61803399+.024*sin(j*17+s.t*4))%1)
        v=s.h*((j*.382819-s.t*(.08+.037*(j%5)))%1)
        s.dot(u,v,.38+(j%4)*.36,blend(midnight,col,.54+.43*cos(j*11+6*s.t)))


@lru_cache(5)
def cloud(seed,n):
    return np.random.default_rng(seed).normal(size=(n,3)).astype("float32")


def chrome(s,txt,x,y,size,limit,t):
    m=word(txt,2*size,ice,940,2*limit)
    h,w=m.height,m.width
    yy,xx=np.mgrid[0:h,0:w]
    field=(.5+.5*np.cos(5*yy/h+2.4*xx/w+5*t+.6*np.cos(9*xx/w)))
    layer=solid(m.size,midnight)
    gradient(layer,["#312b92","#6894ff","#8affff","#fff9e8","#ef79bd","#9f5cfa"],field)
    left,top=c.rr((x*2-w/2,y*2-h/2))
    s.im.paste(layer,(left,top),m.getchannel(3))
