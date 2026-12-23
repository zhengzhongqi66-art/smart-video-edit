"""Versioned, data-only editing presets. No source files, copy, shell or callback in a preset."""
import argparse
from copy import deepcopy
import json
import os
import re
from pathlib import Path

from pipeline import ROOT,TYPES,need,ident,key,read,local
from components.bridge import CURVES

DEFAULTS={"commerce":"shop","intro":"show","tutorial":"demo"}
SETS=("styles","motions","recipes")
FIELDS={"styles":"label bg fg accent weight radius layout","motions":"label headline detail rise_s picture ruler pulse",
        "recipes":"label type style motion"}


def valid(group,spec):
    fields=set(FIELDS[group].split())
    need(isinstance(spec,dict) and (spec.keys()==fields or
         group=="motions" and spec.keys()==fields|{"curve"} and spec["curve"] in CURVES),
         "模板字段不完整、曲线未注册或包含额外指令")
    name=spec["label"]
    need(isinstance(name,str) and name.strip() and name.isprintable() and len(name)<=40,"请给模板一个简短的公开名称")
    if group=="styles":
        need(all(re.fullmatch("#[0-9a-fA-F]{6}",str(spec[k])) for k in ("bg","fg","accent")),"配色需为 #RRGGBB")
        need(type(spec["weight"]) is int and 350<=spec["weight"]<=900 and type(spec["radius"]) is int
             and 0<=spec["radius"]<=64 and spec["layout"] in ("split","wide","mirror"),"字重、圆角或构图不适用")
        def luminance(col):
            x=[int(col[i:i+2],16)/255 for i in (1,3,5)]
            return sum(w*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
                       for w,v in zip((.2126,.7152,.0722),x))
        for ink in ("fg","accent"):
            lo,hi=sorted(map(luminance,(spec["bg"],spec[ink])))
            need((hi+.05)/(lo+.05)>=4.5,"正文或强调文字与背景对比度不足")
    elif group=="motions":
        need(spec["headline"] in ("type","reveal","end") and spec["detail"] in ("metric","type","reveal")
             and spec["picture"] in ("side","up","none","fade") and type(spec["rise_s"]) in (float,int)
             and .05<=spec["rise_s"]<=2 and type(spec["pulse"])==type(spec["ruler"])==bool,
             "动效必须使用注册的按帧组件与有限时长")
    else:
        need(spec["type"] in TYPES,"不支持的剪辑类型")
        ident(spec["motion"]);ident(spec["style"])
    return spec


def catalog():
    data={}
    for group in SETS:
        built=ROOT/"library"/(group+".json")
        need(built.resolve()==built,"内置模板路径重定向")
        records=read(built)
        folder=ROOT/".local"/"library"/group
        need(folder.resolve()==folder,"私有模板目录重定向")
        for f in sorted(folder.glob("*.json")):
            need(f.resolve()==f and f.stem not in records and f.stat().st_size<=4096,"私有模板重名、过大或重定向")
            records[ident(f.stem)]=read(f)
        for name,spec in records.items():ident(name);valid(group,spec)
        data[group]=records
    for rule in data["recipes"].values():
        need(rule["style"] in data["styles"] and rule["motion"] in data["motions"],"方案引用了缺失的模板")
    return data


def choose(kind,recipe=None,style=None,motion=None,staging=None):
    book=catalog()
    name=ident(recipe or DEFAULTS[kind])
    rule=book["recipes"].get(name)
    need(rule and rule["type"]==kind,"预设不存在或跨片型，不能误用")
    style=ident(style or rule["style"]); motion=ident(motion or rule["motion"])
    need(style in book["styles"] and motion in book["motions"],"风格或动画模板缺失")
    snapshot=dict(schema="kit/v1",recipe=name,type=kind,style_id=style,motion_id=motion,
                  style=book["styles"][style],motion=book["motions"][motion])
    if staging is not None:
        if staging=="responsive":
            from components.responsive import select
            snapshot["staging"]=select()
        elif staging=="adaptive":
            from components.arrangement import select
            snapshot["staging"]=select()
        else:
            from components.staging import select
            snapshot["staging"]=select(staging)
    return dict(snapshot,sha256=key(snapshot))


def install(group,name,spec):
    book=catalog()
    valid(group,spec)
    path=ROOT/".local"/"library"/group/(ident(name)+".json")
    need(path.resolve()==path and name not in book[group] and not path.exists() and not os.path.isreserved(path.name),
         "已有同名模板或不可用位置；请增加新版本，不覆盖")
    if group=="recipes":need(spec["style"] in book["styles"] and spec["motion"] in book["motions"],"组合未登记")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf8",newline="\n") as f:json.dump(spec,f,ensure_ascii=False,indent=2)
    need(read(path)==spec,"模板回读失败")
    return dict(group=group,name=name,sha256=key(spec),path=path.as_posix())


