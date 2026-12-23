"""Declarative, segment-clock animation. No user expressions, plugins or frame history."""
from bisect import bisect_right
from functools import lru_cache
from math import cos, sin, radians, isfinite, ceil, floor
import re

import numpy as np

from components.bridge import CURVES
from components import optics


def require(ok, message):
    if not ok:
        raise ValueError("场景：" + message)


def number(v, low=-1e6, high=1e6):
    require(type(v) in (int, float) and low <= v <= high and isfinite(v), "数值或范围无效")
    return v


def fields(obj, allowed):
    require(isinstance(obj, dict) and obj.keys() <= allowed, "未知字段或对象格式错误")


@lru_cache(64)
def _response(n, fps, stiffness, damping, mass):
    from components.bridge import _batch
    samples = _batch(mode="spring", n=n, fps=fps, stiffness=stiffness, damping=damping, mass=mass)
    require(len(samples)==n, "弹簧采样数错误")
    return tuple(number(v) for v in samples)


class Spring:
    """Absolute-time damped step. Keep overshoot; let the target validate its range."""
    def __init__(self, spec, count, fps):
        fields(spec,{"spring"})
        cfg=spec["spring"]
        fields(cfg,{"start","from","to","mass","stiffness","damping"})
        start=cfg.get("start",0)
        require(type(start) is int and 0<=start<count<=36000, "弹簧起点或段长无效")
        a,b=number(cfg.get("from",0)),number(cfg.get("to",1))
        samples=_response(count-start,fps,number(cfg.get("stiffness",170),.1,5000),
                          number(cfg.get("damping",16),0,500),number(cfg.get("mass",1),.01,100))
        self.values=[a]*start+[number(a+(b-a)*u) for u in samples]

    def at(self, frame):
        j=int(frame)
        a=self.values[j]
        return a+(self.values[min(j+1,len(self.values)-1)]-a)*(frame-j)


class Track:
    """Scalar track. The third field selects the outgoing interval's curve."""
    def __init__(self, spec, count, controls, limit=(-1e6, 1e6)):
        self.source = None
        if isinstance(spec, dict):
            fields(spec, {"bind", "mul", "add"})
            ref = spec.get("bind")
            require(isinstance(ref, str) and ref in controls, "控制参数不存在或循环引用")
            self.source = controls[ref]
            self.mul = number(spec.get("mul", 1))
            self.add = number(spec.get("add", 0))
            for v in self.source.values:
                number(v * self.mul + self.add, *limit)
            return
        keys = spec if isinstance(spec, list) else [[0, spec]]
        require(0 < len(keys) <= min(count, 4096), "关键帧数量无效")
        self.frames, self.values, self.curves = [], [], []
        for k in keys:
            require(isinstance(k, list) and len(k) in (2, 3), "关键帧需要 [帧,值,可选曲线]")
            i, v = k[:2]
            require(type(i) is int and 0 <= i < count and (not self.frames or self.frames[-1] < i),
                    "关键帧须在段内严格递增")
            curve = k[2] if len(k) == 3 else "linear"
            require(curve in ("linear", "hold", *CURVES), "不支持的曲线")
            self.frames.append(i)
            self.values.append(number(v, *limit))
            self.curves.append(curve)

    def at(self, frame):
        if self.source is not None:
            return self.source.at(frame) * self.mul + self.add
        j = bisect_right(self.frames, frame) - 1
        if j < 0:
            return self.values[0]
        a = self.values[j]
        curve = self.curves[j]
        if j == len(self.frames) - 1 or curve == "hold" or frame == self.frames[j]:
            return a
        t = (frame - self.frames[j]) / (self.frames[j+1] - self.frames[j])
        if curve != "linear":
            from motion import ease
            t = ease(t, curve)
        return a + (self.values[j+1] - a) * t


# Defaults and allowed ranges. Positive rotation is clockwise in screen coordinates.
POSE = dict(x=(0,-16384,16384), y=(0,-16384,16384), rotate=(0,-36000,36000),
            scale=(1,.001,32), sx=(1,.001,32), sy=(1,.001,32), opacity=(1,0,1))
RADIUS = (6,0,48)
AMOUNT = (1,0,1)
FX = {**optics.LIGHTS,"blur": dict(radius=RADIUS), "tint": dict(amount=AMOUNT),
      "glow": dict(radius=RADIUS, amount=(1,0,5)),
      "shadow": dict(radius=RADIUS, amount=AMOUNT, x=(0,-128,128), y=(8,-128,128))}
