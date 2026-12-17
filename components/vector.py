"""Inline SVG path geometry shared by trim strokes and world-space followers."""
from functools import lru_cache
from math import ceil, degrees, atan2, hypot
import re
import xml.etree.ElementTree as ET

import cv2 as cv
import numpy as np
from PIL import Image
from fontTools import __version__ as FONTTOOLS
from fontTools.misc.bezierTools import cubicPointAtT, quadraticPointAtT
from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path

from components.scene import require, number


class _Pen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.paths = []
        self.count = 0

    def _moveTo(self, pt):
        self.paths.append([])
        self._lineTo(pt)

    def _lineTo(self, pt):
        self.count += 1
        require(self.count <= 32000 and max(abs(pt[0]),abs(pt[1])) <= 65536, "路径超出坐标或采样上限")
        chain = self.paths[-1]
        if not chain or chain[-1] != pt:
            chain.append(pt)

    def _closePath(self):
        self._lineTo(self.paths[-1][0])

    def _curve(self, fn, *points):
        pts = (self._getCurrentPoint(), *points)
        length = sum(hypot(x-u,y-v) for (x,y),(u,v) in zip(pts,pts[1:]))
        n = max(16,min(2048,ceil(length/2)))
        for j in range(1,n+1):
            self._lineTo(fn(*pts,j/n))

    def _curveToOne(self, *points):
        self._curve(cubicPointAtT,*points)

    def _qCurveToOne(self, *points):
        self._curve(quadraticPointAtT,*points)


class Contour:
    def __init__(self, pts):
        self.pts = np.array(pts,dtype=float)
        self.dist = np.r_[0.,np.cumsum(np.linalg.norm(np.diff(self.pts,axis=0),axis=1))]
        self.length = float(self.dist[-1])
        require(self.length>0 and np.isfinite(self.length),"空路径")

    def sample(self, u):
        distance = min(1,max(0,u))*self.length
        j = min(len(self.pts)-2,int(self.dist.searchsorted(distance,"right"))-1)
        v = self.pts[j+1]-self.pts[j]
        point = self.pts[j]+v*((distance-self.dist[j])/(self.dist[j+1]-self.dist[j]))
        return point, degrees(atan2(v[1],v[0])), j


@lru_cache(64)
def _paths(d):
    pen = _Pen()
    try:
        parse_path(d,pen)
    except (ValueError, IndexError, TypeError, AssertionError, ArithmeticError) as e:
        raise ValueError("SVG 路径数据错误") from e
    require(0<len(pen.paths)<=256 and all(len(p)>1 for p in pen.paths),"路径为空或子路径过多")
    return tuple(Contour(p) for p in pen.paths)


def paths(d):
    require(isinstance(d,str) and 1<=len(d)<=24000 and re.fullmatch(
        r"\s*[Mm][MmZzLlHhVvCcSsQqTtAa0-9eE.,+\s-]+",d), "只接受 SVG path 的 d 数据")
    return _paths(d)


def validate(layer):
    paths(layer.get("d"))
    view = layer.get("viewBox")
    require(isinstance(view,list) and len(view)==4, "矢量图层需四项 viewBox")
    for i,v in enumerate(view):
        number(v,.01 if i>=2 else -65536,65536)
    number(layer.get("width",3),.25,128)
    for k in ("fill","stroke"):
        v = layer.get(k)
        require(v is None or (isinstance(v,str) and (v=="accent" or re.fullmatch(r"#[0-9a-fA-F]{6}",v))),
                "矢量颜色需 #RRGGBB 或 accent")
    require(layer.get("fill") or layer.get("stroke"), "矢量图层需填色或描边")


