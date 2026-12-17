"""An original silent orbital title built only from reusable scene primitives."""
import cv2 as cv
import numpy as np
from PIL import Image

from components import canvas as c
from components.vector import from_svg


GOLD, ICE = "#ffcb79", "#e8f7ff"
BACK = "M960 256 C927 191 703 238 460 362 C217 486 47 639 80 704"
FRONT = "M80 704 C113 769 337 722 580 598 C823 474 993 321 960 256"
FLIGHT = BACK + FRONT[len("M80 704"):]


def sky(w,h,cx,cy):
    rng=np.random.default_rng(321)
    y,x=np.mgrid[0:h,0:w].astype(np.float32)
    r=np.hypot(x-cx,y-cy)
    haze=np.exp(-r**2/430**2)
    a=np.array([4,9,24])+haze[...,None]*[12,57,105]
    a+=np.exp(-abs(r-318)/52)[...,None]*[6,44,81]
    a+=rng.normal(0,1.6,(h,w,1))
    im=Image.fromarray(np.uint8(np.clip(a,0,255)))
    for _ in range(1450):
        u,v=rng.integers([1,1],[w-1,h-1])
        bright=float(rng.random()**4)
        color=tuple(int(31+bright*k) for k in (176,198,223))
        c.circ(im,u,v,1 if bright>.7 else .45,color)
    for u,v in [(cx-386,cy-279),(cx+310,cy+251),(cx+118,cy-380),(cx-162,cy+365)]:
        c.line(im,u-8,v,u+8,v,"#91c4db",1)
        c.line(im,u,v-8,u,v+8,"#91c4db",1)
        c.circ(im,u,v,2,ICE)
    return im


def planet():
    # A directional limb, turbulent latitude bands and sunlit wisps, no downloaded textures.
    n=768
    y,x=np.mgrid[-1:1:768j,-1:1:768j].astype(np.float32)
    rng=np.random.default_rng(88)
    r=np.hypot(x,y)
    z=np.sqrt(np.maximum(0,1-r*r))
    lat=.38*x+.81*y-.29*z
    wind=np.zeros_like(y)
    for m in (7,16,33,61,144,301):
        wind+=cv.resize(rng.standard_normal((m,m),dtype=np.float32),(n,n),
                        interpolation=cv.INTER_CUBIC)*(.052*(m/7)**-.72)
    v=lat+.68*wind
    bands=np.sin(v*29+3*np.sin(11*v))*.12+np.sin(v*107)*.07+np.sin(v*218)*.038
    wave=np.exp(-((v+.21)/.15)**2)
    light=np.clip(-.65*x-.81*y+.014*z+.12,0,1)
    clouds=np.clip(.28+bands+wave*.36+.23*np.cos(9*v)+wind,0,1)
    ocean=np.array([9,38,115])+clouds[...,None]*[40,138,136]
    color=np.array([3,8,22])+ocean*light[...,None]**1.36
    rim=np.exp(-np.abs(1-r)*22)*(.14+.86*light)
    color+=rim[...,None]*[101,147,152]
    sun=np.exp(-np.abs(1-r)*75)*np.exp(-((x+.88)**2+(y+.48)**2)*2.6)
    color+=sun[...,None]*[200,89,32]
    color+=rng.normal(0,2,(n,n,1))
    return Image.fromarray(np.uint8(np.clip(color,0,255)))


