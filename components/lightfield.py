"""Keyframed light emitters, deterministic even on a single-frame seek.
Keys: [layer frame, x, y, a, b, gain] in the layer's design space.
a,b are radii, except bolt/ribbon (destination), stream/spray (vector), wave (radius, displacement).
Optional ribbon guide: [frame, c1x, c1y, c2x, c2y, width] for a cubic in design space.
Ink uses the keyed centre and radii as a protected ellipse for the speed strokes.
"""
from math import cos, sin, hypot, isfinite, tau
import cv2 as cv
import numpy as np
from PIL import Image, ImageColor

MODES = {"flare", "spill", "bolt", "orbit", "spray", "wave", "stream", "ribbon", "inkburst"}
DEFAULT = [{"mode":"flare", "keys":[[0,240,135,100,20,1]]}]


def validate_tracks(layer, frames):
    def numeric(row, size):
        return (isinstance(row, list) and len(row)==size and
                all(type(v) in (int,float) and isfinite(v) for v in row))
    space = layer.get("space",[480,270])
    if not numeric(space,2) or not 1 <= min(space) <= max(space) <= 8192:
        raise ValueError("光效设计尺寸无效")
    tracks = layer.get("tracks",DEFAULT)
    if not isinstance(tracks,list) or not 1 <= len(tracks) <= 128:
        raise ValueError("需要 1 至 128 条光效轨迹")
    for track in tracks:
        if not isinstance(track,dict) or track.get("mode") not in MODES or not track.get("keys"):
            raise ValueError("光效类型未知或缺少关键帧")
        ImageColor.getrgb(track.get("color","#ffffff"))
        for name in ("keys","guide"):
            if name not in track:
                continue
            rows = track[name]
            if not isinstance(rows,list) or not rows or (name=="guide" and track["mode"]!="ribbon"):
                raise ValueError("仅曲线尾迹可使用非空控制轨")
            previous = -1
            for key in rows:
                if not (numeric(key,6) and type(key[0]) is int and previous < key[0] < frames
                        and 0 <= key[5] <= 4 and max(map(abs,key[1:5])) <= 4*max(space)):
                    raise ValueError("光效关键帧需递增且在图层内：[帧,x,y,a,b,强度或宽度]")
                previous = key[0]
        if "guide" in track and [k[0] for k in track["guide"]] != [k[0] for k in track["keys"]]:
            raise ValueError("曲线控制轨需要对齐端点帧")


def sample(keys,i):
    if i < keys[0][0] or (len(keys)>1 and i > keys[-1][0]):
        return None
    for left,right in zip(keys,keys[1:]):
        if i <= right[0]:
            f = (i-left[0])/(right[0]-left[0])
            return [u+(v-u)*f for u,v in zip(left[1:],right[1:])]
    return keys[-1][1:]