def from_svg(data, name, box):
    """Import a local self-contained path icon as project data; no external references."""
    require(isinstance(data,str) and len(data)<=65536 and not any(
        k in data for k in ("<!","<?","&")), "仅接受不含声明、实体和外链的 SVG 片段")
    try:
        root = ET.fromstring(data)
        prefix = "{http://www.w3.org/2000/svg}" if root.tag.startswith("{") else ""
        require(root.tag==prefix+"svg" and root.attrib.keys()<={"width","height","viewBox"}
                and 1<=len(root)<=64, "需要带 viewBox 的独立 SVG 路径")
        view = [float(v) for v in re.split(r"[\s,]+",root.attrib["viewBox"].strip())]
        result = []
        for j,child in enumerate(root):
            require(child.tag==prefix+"path" and not len(child) and child.attrib.keys()<=
                    {"d","fill","stroke","stroke-width","fill-rule"}
                    and child.get("fill-rule","evenodd")=="evenodd",
                    "只支持 path、实色和奇偶填充，不支持外链、变换或脚本")
            layer = dict(kind="vector",name=f"{name}-{j}",box=list(box),viewBox=view,
                         d=child.get("d"),width=float(child.get("stroke-width","1")))
            for key,default in (("fill","#000000"),("stroke","none")):
                color = child.get(key,default)
                if color!="none":
                    layer[key]=color
            validate(layer)
            result.append(layer)
        return result
    except (KeyError,ET.ParseError) as exc:
        raise ValueError("SVG 结构或 viewBox 错误") from exc


@lru_cache(32)
def align(start,end):
    """One Node batch for all contour correspondences; interpolation stays local."""
    from components.bridge import _batch
    a,b=paths(start),paths(end)
    require(1<=len(a)==len(b)<=16, "变形需要相同数量的封闭轮廓，最多 16 个")
    require(all(len(c.pts)>=4 and np.array_equal(c.pts[0],c.pts[-1]) for c in (*a,*b)),
            "变形路径必须封闭")
    pairs=[[u.pts[:-1].tolist(),v.pts[:-1].tolist()] for u,v in zip(a,b)]
    arr=np.array(_batch(mode="align",pairs=pairs),dtype=float)
    require(arr.shape==(len(a),2,192,2) and np.isfinite(arr).all(),"轮廓对齐失败")
    return arr


def raster(layer, w, h, accent, progress=1, *, morph=None, tight=False):
    """Fit the viewBox uniformly. Contour gaps are pen lifts, not connecting lines."""
    chains = paths(layer["d"])
    if morph is not None:
        target,t=morph
        if t>=1:
            chains=paths(target)
        elif t>0:
            pairs=align(layer["d"],target)
            shapes=pairs[:,0]*(1-t)+pairs[:,1]*t
            chains=tuple(Contour(np.vstack((pts,pts[0]))) for pts in shapes)
    x,y,vw,vh = layer["viewBox"]
    scale = min(w/vw,h/vh)
    offset = np.array([(w-scale*vw)/2-x*scale,(h-scale*vh)/2-y*scale])
    def coords(points):
        return np.rint(np.clip((points*scale+offset)*16,-16000000,16000000)).astype(np.int32)
    inks=[]
    if layer.get("fill"):
        mask = np.zeros((h,w),np.uint8)
        cv.fillPoly(mask,[coords(c.pts) for c in chains],255,lineType=cv.LINE_AA,shift=4)
        inks.append((mask,layer["fill"]))
    if layer.get("stroke") and progress>0:
        mask = np.zeros((h,w),np.uint8)
        remaining = progress*sum(c.length for c in chains)
        thickness = min(256,max(1,round(layer.get("width",3)*scale)))
        for c in chains:
            if remaining<=0:
                break
            pts=c.pts
            if remaining<c.length:
                point,_,j=c.sample(remaining/c.length)
                pts=np.vstack((pts[:j+1],point))
            cv.polylines(mask,[coords(pts)],False,255,thickness,cv.LINE_AA,4)
            remaining-=c.length
        inks.append((mask,layer["stroke"]))
    l,t,r,b=0,0,w,h
    if tight:
        # Keep sparse traces out of full-canvas transforms and effects.
        boxes=[cv.boundingRect(m) for m,_ in inks]
        if not any(bw for _,_,bw,_ in boxes):
            return None
        l,t=min(u for u,_,_,_ in boxes),min(v for _,v,_,_ in boxes)
        r,b=max(u+bw for u,_,bw,_ in boxes),max(v+bh for _,v,_,bh in boxes)
    out=Image.new("RGBA",(r-l,b-t))
    for mask,color in inks:
        ink=Image.new("RGBA",out.size,accent if color=="accent" else color)
        ink.putalpha(Image.fromarray(mask[t:b,l:r]))
        out.alpha_composite(ink)
    return (out,l,t) if tight else out