def build(title,subtitle,portrait):
    w,h=(1080,1920) if portrait else (1920,1080)
    cx,cy=(540,566) if portrait else (1350,531)
    tx,ty=(131,1150) if portrait else (134,300)
    ox,oy=cx-520,cy-480
    controls=dict(
        launch={"spring":dict(start=2,stiffness=104,mass=1.3,damping=12)},
        flare={"spring":dict(start=133,stiffness=162,damping=12)},
        open=[[0,.16,"smooth"],[38,1]], typein=[[3,0,"smooth"],[36,1]],
        back=[[9,0],[72,1]],front=[[72,0],[135,1]],
        travel=[[9,0],[135,1]], occlude=[[0,631,"hold"],[72,0]])
    def link(key,mul=1,add=0):
        return dict(bind=key,mul=mul,add=add)
    layers=[dict(name="sky",kind="media",src="sky")]
    nodes={}
    groups={"system":dict(x=ox,y=oy),
            "words":dict(x=link("launch",87,-87),y=link("launch",-40,40))}
    def add(name,layer,**cfg):
        layers.append(dict(layer,name=name))
        nodes[name]=cfg

    def path(name,d,color,width,**cfg):
        add(name,dict(kind="vector",box=[0,0,1040,960],viewBox=[0,0,1040,960],
                      d=d,stroke=color,width=width), parent="system",**cfg)

    path("guide",FLIGHT,ICE,1,opacity=.32)
    path("rear",BACK,GOLD,3,draw=link("back"),blend="screen")
    add("world",dict(kind="media",src="planet",decor=True,radius=316,box=[204,164,632,632]),
        parent="system",rotate=[[0,-12],[167,12]],
        mask=dict(kind="ellipse",x=link("open",-360,cx),y=link("open",-360,cy),
                  w=link("open",720),h=link("open",720),feather=10))
    path("ring",FRONT,GOLD,3,draw=link("front"),blend="screen",
         effects=[dict(kind="glow",color="#ffa23f",amount=3,radius=5)])
    # The front and back halves have identical arc length by central symmetry.
    icon = from_svg('<svg viewBox="0 0 100 80"><path fill="#fff2cb" d="M3 3 L97 40 L3 77 L24 40 Z"/>'
                    '<path fill="#f4a546" d="M24 40 L97 40 L3 77 Z"/></svg>',"craft",[476,445,88,70])
    groups["flight"]=dict(parent="system",pivot=[520,480],follow=dict(d=FLIGHT,progress=link("travel"),orient=True),
                          scale=link("flare",.28,.88),opacity=[[0,0],[9,1]],
                          mask=dict(kind="ellipse",x=cx-315.5,y=cy-315.5,w=link("occlude"),
                                    h=link("occlude"),invert=True,feather=1.5),
                          effects=[dict(kind="glow",color="#ffb149",radius=12,amount=1.4)])
    add("craft-0",icon[0],parent="flight",
        morph=dict(d="M50 0 L60 29 L96 40 L60 51 L50 80 L40 51 L4 40 L40 29 Z",
                   progress=[[131,0,"smooth"],[149,1]]))
    add("craft-1",icon[1],parent="flight",opacity=[[131,1],[140,0]])
    path("beacon","M960 184 V207 M960 305 V328 M888 256 H911 M1009 256 H1032",
         GOLD,3,pivot=[960,256],scale=link("flare",.56,.36),opacity=[[130,0],[139,1]],
         rotate=link("flare",43),blend="screen")

    def caption(name,text,box,size,weight,color,**cfg):
        add(name,dict(kind="reveal",text=text,box=box,size=size,weight=weight,
                      color=color,rise=0),parent="words",**cfg)
    caption("overline","O R B I T A L    /    0 2",[tx+12,ty-54,621,47],31,650,GOLD,
            opacity=[[0,.25],[20,1]])
    caption("title",title,[tx,ty+26,690,311],298,870,ICE,
            letters=dict(progress=link("typein"),turn=-16,stagger=.57,scale=.58,lift=80))
    caption("deck",subtitle,[tx+12,ty+389,680,78],46,530,ICE,
            mask=dict(kind="rect",x=tx-30,y=ty+330,w=[[25,0,"smooth"],[60,795]],h=220,feather=11))
    add("underline",dict(kind="vector",box=[tx+10,ty+352,617,14],viewBox=[0,0,617,14],
                        d="M1 7 H616",stroke=GOLD,width=2),
        parent="words",draw=[[12,0,"quick"],[62,1]])
    seg=dict(id="orbit",label=title,frames=168,layers=layers,
             scene=dict(controls=controls,groups=groups,nodes=nodes))
    return seg,{"sky":sky(w,h,cx,cy),"planet":planet()}