KINDS = {"reveal", "type", "end", "metric", "chapter", "column", "panel", "focus", "orbit",
         "ruler", "media", "seam", "vector", "particles", "chart"}


def _sample(tracks, i):
    return {k: t.at(i) for k, t in tracks.items()}


class Node:
    def __init__(self, name, cfg, layer, canvas, count, controls):
        from components.scene_fx import BLENDS, MASKS
        fields(cfg, set(POSE) | {"parent", "pivot", "effects", "mask", "blend", "follow", "draw", "letters","morph",
                                "plane","shutter"})
        require(layer or ("plane" not in cfg and "shutter" not in cfg),"空间平面与快门限独立图层")
        self.plane=optics.tracks(cfg["plane"],optics.PLANE,count,controls) if "plane" in cfg else None
        self.exposure=optics.shutter(cfg["shutter"]) if "shutter" in cfg else ((0.,1.),)
        self.fps=canvas[2]
        self.name = name
        self.parent = cfg.get("parent")
        self.layer = layer
        self.window = layer.get("at", [0,count]) if layer else [0,count]
        x,y,w,h = layer.get("box", [0,0,*canvas[:2]]) if layer else [0,0,*canvas[:2]]
        self.box = (x,y,w,h)
        pivot = cfg.get("pivot", [x+w/2, y+h/2])
        require(isinstance(pivot,list) and len(pivot)==2, "锚点需要画布像素坐标")
        self.pivot = tuple(number(p,-16384,16384) for p in pivot)

        def tracks(obj, schema):
            return {k: Track(obj.get(k, default), count, controls, (lo,hi))
                    for k,(default,lo,hi) in schema.items()}

        self.pose = tracks(cfg, POSE)
        self.blend=cfg.get("blend","normal")
        require(self.blend in BLENDS,"混合模式无效")
        self.mask=self.follow=self.draw=self.letters=self.morph=None
        if "mask" in cfg:
            spec=cfg["mask"]
            fields(spec,{"kind","x","y","w","h","feather","invert"})
            require(spec.get("kind") in MASKS and type(spec.get("invert",False)) is bool,
                    "遮罩形状或反向设置无效")
            self.mask=(spec["kind"],spec.get("invert",False),tracks(spec,dict(
                x=POSE["x"],y=POSE["y"],w=(canvas[0],0,16384),h=(canvas[1],0,16384),
                feather=(0,0,96))))
        if "follow" in cfg:
            from components.vector import paths
            spec=cfg["follow"]
            fields(spec,{"d","progress","orient"})
            contours=paths(spec.get("d"))
            require(len(contours)==1 and type(spec.get("orient",False)) is bool,
                    "跟随需要单一连续路径和布尔朝向")
            self.follow=(contours[0], Track(spec.get("progress"),count,controls,(0,1)),spec.get("orient",False))
        if "draw" in cfg:
            require(layer and layer["kind"]=="vector" and layer.get("stroke"),"描边进度需要有描边的矢量层")
            self.draw=Track(cfg["draw"],count,controls,(0,1))
        if "morph" in cfg:
            from components.vector import align
            spec=cfg["morph"]
            fields(spec,{"d","progress"})
            require(layer and layer["kind"]=="vector" and isinstance(spec.get("d"),str),"变形需要矢量图层及目标路径")
            align(layer["d"],spec["d"])
            self.morph=(spec["d"],Track(spec.get("progress"),count,controls,(0,1)))
        if "letters" in cfg:
            spec=cfg["letters"]
            fields(spec,{"progress","stagger","turn","scale","lift","order"})
            require(layer and layer["kind"]=="reveal" and "progress" in spec and
                    spec.get("order","forward") in ("forward","reverse","center"),
                    "逐字动画需要 reveal 层、进度和有效顺序")
            self.letters=(spec.get("order","forward"),tracks(spec,dict(progress=AMOUNT,
                stagger=(.6,0,.95),turn=(0,-360,360),scale=(.75,.01,3),lift=(32,-2048,2048))))
        effects = cfg.get("effects", [])
        require(isinstance(effects, list) and len(effects)<=8, "每层最多 8 个效果")
        self.effects = []
        for e in effects:
            kind = e.get("kind") if isinstance(e,dict) else None
            require(isinstance(kind,str) and kind in FX, "未知效果")
            fields(e, set(FX[kind]) | ({"kind"} if kind=="blur" else {"kind","color"}))
            color = e.get("color", "#000000" if kind=="shadow" else "accent")
            require(isinstance(color,str) and (color=="accent" or re.fullmatch("#[0-9a-fA-F]{6}",color)),
                    "效果颜色应为 #RRGGBB 或 accent")
            self.effects.append((kind, color, tracks(e, FX[kind])))

    def extra(self, frame):
        out={}
        if self.plane:
            out["plane"]=_sample(self.plane,frame)
        if len(self.exposure)>1:
            out["shutter_offsets"]=[s for s,_ in self.exposure]
        if self.layer and self.layer["kind"]=="particles":
            out["emitter"]=optics.emitter(self.layer)
        if self.mask:
            kind,invert,tracks=self.mask
            out["mask"]=dict(kind=kind,invert=invert,**_sample(tracks,frame))
        if self.draw:
            out["draw"]=self.draw.at(frame)
        if self.morph:
            out["morph"]=self.morph[1].at(frame)
        if self.letters:
            out["letters"]=dict(order=self.letters[0],**_sample(self.letters[1],frame))
        if self.follow:
            out["follow"]=dict(progress=self.follow[1].at(frame),orient=self.follow[2])
        if self.blend!="normal":
            out["blend"]=self.blend
        return out

    def sample(self, frame):
        d = _sample(self.pose, frame)
        x,y = self.pivot
        if self.follow:
            contour,progress,orient=self.follow
            point,angle,_=contour.sample(progress.at(frame))
            d["x"]+=point[0]-x
            d["y"]+=point[1]-y
            if orient:
                d["rotate"]+=angle
        a = radians(d["rotate"])
        u,v = d["scale"]*d["sx"], d["scale"]*d["sy"]
        m = np.array([[u*cos(a), -v*sin(a), 0.], [u*sin(a), v*cos(a), 0.], [0.,0.,1.]])
        m[:2,2] = [x+d["x"], y+d["y"]] - m[:2,:2] @ [x,y]
        fx = [dict(kind=k, color=c, **_sample(tracks, frame)) for k,c,tracks in self.effects]
        return m, d["opacity"], fx


