"""A reusable studio turntable title. Artwork is procedural, not a product photograph."""
from math import pi, sin, cos
import numpy as np
from PIL import Image,ImageDraw
from components import canvas as c

GOLD="#ffcf81"
IVORY="#fff1cd"
DARK="#190d08"


def plate(w,h,cx,cy):
    y,x=np.ogrid[:h,:w]
    u=(x-cx)/575
    v=(y-cy)/610
    haze=np.exp(-1.6*(u*u+v*v))
    rim=np.exp(-8*(v-.45)**2)*np.exp(-u*u)
    shade=np.exp(-((u-.38*v+.55)**2)*8)*np.exp(-(v+.45)**2)
    rgb=[12,8,9]+haze[...,None]*[90,36,8]+rim[...,None]*[63,30,6]+shade[...,None]*[38,19,8]
    rgb+=np.random.default_rng(12).normal(0,1.7,(h,w,1))
    return Image.fromarray(np.clip(rgb,0,255).astype("uint8"))


def metal(w,h):
    x=np.linspace(0,1,w)
    t=np.interp(x,[0,.04,.08,.15,.25,.42,.54,.73,.87,.93,.99,1],
                  [.2,.75,.5,.89,.6,.26,.13,.53,.97,.55,.26,.85])
    rgb=np.array([28,10,5])+t[:,None]**1.45*[234,188,113]
    return Image.fromarray(np.uint8(np.clip(np.broadcast_to(rgb,(h,w,3)),0,255)))


def bottle():
    y,x=np.mgrid[0:544,0:388]
    u,v=(x-194)/194,(y-272)/272
    edge=np.minimum(194-abs(x-194),272-abs(y-272))
    liquid=np.exp(-1.46*u*u-1.8*(v-.75)**2)
    rim=.5*np.exp(-((abs(u)-.84)/.046)**2)+.7*np.exp(-((abs(u)-.96)/.015)**2)
    t=.16+.48*liquid+.23*np.cos(5*u+1.3*v)+rim
    t+=.24*np.exp(-((u+.66)/.16)**2)+.37*np.exp(-((v+.78)/.04)**2)
    t+=.45*np.exp(-((v-.87)/.035)**2)
    t+=.025*np.sin(edge*1.13)+.012*np.sin(y*1.36)
    a=np.clip(t,0,1.4)
    rgb=np.array([24,7,3])+np.stack([a*200,a*a*109,a**3*48],axis=2)
    im=Image.fromarray(np.uint8(np.clip(rgb,0,255)))
    d=ImageDraw.Draw(im)
    for r,color,sw in [(2,GOLD,3),(7,"#743614",2),(13,"#ffdfa1",1),(23,"#391608",5),
                       (27,"#ffd785",1),(38,"#914414",2),(41,"#ffc865",1)]:
        d.rounded_rectangle((r,r,387-r,543-r),max(10,49-r),outline=color,width=sw)
    for x0 in (14,373):
        c.line(im,x0,74,x0,437,IVORY,3)
    c.box(im,61,122,266,300,5,"#150f0d",GOLD,2)
    c.box(im,68,129,252,286,3,None,"#93663f",1)
    for j in range(13):
        a=pi*j/13
        dx,dy=31*cos(a),31*sin(a)
        c.line(im,194-dx,190-dy,194+dx,190+dy,GOLD,1)
    c.circ(im,194,190,13,DARK,GOLD,2)
    c.text(im,"AMBRE",194,264,48,IVORY,550,.5)
    c.text(im,"N  O  C  T  U  R  N  E",194,310,16,GOLD,550,.5)
    c.line(im,173,345,215,345,GOLD,2)
    c.text(im,"N°  03",194,376,21,GOLD,480,.5)
    return im


def cap():
    im=metal(238,125)
    d=ImageDraw.Draw(im)
    for i in range(6,234,5):
        d.line((i,8,i,112),fill="#362010",width=2)
    d.rounded_rectangle((1,1,236,123),16,outline="#ffde95",width=3)
    for i in (6,113,117):
        c.line(im,6,i,232,i,"#2b1b0b",2)
    return im


