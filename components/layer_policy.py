"""Explicit per-segment overlay scopes. No source editing, asset inference or inherited grants."""
from copy import deepcopy
from pathlib import Path

from pipeline import digest, ident, need
from editclock import frame_span, hits, overlaps
from storyboard import frame

LIGHTS = ("flare", "ribbon", "inkburst")
KINDS = ("focus", "orbit", "label") + LIGHTS


def request(args):
    """Freeze the exact scope, not an account-wide permission or a rendering grant."""
    typeset=getattr(args,"typeset",[])
    carry=getattr(args,"carry_type",[])
    focus=getattr(args,"type_focus",[])
    need(not (carry or focus) or typeset,"强调和续显不授予叠字权限，须逐段指定排字")
    if not (args.overlay or args.keep or args.avoid_box or typeset):
        return None
    need(args.type, "指定叠加或原样段时须使用单项目")
    need(len(args.keep)==len(set(args.keep)), "原样段重复")
    recipe=dict(keep=[ident(s) for s in args.keep], overlay=args.overlay, avoid=args.avoid_box,
                compiler=digest(Path(__file__)))
    if typeset:
        need(args.staging=="responsive","指定智能排字须选择 responsive 编排")
        recipe["typeset"]=typeset
        if carry:recipe["carry"]=carry
        if focus:recipe["type_focus"]=focus
    if any(r.partition(":")[2].partition(":")[0] in LIGHTS for r in args.overlay):
        from motion import KINDS as available
        need("lightfield" in available, "本工作区没有场内光效组件，不能替换成其他效果")
        recipe["lightfield"]=digest(Path(__file__).with_name("lightfield.py"))
    return recipe


def region(raw,canvas):
    if raw=="full":return [0,0,*canvas[:2]]
    rect=[int(x) for x in raw.split(",")]
    need(len(rect)==4,"区域应为 x,y,宽,高")
    x,y,w,h=rect
    need(0<=x<x+w<=canvas[0] and 0<=y<y+h<=canvas[1],"区域越出成片画幅")
    return rect