def halo(effects):
    return sum(ceil(3*e.get("radius",0)) + ceil(max(abs(e.get("x",0)),abs(e.get("y",0))))
               for e in effects if e["kind"]!="light")


def bounds(box, m, pad=0):
    x,y,w,h = box
    corners = m @ [[x,x+w,x+w,x],[y,y,y+h,y+h],[1,1,1,1]]
    require(np.all(corners[2]>0) and np.isfinite(corners).all(),"透视平面穿过镜头")
    corners=corners[:2]/corners[2]
    return (floor(corners[0].min())-pad, floor(corners[1].min())-pad,
            ceil(corners[0].max())+pad, ceil(corners[1].max())+pad)


def margin(layer, box):
    k = layer["kind"]
    if k == "focus":
        return ceil(.22*min(box[2:]))+10
    return {"chapter":20,"end":5,"ruler":14,"orbit":10,"panel":36,"seam":18}.get(k,2)


class Scene:
    """Keep layer order authoritative. A group's leaves must be contiguous."""
    def __init__(self, seg, canvas):
        require(not seg.get("protect") and "layer_policy" not in seg, "不能改变已锁定的原画或指定叠加")
        cfg = seg["scene"]
        fields(cfg, {"controls","groups","nodes","camera","inputs"})
        self.canvas=canvas
        count = seg["frames"]
        defs, groups, nodes = cfg.get("controls",{}), cfg.get("groups",{}), cfg.get("nodes")
        for obj in (defs,groups,nodes):
            require(isinstance(obj,dict) and len(obj)<=128 and all(
                isinstance(k,str) and k.strip() and len(k)<=80 for k in obj), "名称或数量无效")
        require(nodes and groups.keys().isdisjoint(nodes), "需要独立命名的图层与组")
        self.controls = {k:Spring(v,count,canvas[2]) if isinstance(v,dict) and "spring" in v
                         else Track(v,count,{}) for k,v in defs.items()}
        self.camera=optics.tracks(cfg.get("camera",{}),optics.CAMERA,count,self.controls)
        self.tree = {None:[]}
        self.objects = {}
        self.chain = {}
        for name, g in groups.items():
            self.objects[name] = Node(name,g,None,canvas,count,self.controls)
            self.tree[name] = []
        for i,layer in enumerate(seg["layers"]):
            name = layer.get("name")
            if name not in nodes:
                self.tree[None].append(i)
                continue
            require(name not in self.objects, "同一动画层名不能重复")
            require(layer["kind"] in KINDS and not any(k in layer for k in ("motif","enter","exit")),
                    "只支持独立画面及基础包装层；旧入出场位移请改用 x/y 轨道")
            obj = Node(name,nodes[name],layer,canvas,count,self.controls)
            self.objects[name] = obj
            chain = [name]
            parent = obj.parent
            while parent is not None:
                require(isinstance(parent,str) and parent in groups and parent not in chain and len(chain)<=8,
                        "父组缺失、循环或嵌套超过 8 级")
                chain.append(parent)
                parent = self.objects[parent].parent
            self.chain[name] = chain[::-1]
            previous = None
            for child in reversed(chain):
                siblings = self.tree[previous]
                if not siblings or siblings[-1]!=child:
                    require(child not in siblings, "同组图层须相邻，不能改变既定叠放顺序")
                    siblings.append(child)
                previous = child
            obj.index = i
        require(self.chain.keys()==nodes.keys() and all(self.tree.values()), "目标层缺失、被禁用或组为空")
        self.spatial=any(o.plane for o in self.objects.values())
        require("camera" not in cfg or self.spatial,"摄影机需要至少一个空间平面")

    def projection(self,obj,world,i):
        if not obj.plane:
            return world,0,None
        return optics.project(world,obj.pivot,self.canvas,_sample(self.camera,i),_sample(obj.plane,i))

    def exposures(self,name,i,center):
        obj=self.objects[name]
        a,b=obj.window
        for offset,weight in obj.exposure:
            t=min(b-1,max(a,i+offset))
            if t==i:
                yield center,weight
                continue
            world=np.eye(3)
            for k in self.chain[name]:
                world=world @ self.objects[k].sample(t)[0]
            yield self.projection(obj,world,t)[0],weight

    def state(self, i):
        states = {}
        for leaf, chain in self.chain.items():
            a,b = self.objects[leaf].window
            if not a <= i < b:
                continue
            world = np.eye(3)
            for name in chain:
                if name not in states:
                    m, alpha, effects = self.objects[name].sample(i)
                    matrix,blur,_=self.projection(self.objects[name],world @ m,i)
                    if blur>.05:
                        effects.append(dict(kind="blur",radius=blur,color="accent",depth_of_field=True))
                    states[name] = (matrix, alpha, effects)
                world = states[name][0]
        return states

    def inspect(self, i):
        out=dict(controls=_sample(self.controls,i), nodes={
            name:dict(parent=self.objects[name].parent, matrix=(m if self.objects[name].plane else m[:2]).round(6).tolist(),
                      opacity=opacity, effects=fx, **self.objects[name].extra(i))
            for name,(m,opacity,fx) in self.state(i).items()})
        if self.spatial:
            out["camera"]=_sample(self.camera,i)
        return out

    def check_avoid(self, seg):
        zones=seg.get("avoid",[])
        n=seg["frames"]
        if not (zones or self.spatial):
            return
        for i in range(n):
            boxes=[z["box"] for z in zones if z.get("at",[0,n])[0]<=i<z.get("at",[0,n])[1]]
            if not (boxes or self.spatial):
                continue
            state=self.state(i)
            for name,chain in self.chain.items():
                if name not in state:
                    continue
                obj=self.objects[name]
                bx,by,bw,bh=obj.box
                d=margin(obj.layer,obj.box)
                pad=2+sum(halo(state[k][2]) for k in chain)
                for m,_ in self.exposures(name,i,state[name][0]):
                    l,t,r,b=bounds((bx-d,by-d,bw+2*d,bh+2*d),m,pad)
                    if any(state[k][1]==0 for k in chain):
                        continue
                    for x,y,w,h in boxes:
                        require(r<=x or b<=y or l>=x+w or t>=y+h, f"{name} 第 {i} 帧动画或效果进入避让区")