class Light:
    def __init__(self, source, space, i):
        self.source = source
        self.ink = np.zeros_like(source)
        self.h,self.w = source.shape[:2]
        self.scale = np.array([self.w,self.h])/space
        self.haze = np.zeros((max(1,self.h//4), max(1,self.w//4),3),np.uint8)
        self.i = i

    def glow(self,x,y,a,b,p):
        # Sample only the visible part of the footprint, including off-screen emitters.
        x,y = self.scale*(x,y)/4
        a,b = np.maximum(0.6, self.scale*(abs(a),abs(b))/4)
        l,r = max(0,int(x-a*2)),min(self.haze.shape[1],int(x+a*2+1))
        t,d = max(0,int(y-b*2)),min(self.haze.shape[0],int(y+b*2+1))
        if l>=r or t>=d:
            return
        yy,xx = np.ogrid[t:d,l:r]
        mask = np.exp(-1.85*(((xx-x)/a)**2+((yy-y)/b)**2))
        patch = self.haze[t:d,l:r]
        cv.add(patch,np.minimum(255,mask[...,None]*(p*self.color)).astype('uint8'),dst=patch)

    def line(self,points,width,p,white=0):
        color = (self.color*(1-white)+255*white)*p
        pts = np.rint(np.asarray(points)*self.scale*16).astype(np.int32)
        cv.polylines(self.ink,[pts],False,tuple(color),max(1,round(width*self.scale[0])),cv.LINE_AA,4)

    spill = glow

    def flare(self,x,y,a,b,p):
        self.glow(x,y,b*1.8,b*1.55,.39*p)
        self.glow(x,y,b*.56,b*.48,.85*p)
        self.glow(x,y,a,1.25,.72*p)
        self.glow(x,y,a*.54,4,.28*p)
        self.glow(x,y+2,a*.83,.74,.18*p)
        self.line([(x-a*.16,y),(x+a*.16,y)],.31,p*.68,.39)

    def bolt(self,x,y,u,v,p):
        # Branches share the root's motion; the endpoints stay pinned.
        t = np.linspace(0,1,81)
        dist = hypot(x-u,y-v)
        env = np.sin(t*np.pi)[:,None]*min(1,dist/95)
        path = np.stack([x+(u-x)*t,y+(v-y)*t],axis=1)
        for n,amp in [(6,11),(16,5),(41,2.4),(81,1.1)]:
            noise = self.rng.normal(0,amp,(2,n))
            path += env*np.array([np.interp(t,np.linspace(0,1,n),z) for z in noise]).T
        for j in (14,32,53,60):
            side = path[j:j+16].copy()
            side += t[:16,None]*self.rng.normal(0,87,(1,2))
            self.line(side,.38,.78*p,.18)
        self.line(path,2.1,.68*p)
        self.line(path,.68,1.2*p,.77)
        for a,b in [(x,y),(u,v)]:
            self.glow(a,b,18,18,p*.78)
            self.glow(a,b,5,5,p*1.2)

    def orbit(self,x,y,a,b,p):
        # Broken, unequal arcs: no fixed annulus or dial marks.
        for j in range(15):
            angle = j*2.4-self.i*(.46+.042*(j%4))
            t = np.linspace(angle,angle+(.39+j%5*.46),72)
            r = (.96+.047*sin(j*5.7)+.027*cos(j*3)+
                 .008*np.sin(t*15+self.i)+.005*self.rng.standard_normal(len(t)))
            path = np.stack([x+a*r*np.cos(t),y+b*r*np.sin(t)],axis=1)
            val = p*(.56+.36*cos(j))
            self.line(path,1.25 if j%3==0 else .42,val)
            self.line(path[:32],.48,val*1.55,.56)
            if j%3==0:
                self.glow(*path[0],a*.24,b*.25,val*.76)
        self.glow(x,y,a*.43,b*.43,.2*p)

    def spray(self,x,y,a,b,p):
        # Fixed particle identities with independent lifetimes and ballistic drift.
        for phase,speed,spread,heat in self.rng.random((112,4)):
            age = (phase+self.i*(.086+.12*speed))%1
            dx = age*(.2+speed)
            dy = age*(spread-.13)*(1-.62*age)
            start = (x+a*dx,y+b*dy)
            end = (x+a*(dx+.008+heat**4*.09),y+b*(dy+.019*(spread-.13)))
            self.line([start,end],.24+heat**6*.54,p*(1-age)**1.4*(.52+heat),heat**3*.79)
        self.glow(x,y,13,6,p*.8)

    def stream(self,x,y,a,b,p):
        # Perspective light ribbons with a filament core and a fading wake.
        length = max(1,hypot(a,b))
        t = np.linspace(0,1,65)
        for j in range(-4,5):
            width = (3.5 if not j else .34+.23*(j%2))
            offset = j*(1.1+3.5*t)+t*(10*np.sin(5*t-self.i*.23)+
                                       2.4*np.sin(11*t+j-self.i*.5))
            path = np.stack([x+t*a-b/length*offset,y+t*b+a/length*offset],axis=1)
            for k in range(0,64,4):
                q = p*(1-t[k])**1.16
                if j:
                    q *= .59+.54*sin(j*27+t[k]*12-self.i*.72)
                self.line(path[k:k+5],width*(1-t[k]*.62),q,.18 if j else 0)
                if not j:
                    self.line(path[k:k+5],.76,q*1.2,.76)
                    self.glow(*path[k],17,17,.29*q)
        self.glow(x,y,17,10,.92*p)

    def ribbon(self,x,y,u,v,p,guide=None):
        # Taper in perspective. Move energy along the path, never wobble its anchors.
        start,end = np.array([x,y]),np.array([u,v])
        if guide is None:
            c1,c2,width = (2*start+end)/3,(start+2*end)/3,1
        else:
            c1,c2,width = np.array(guide[:2]),np.array(guide[2:4]),guide[4]
        if width<=0:
            return
        t = np.linspace(0,1,97)[:,None]
        s = 1-t
        path = s**3*start + 3*s*s*t*c1 + 3*s*t*t*c2 + t**3*end
        dx,dy = np.gradient(path,axis=0).T
        normal = np.stack([-dy,dx],axis=1)/np.maximum(.001,np.hypot(dx,dy))[:,None]
        for j in (-2,2,1,-1,0):
            line = path + normal*(j*width*1.7*s**1.4)
            for k in range(0,96,4):
                a = k/96
                taper = (1-a)**.9
                pulse = .5+.5*cos(19*a+self.i*.81+j*2.6)
                bright = p*taper*(.84+.34*pulse)
                part = line[k:k+5]
                if j:
                    self.line(part,width*.4*taper,bright*(.32+.53*pulse),.16)
                else:
                    self.line(part,width*1.75*taper,bright)
                    self.line(part,width*.57*taper,bright,.79)
                    radius = max(1,5*width*taper)
                    self.glow(*part[0],radius,radius,bright*.36)

    def inkburst(self,x,y,a,b,p):
        # Comic inks from the photographed plate. No external textures or fonts.
        w,h = max(1,self.w//2),max(1,self.h//2)
        small = cv.resize(self.source,(w,h),interpolation=cv.INTER_AREA)
        smooth = cv.bilateralFilter(small,7,35,4)
        gray = cv.cvtColor(smooth,cv.COLOR_RGB2GRAY)
        shade = cv.LUT(gray,np.interp(np.arange(256),
            [0,24,25,49,50,78,79,125,126,189,190,255],
            [7,12,24,29,62,71,118,124,183,194,239,255]).astype('uint8'))
        chroma = smooth.astype(np.float32)-gray[:,:,None]
        art = np.clip(shade[:,:,None]+1.55*chroma+[3,1,12],0,255).astype('uint8')
        edges = cv.Canny(cv.GaussianBlur(smooth,(5,5),1),49,109)
        edges = cv.dilate(edges,cv.getStructuringElement(cv.MORPH_ELLIPSE,(2,2)))
        # Two-colour registration on the ink edges, with a quieter live-action centre.
        yy,xx = np.ogrid[:h,:w]
        left = xx < x*self.scale[0]/2
        offset = cv.warpAffine(edges,np.float32([[1,0,2],[0,1,-1]]),(w,h))
        art[(offset!=0)&left] = self.color
        art[(offset!=0)&~left] = (255,79,39)
        art[edges!=0] = (7,8,23)
        radius = np.hypot((xx*2/self.scale[0]-x)/max(1,a),(yy*2/self.scale[1]-y)/max(1,b))
        dots = np.cos((xx+yy)*.93)+np.cos((xx-yy)*.93)
        mask = (dots>1.12+gray*.0025)&(radius>.83)&(gray<200)
        art[mask] = art[mask]//3
        alpha = np.clip((radius-.52)*1.38,.06,.92).astype('float32')[:,:,None]
        plate = cv.resize(art,(self.w,self.h),interpolation=cv.INTER_CUBIC)
        matte = cv.resize(alpha,(self.w,self.h))
        plate = cv.blendLinear(plate,self.source,matte,1-matte)
        # Uneven brush clusters, animated on twos; points converge outside the subject.
        centre = self.scale*(x,y)
        for theta,depth,thick,phase in self.rng.random((105,4)):
            angle = theta*tau
            direction = np.array([cos(angle),sin(angle)])
            normal = np.array([-direction[1],direction[0]])
            reach = 1/max(1e-6,hypot(direction[0]/max(1,a),direction[1]/max(1,b)))
            near = reach*(1.02+depth*.86+.1*sin(self.i//2+phase*13))
            far = near+47+153*phase
            for j in range(1+int(thick*3)):
                begin = near+j*(6+depth*11)
                end = far+j*5
                if begin>=end:
                    continue
                spread = (.4+thick**4*4.4)/(1+j)
                shift = 5*j
                points = [(begin,shift),(.36*begin+.64*end,shift-spread),
                          (end,shift),(.22*begin+.78*end,shift+spread*.56)]
                pts = [centre+self.scale*(direction*r+normal*d) for r,d in points]
                color = (255,250,229) if phase<.42 else (6,8,22)
                if phase>.85:
                    color = tuple(self.color) if direction[0]<0 else (255,72,24)
                cv.fillConvexPoly(plate,np.int32(pts),color,lineType=cv.LINE_AA)
        opacity = min(p,1)
        self.source = cv.addWeighted(self.source,1-opacity,plate,opacity,0)

    def wave(self,x,y,a,b,p):
        # Displace the plate itself along an expanding, Gaussian pressure front.
        w,h = max(2,self.w//4),max(2,self.h//4)
        yy,xx = np.indices((h,w),dtype=np.float32)
        dx = (xx+.5)*4/float(self.scale[0])-x
        dy = (yy+.5)*4/float(self.scale[1])-y
        r = cv.magnitude(dx,dy)
        edge = np.exp(-((r-a)/11)**2)
        shift = -p*b*edge/(r+.01)
        flow = np.stack((dx*shift*self.scale[0],dy*shift*self.scale[1]),axis=2)
        uv = cv.resize(flow.astype('float32'),(self.w,self.h))
        uv[:,:,0] += np.arange(self.w,dtype=np.float32)
        uv[:,:,1] += np.arange(self.h,dtype=np.float32)[:,None]
        self.source = cv.remap(self.source,uv,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT)
        cv.add(self.haze,np.uint8(np.minimum(255,edge[...,None]*self.color*.39*p)),dst=self.haze)

    def finish(self):
        # Dual-scale halation, then optical screen blending to preserve highlights.
        size = (self.w,self.h)
        small = cv.resize(self.ink,self.haze.shape[1::-1],interpolation=cv.INTER_AREA)
        halo = cv.addWeighted(self.haze,1,cv.GaussianBlur(small,(0,0),1.7),1.56,0)
        broad = cv.GaussianBlur(cv.resize(small,(max(1,self.w//16),max(1,self.h//16))),(0,0),2.6)
        halo = cv.addWeighted(halo,1,cv.resize(broad,halo.shape[1::-1]),2.5,0)
        light = cv.add(cv.resize(halo,size),self.ink)
        return 255-cv.multiply(255-self.source,255-light,scale=1/255)


def composite(im,layer,i,n,accent,gain):
    if gain<=0:
        return
    x,y,w,h = layer.get("box",[0,0,*im.size])
    plate = np.asarray(im.crop((x,y,x+w,y+h)))
    field = Light(plate,layer.get("space",[480,270]),i)
    for j,track in enumerate(layer.get("tracks",DEFAULT)):
        values = sample(track["keys"],i)
        if values is None or values[-1]<=0:
            continue
        mode = track["mode"]
        if mode not in MODES:
            raise ValueError("未知光效")
        seed = 977*j + (i//2 if mode=="bolt" else i if mode=="orbit" else 0)
        field.rng = np.random.default_rng(seed)
        field.color = np.float64(ImageColor.getrgb(track.get("color",accent))[:3])
        if mode=="ribbon" and "guide" in track:
            field.ribbon(*values[:4],values[4]*gain,guide=sample(track["guide"],i))
        else:
            getattr(field,mode)(*values[:4],values[4]*gain)
    im.paste(Image.fromarray(field.finish()),(x,y))