def build(title,subtitle,portrait):
    w,h=(1080,1920) if portrait else (1920,1080)
    cx,cy=(540,775) if portrait else (1344,527)
    left,top=(170,1310) if portrait else (151,334)
    align=.5 if portrait else 0
    art=dict(studio=plate(w,h,cx,cy),glass=bottle(),lid=cap(),neck=metal(132,96))
    layers=[dict(kind="media",src="studio",name="base")]
    nodes={}
    def add(name,layer,**cfg):
        layers.append(dict(layer,name=name))
        nodes[name]=cfg

    def link(key,mul=1,add=0):
        return dict(bind=key,mul=mul,add=add)

    def light(strength):
        return dict(kind="light",x=link("scan",720,cx-345),y=cy,width=52,height=780,
                    angle=16,color="#ffedbb",amount=strength)

    def bloom(amount,r=10):
        return dict(kind="bloom",threshold=153,color=GOLD,amount=amount,radius=r)

    controls=dict(scan=[[41,0,"smooth"],[94,1]],turn=[[0,-33,"smooth"],[72,15,"smooth"],[148,-4]],
                  focus=[[0,530,"hold"],[16,530,"smooth"],[53,0,"hold"],[118,0,"smooth"],[144,-40]],
                  settle={"spring":dict(start=66,stiffness=175,damping=12)})
    camera=dict(x=[[0,170,"smooth"],[88,-90,"smooth"],[154,12]],
                y=[[0,-46,"smooth"],[138,15]],z=[[0,-180,"smooth"],[110,120,"smooth"],[155,0]],
                focal=1650,focus=link("focus"),aperture=53,roll=[[0,-4,"smooth"],[82,1,"smooth"],[145,0]])
    # World depth order is explicit, keeping the flat base plate and typography independent.
    backx=cx-485
    if not portrait:
        backx+=60
    backy=cy-480
    rings=" ".join(f"M{500-r} 500 a{r} {r} 0 1 0 {2*r} 0 a{r} {r} 0 1 0 {-2*r} 0 Z"
                   for r in (315,349,392,406,469,476))
    add("armillary",dict(kind="vector",box=[backx,backy,1000,1000],viewBox=[0,0,1000,1000],
                          d=rings,stroke="#f9bf72",width=2),
        plane=dict(z=530,yaw=link("turn",-.65)),opacity=.78,
        rotate=[[0,0],[155,70]],effects=[bloom(1.4,6)])
    add("dust",dict(kind="particles",box=[cx-500,cy-478,1000,950],
                     emitter=dict(mode="dust",count=205,seed=64,color="#ffda92",life=4,
                                  size=2.6,angle=-83,spread=46,speed=55)),
        plane=dict(z=300),effects=[bloom(3,5)],blend="screen")
    plane=dict(z=0,yaw=link("turn"),pitch=[[0,11,"smooth"],[82,-5,"smooth"],[150,0]])
    for name,src,box,r in (
            ("neck","neck",[cx-66,cy-276,132,96],6),
            ("bottle","glass",[cx-194,cy-192,388,544],48),
            ("cap","lid",[cx-119,cy-385,238,125],16)):
        opts=dict(pivot=[cx,cy],plane=plane,effects=[light(.69 if name=="bottle" else .94),bloom(1.05)])
        if name=="cap":
            opts.update(y=link("settle",118,-118),shutter=dict(angle=240,samples=7))
        add(name,dict(kind="media",src=src,decor=True,box=box,radius=r),**opts)
    add("sparks",dict(kind="particles",at=[70,116],box=[cx-443,cy-428,886,813],
                      emitter=dict(mode="burst",count=95,seed=18,origin=[.5,.24],speed=299,life=1.88,
                                   angle=-90,spread=341,gravity=119,size=3,color=GOLD)),
        plane=dict(z=-45),effects=[bloom(3,6)],blend="screen")
    # A near-field gold filament whips across the bottle. The shutter samples only its transform.
    add("ribbon",dict(kind="vector",box=[cx-318,cy-72,636,144],viewBox=[0,0,636,144],
                      d="M0 117 Q250 -30 636 72 Q269 7 0 117 Z",fill="#ffd285"),
        plane=dict(z=-290,yaw=25),x=[[0,-1560],[54,-1260,"smooth"],[73,1340]],
        y=[[54,292],[73,-247]],rotate=[[54,6],[73,-42]],opacity=[[50,0],[55,1],[73,1],[75,0]],
        shutter=dict(samples=10,angle=176),effects=[bloom(1.9,8)])
    add("foreground",dict(kind="particles",box=[cx-510,cy-481,1020,960],
                          emitter=dict(count=23,seed=99,size=12,speed=85,angle=-100,spread=38,
                                       life=3.4,color="#ffb663")),
        plane=dict(z=-525),opacity=.64,blend="screen")
    def line(name,txt,off,height,size,weight,color,**props):
        add(name,dict(kind="reveal",text=txt,box=[left,top+off,739,height],align=align,
                      size=size,weight=weight,color=color,rise=0),**props)
    line("series","N O C T U R N E     /     0 3",-67,56,27,510,GOLD,opacity=[[0,0],[26,1]])
    line("title",title,12,288,255,580,IVORY,
         letters=dict(progress=[[11,0,"smooth"],[52,1]],lift=60,turn=8,scale=.9),
         effects=[dict(kind="light",x=[[87,left-90],[124,left+725]],y=top+144,width=68,height=420,
                       angle=18,color="#ffffff",amount=1),bloom(.42,8)])
    line("subtitle",subtitle,353,82,47,420,GOLD,opacity=[[68,0,"smooth"],[100,1]],
         y=[[68,21,"smooth"],[100,0]])
    return dict(id="amber",label=title,frames=156,layers=layers,
                scene=dict(controls=controls,nodes=nodes,camera=camera)),art