def _arrange(layers,layout,w,h):
    """Only the standard direction layout. No movement of coordinate-sensitive or custom artwork."""
    if layout=="split":return
    portrait=h>w
    for layer in layers:
        kind=layer["kind"]
        box=layer.get("box")
        if not box:continue
        if layout=="mirror":
            if not portrait:
                for coords in [box,*layer.get("alternatives",[])]:
                    coords[0]=w-coords[0]-coords[2]
            elif layer.get("text"):layer["align"]=.5
        elif not portrait:
            layer.pop("alternatives",None)
            if kind=="media":layer["box"]=[58,225,w-116,h-257]
            elif kind=="chapter":layer["box"]=[70,53,365,59]
            elif kind=="ruler":layer["box"]=[70,173,w-140,12]
            elif layer.get("name","").startswith("detail_"):layer["box"]=[1304,46,550,96]
            elif layer.get("text"):layer["box"]=[488,35,778,116]
        elif kind=="media":
            layer["box"]=[16,266,w-32,h-282]


def apply(project,kit,items):
    """Restyle only generated graphic roles; never introduce a new creative claim."""
    need(kit["sha256"]==key({k:v for k,v in kit.items() if k!="sha256"}) and kit["type"]==project["type"],
         "库快照摘要或片型不符")
    style=valid("styles",kit["style"]);motion=valid("motions",kit["motion"])
    project["kit"]=deepcopy(kit)
    if kit.get("staging",{}).get("name")=="responsive":
        from components import responsive
        return responsive.apply(project,items,kit)
    if kit.get("staging",{}).get("name")=="adaptive":
        from components import arrangement
        return arrangement.apply(project,items,kit)
    # A custom or locked shot can depend on the project-wide accent. In that
    # case do not recolour it as a side effect of styling a sibling.
    if "staging" not in kit or not any(
            s.get("locks") or s.get("avoid") or any(items[s["id"]].get(k)
            for k in ("panel","focus","overlays","avoid")) for s in project["segments"]):
        project["accent"]=style["accent"]
    w,h,fps=project["canvas"]
    for i,seg in enumerate(project["segments"]):
        item=items[seg["id"]]
        if "staging" in kit:
            from components.staging import arrange
            # An explicit score owns placement, not the legacy palette layout.
            # If it can't be applied, retain the director's shot, not a partial redesign.
            arrange(project,seg,item,i,kit)
            continue
        if seg.get("protect") or seg.get("locks") or "clean_layers" not in seg:continue
        layers=seg["layers"]
        seg["bg"]=style["bg"]
        if not any(item.get(k) for k in ("avoid","panel","focus","overlays","lock_picture")):
            _arrange(layers,style["layout"],w,h)
        extras=len(item.get("overlays",[]))
        for layer in layers[:len(layers)-extras]:
            kind=layer["kind"]
            a,b=layer.get("at",[0,seg["frames"]])
            duration=max(1,min((b-a)//2,round(fps*motion["rise_s"])))
            if "curve" in motion and (kind in ("type","metric","reveal","chapter","end")
                    or kind=="media" and not item.get("lock_picture")):
                layer["curve"]=motion["curve"]
            if kind=="media" and not item.get("lock_picture"):
                enter="enter" in layer
                layer["radius"]=style["radius"]
                if enter:
                    layer.pop("enter",None);layer.pop("fade",None)
                    action=motion["picture"]
                    if action=="side":layer["enter"]=[48,0]
                    if action=="up":layer["enter"]=[0,36]
                    if action=="fade":layer["fade"]=True
                    layer["rise"]=duration
            elif kind=="ruler":
                layer["enabled"]=motion["ruler"]
            elif kind=="focus":
                layer.update(pulse=motion["pulse"],rise=duration)
            elif kind=="chapter":
                layer.update(color=style["fg"],rise=duration)
            elif layer.get("text"):
                detail=layer.get("name","").startswith("detail_")
                layer.update(kind=motion["detail" if detail else "headline"],rise=duration,
                             weight=style["weight"],color="accent" if detail else style["fg"])
    return project


def cli(argv):
    ap=argparse.ArgumentParser(prog="director.cmd library")
    sub=ap.add_subparsers(dest="op")
    copy=sub.add_parser("save")
    copy.add_argument("name",type=ident)
    copy.add_argument("--type",choices=TYPES,required=True)
    copy.add_argument("--style",type=ident,required=True)
    copy.add_argument("--motion",type=ident,required=True)
    copy.add_argument("--label",required=True)
    add=sub.add_parser("add")
    add.add_argument("group",choices=["styles","motions"]);add.add_argument("name",type=ident);add.add_argument("--spec",required=True)
    sub.add_parser("list")
    args=ap.parse_args(argv)
    if args.op=="save":
        result=install("recipes",args.name,dict(type=args.type,label=args.label,style=args.style,motion=args.motion))
    elif args.op=="add":
        spec=local(Path.cwd(),args.spec)
        need(spec.suffix.lower()==".json" and spec.stat().st_size<=4096,"仅允许小型参数文件")
        result=install(args.group,args.name,read(spec))
    else:
        import motion
        from components.staging import SCORES
        from components import arrangement, responsive
        from components.shotlib import catalog as shot_catalog, categories
        result=dict(**catalog(),components=motion.KINDS,defaults=DEFAULTS,
                    staging=dict(SCORES,adaptive=arrangement.select()["label"],responsive=responsive.select()["label"]),
                    shot_categories=categories(),shots=shot_catalog())
    print(json.dumps(result,ensure_ascii=False))