def effect(spec,number,canvas,n):
    name=spec["effect"]
    need(name in KINDS,"未登记的叠加效果")
    a,b=frame_span(spec["at"],n)
    x,y,w,h=spec["box"]
    need(0<=x<x+w<=canvas[0] and 0<=y<y+h<=canvas[1] and min(w,h)>=32,"叠加区域过小或越界")
    layer=dict(kind=name,at=[a,b],box=[x,y,w,h],name=f"overlay_{number}")
    if name=="focus":
        # The stroke has thickness on both sides. Keep it inside the requested box.
        layer.update(box=[x+4,y+4,w-8,h-8],rise=0)
    elif name=="orbit":
        need(min(w,h)>=56,"轨道框过小")
        layer.update(box=[x+10,y+10,w-20,h-20])
    elif name=="label":
        from motion import copy_layout
        text=spec.get("text")
        need(isinstance(text,str) and text.strip() and len(text)<=40,"叠字需给出实际文案")
        layer.update(kind="reveal",text=text,rise=min(round(canvas[2]*.3),(b-a)//3),
                     color="#ffffff",align=.5,weight=820,size=min(96,round(h*.62)))
        need(copy_layout(layer,w,h),"文案放不下，请调整叠字区域")
    else:
        from motion import KINDS as available
        need("lightfield" in available,"缺少场内光效组件")
        from components.lightfield import validate_tracks
        end=b-a-1
        need(end>=3,"光效至少四帧")
        if name=="flare":
            keys=[[0,60,145,76,18,.72],[end,420,125,76,18,.72]]
        elif name=="ribbon":
            keys=[[0,9,196,215,137,.72],[end,243,137,473,68,.72]]
        else:
            keys=[[0,240,135,140,96,.75],[end,240,135,155,105,.24]]
        layer.update(kind="lightfield",space=[480,270],tracks=[dict(mode=name,keys=keys)],
                     rise=min(5,end//3),fall=min(5,end//3))
        validate_tracks(layer,b-a)
    return layer


def prepare(brief,request):
    """Called only for a fresh plan. Keep the same selected IDs, markers and ranges."""
    if not request:return
    by_id={s["id"]:s for s in brief["shots"]}
    canvas=brief["canvas"];fps=canvas[2]
    def shot(sid):
        need(sid in by_id,"未找到指定段："+sid)
        s=by_id[sid]
        need(not any(s.get(k) for k in ("pauses","locks","overlays","effects","panel","focus")),
             "已有锁定、拆段或手工布局，不能隐式覆盖")
        return s
    for sid in request["keep"]:
        shot(sid)["layer_policy"]=dict(mode="keep",effects=[])
    avoided=set()
    for raw in request["avoid"]:
        sid,sep,box=raw.partition(":")
        need(sep,"避让区缺少段名或坐标")
        shot(sid).setdefault("avoid",[]).append(dict(box=region(box,canvas)))
        avoided.add(sid)
    for raw in request["overlay"]:
        p=raw.split(":",5)
        need(len(p) in (2,4,5,6),"叠加须指定 段:效果[:起秒:止秒[:区域[:文案]]]")
        sid,name=p[:2]
        s=shot(sid)
        n=round((s["range"][1]-s["range"][0])*fps)
        policy=s.setdefault("layer_policy",dict(mode="overlay",effects=[]))
        need(policy["mode"]=="overlay",sid+" 同时要求原样与叠加，请先确认")
        at=[frame(float(k),fps) for k in p[2:4]] if len(p)>2 else [0,n]
        spec=dict(effect=name,at=at,box=region(p[4] if len(p)>4 else "full",canvas))
        need((name=="label")==(len(p)==6),"只有叠字需要提供文案")
        if name=="label":
            from storyboard import check_copy
            spec["text"]=p[5]
            check_copy(dict(text=p[5],claims=s.get("claims",[])),brief.get("product"),sid)
        need(spec not in policy["effects"],"不能重复叠加同一效果")
        effect(spec,len(policy["effects"]),canvas,n)
        policy["effects"].append(spec)
    for sid,role,start,end,box,title,detail in request.get("typeset",[]):
        from components.responsive import ROLES
        from storyboard import check_copy
        s=shot(sid)
        need("typeset" not in s and "layer_policy" not in s,"同一段不混用排字、指定效果或原样")
        need(role in ROLES and title!="-","请确认文字用途和主文案")
        detail="" if detail=="-" else detail
        for text in ([title,detail] if detail else [title]):
            need(text==text.strip() and text.isprintable() and 1<=len(text)<=100,"排字须为 1–100 个可见字符")
            check_copy(dict(text=text,claims=s.get("claims",[])),brief.get("product"),sid)
        at=[frame(float(k),fps) for k in (start,end)]
        frame_span(at,round((s["range"][1]-s["range"][0])*fps))
        s.update(protect=True,layout="full",typeset=dict(at=at,box=region(box,canvas),role=role,
                                                       title=title,detail=detail))
    for raw in request.get("type_focus",[]):
        sid,_,word=raw.partition(":")
        scope=shot(sid).get("typeset")
        need(scope and not scope["detail"] and "focus" not in scope and word and
             word==word.strip() and scope["title"].count(word)==1 and word!=scope["title"],
             "强调候选须是单层主文案中唯一、连续的部分原文")
        scope["focus"]=word
    order=list(by_id)
    for raw in request.get("carry",[]):
        chain=raw.split(":")
        need(len(chain)>=2 and chain[0] in order,"续显需要至少两个已授权段")
        i=order.index(chain[0])
        need(order[i:i+len(chain)]==chain,"续显必须按照原顺序相邻，不能跳段")
        for j,sid in enumerate(chain):
            s=shot(sid)
            scope=s.get("typeset")
            need(scope and "carry" not in scope,"续显不能重复或跨越未授权段")
            if j:
                first=by_id[chain[0]]["typeset"]
                need(all(scope.get(k)==first.get(k) for k in ("role","title","detail","focus")),
                     "续显的用途、主副文案及强调必须相同")
            n=round((s["range"][1]-s["range"][0])*fps)
            a,b=scope["at"]
            need((not j or a==0) and (j==len(chain)-1 or b==n),"续显时窗必须在切点相接")
            scope["carry"]=chain
    for s in by_id.values():
        if "layer_policy" in s:
            s["protect"]=True
            s["layout"]="full"
            check_avoid(s,round((s["range"][1]-s["range"][0])*fps))
        if s["id"] in avoided:
            need("typeset" in s or s.get("layer_policy",{}).get("mode")=="overlay","避让区须对应本次明确指定的叠加段")


def check_avoid(seg,n):
    for spec in seg["layer_policy"]["effects"]:
        for avoid in seg.get("avoid",[]):
            need(not (overlaps(spec["at"],avoid.get("at",[0,n])) and hits(spec["box"],avoid["box"])),
                 seg["id"]+" 叠加范围与避让区冲突，请缩小范围或更换位置")


def layers(policy,canvas,n):
    effects=policy["effects"]
    need(type(effects) is list and policy["mode"]==("overlay" if effects else "keep"),
         "叠加策略与效果清单不符")
    if "scope" in policy:
        return typeset_layers(policy,canvas,n)
    return [effect(spec,j,canvas,n) for j,spec in enumerate(effects)]


def typeset_layers(policy,canvas,n):
    """Replay a bounded text group only. No motion paths, arbitrary effects or extra copy."""
    from components.picture_field import intersection
    from components.vertical import validate as check_column
    from motion import copy_layout
    scope=policy["scope"]
    a,b=frame_span(scope["at"],n)
    need(intersection(scope["box"],[0,0,*canvas[:2]])==scope["box"],"排字授权越界")
    expected=[("lead",scope["title"])]
    if scope["detail"]:expected.append(("support",scope["detail"]))
    rows=[]
    if not policy["effects"]:return rows
    if not scope["detail"] and len(policy["effects"])>1:
        from components.visual_text import parts
        cue=dict(text=scope["title"],focus=scope.get("focus"))
        runs=parts(cue)
        need(cue.get("script_runs") or cue["focus"],"未授权拆换主文案")
        expected=[("lead_"+str(i),v) for i,v in enumerate(runs)]
    need(len(policy["effects"])==len(expected),"排字文案不完整")
    for spec,(name,text) in zip(policy["effects"],expected,strict=True):
        fields={"effect","kind","name","text","at","box","font","weight","size","color","rise","align"}
        column=spec["kind"]=="column"
        fields.add("tracking" if column else "min_size")
        finish=scope.get("ink",{}).get(name)
        if finish is not None:
            from components.ink_paint import validate as check_ink
            fields.add("finish")
            need(spec.get("finish")==finish and finish.get("accent") is None,"排字超出核定字色或追加装饰")
            check_ink(spec)
        if "visual_phase" in spec:
            fields.add("visual_phase")
            from components.visual_clock import validate
            left,right=frame_span(spec["at"],n)
            phase=spec["visual_phase"]
            validate(phase,right-left)
            if "carry" not in scope:
                need(phase["offset"]==0 and phase["duration"]==right-left and phase["attack"]==spec["rise"],
                     "单段时钟与排字窗口不符")
        need(set(spec)==fields and spec["effect"]=="typeset" and spec["kind"] in ("column","reveal")
             and spec["name"]==name and spec["text"]==text,"排字类型或文案与授权不符")
        start,end=frame_span(spec["at"],n)
        box=spec["box"]
        need(a<=start<end<=b and type(spec["rise"]) is int and 0<=spec["rise"]<end-start
             and 0<=spec["align"]<=1 and (finish is not None or spec["color"] in ("#ffffff","#000000"))
             and min(box[2:])>0 and intersection(box,scope["box"])==box
             and not any(hits(box,l["box"]) for l in rows),"排字越界或相互遮挡")
        layer={k:v for k,v in spec.items() if k!="effect"}
        if column:check_column(layer,end-start)
        else:need(layer["size"]==layer["min_size"] and copy_layout(layer,*box[2:]),"排字尺寸异常")
        rows.append(layer)
    return rows


def install(project,items):
    for seg in project["segments"]:
        policy=items[seg["id"]].get("layer_policy")
        if not policy:continue
        need(seg.get("protect") and not seg.get("locks") and len(seg["layers"])==1
             and "clean_layers" not in seg,"只可在新规划的原画段叠加")
        seg["layer_policy"]=deepcopy(policy)
        seg["clean_layers"]=deepcopy(seg["layers"])
        seg["layers"].extend(layers(policy,project["canvas"],seg["frames"]))


def validate(seg,canvas):
    """A policy authorizes exactly its graphic layers, never a retime or media replacement."""
    n=seg["frames"]
    base=seg.get("clean_layers",[])
    need(seg.get("protect") and len(base)==1 and base[0]["kind"]=="media"
         and base[0].get("fit")=="contain" and set(base[0])<={"kind","src","start","fit"},
         "叠加段必须保留完整原速底片")
    check_avoid(seg,n)
    need(seg["layers"]==base+layers(seg["layer_policy"],canvas,n),"叠加超出本次指定的类型、轨迹或时空范围")


def report(policy,clean=False):
    return dict(mode="clean" if clean else policy["mode"],effects=[] if clean else policy["effects"],
                picture_fixed=True,reason="净版不叠加" if clean else
                ("保留底片，仅叠加指定效果" if policy["effects"] else
                 "未找到安全排字方案，保留原画" if "scope" in policy else "本段明确要求原样"))
