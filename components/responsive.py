"""Frame-aware copy planner. Compile normal editable layers; no decisions during playback."""
from copy import deepcopy
import math
import re

from pipeline import digest, key, need, ROOT
from editclock import hits, overlaps
from components import canvas, picture_field, typefaces, vertical
from motion import copy_layout

ROLES = ("auto","title","lyric","credit","instruction","metric","caption")
HAN = re.compile(r"[\u3400-\u9fff]")


def select():
    files = ("components/responsive.py","components/picture_field.py","components/typefaces.py",
             "components/canvas.py","components/vertical.py","components/layer_policy.py",
             "library/fonts.json","src/direction.py","src/motion.py")
    return dict(name="responsive",label="按实拍留白、内容和阅读时间联合编排",
                compiler=key([digest(ROOT/name) for name in files]))


def classify(request, title, genre):
    need(request in ROLES,"未知文字用途")
    if request!="auto":
        return request,"指定用途"
    if re.search(r"^(署名|出品|摄影|撰稿|导演|编曲|作[词曲]|制作|策划|credits?\b|by\b)",title,re.I):
        return "credit","署名词"
    if genre=="tutorial" or re.search(r"^(第.{1,3}步|步骤|点击|按住|拖动|选择|打开|输入|切换|安装|对齐|step\b|click\b)",title,re.I):
        return "instruction","操作语句或教程"
    if sum(c.isdigit() for c in title)>=max(1,len(title)*.24):
        return "metric","数字占比"
    if (len(title)>18 and HAN.search(title)) or len(title)>44:
        return "caption","长句"
    return "title","短标题"


def reading_frames(texts,fps):
    # Count Latin words, number groups, pauses and ideographs separately.
    tokens = re.findall(r"[A-Za-z]+|\d+(?:[.,]\d+)*|[^\s]", " ".join(texts))
    units = sum(1.5 if t[0].isdigit() else 1.3 if t[0].isascii() and t[0].isalpha()
                else .55 if t in "，。、；：！？,.;:!?" else 1 for t in tokens)
    return math.ceil(fps*max(.8,.32+units/6.5+.14*(len(texts)-1)))


def font_for(text,role,secondary,strong,genre,compact=False):
    """Pair by function and script. Prefer a real light cut only on a calm high-contrast field."""
    latin = all(ord(c)<0x250 or not c.isalpha() for c in text)
    if compact and not secondary:
        order = ("robotocondensed","smoochsans") if latin else ("wdxllubrifontsc","smileysans")
        weight = 610
    elif secondary:
        if latin:
            order = ("robotomono","inter") if role=="instruction" else ("inter","opensans")
        else:
            order = ("notosanssc","ibmplexsanssc") if strong else ("ibmplexsanssc","notosanssc")
        weight = 530 if strong else 360
    elif role=="metric":
        order = ("robotomono","inter") if latin else ("notosanssc","wdxllubrifontsc")
        weight = 760
    elif role in ("instruction","caption") or strong:
        order = ("inter","robotocondensed") if latin else ("notosanssc","wdxllubrifontsc")
        weight = 730 if strong else 600
    elif role in ("credit","lyric"):
        order = ("lora","fraunces") if latin else (("wenkai-light","notoserifsc") if role=="lyric"
                                                   else ("notoserifsc","wenkai-light"))
        weight = 320
    elif genre=="commerce":
        order = ("montserrat","inter") if latin else ("smileysans","notosanssc")
        weight = 760
    else:
        order = ("fraunces","lora") if latin else ("notoserifsc","wenkai")
        weight = 520
    if re.search(r"[ぁ-ヿ]",text):
        order = ("murecho",) if strong or secondary else ("shipporiminchob1","murecho")
    for face in dict.fromkeys((*order,"notosanssc","notoserifsc")):
        if typefaces.configured(face) and not typefaces.missing(face,text):
            lo,hi = typefaces.catalogue()[face]["weights"]
            return face,max(lo,min(hi,weight))
    return None


def measure(layer, width, upright):
    """Measure the exact face; never allow the compositor to silently shrink a hierarchy."""
    size = layer["size"]
    if upright:
        layer.update(kind="column",tracking=round(size*.12))
        w,h,_ = vertical.measure(layer)
        return w+6,h+6
    layer.update(kind="reveal",min_size=size)
    f = canvas.font(size,layer["weight"],layer["font"])
    def bounds(line):
        l,t,r,b = f.getbbox(line)
        return r-l+4,b-t+4
    w,h = bounds(layer["text"])
    if w+14<=width:
        return w+14,math.ceil(h/.9)+4
    # Line breaks are delegated to the same punctuation/word-aware wrapper used for rendering.
    plan = copy_layout(layer,width,3*size)
    if plan and len(plan[0])==2:
        return width,sum(bounds(line)[1] for line in plan[0])+plan[-1]+4
    return None


def group(copy, fonts, size, limit, upright, floor):
    """Order is hierarchical, not painter's order. Small copy never crowds out the lead."""
    gap = round(size*.27)
    layers = []
    advance = extent = 0
    for (name,text,level),(face,weight) in zip(copy,fonts,strict=True):
        px = size if level=="lead" else max(floor,round(size*(.4 if level=="index" else .49)))
        if level!="lead" and px>size*.66:
            return None
        row = dict(text=text,font=face,weight=weight,size=px,name=name)
        dims = measure(row,limit,upright)
        if not dims:
            return None
        w,h = dims
        if not upright and not copy_layout(row,w,h):
            return None
        row["box"] = [0,0,w,h]
        layers.append(row)
        advance += (w if upright else h)+gap
        extent = max(extent,h if upright else w)
    advance -= gap
    return layers, (advance,extent) if upright else (extent,advance),gap


def position(shape, x, y, align, upright):
    layers,(w,h),gap = shape
    offset = 0
    placed = []
    for layer in layers:
        _,_,p,q = layer["box"]
        if upright:
            box = [x+w-p-offset,y,p,q]
            offset += p+gap
        else:
            box = [x+round((w-p)*align),y+offset,p,q]
            offset += q+gap
        placed.append(dict(layer,box=box,align=align))
    return placed


def areas(canvas_size, seg, scope, active):
    w,h,_ = canvas_size
    m = round(min(w,h)*.055)
    safe = [m,m,w-2*m,h-2*m]
    if scope:
        yield picture_field.intersection(safe,picture_field.intersection(active,scope["box"]))
        return
    # Never move the authored picture panel. Reserve its complete entry sweep.
    base = seg["layers"][0]
    x,y,p,q = base["box"]
    dx,dy = base.get("enter",[0,0])
    l,t,r,b = x+min(0,dx),y+min(0,dy),x+p+max(0,dx),y+q+max(0,dy)
    for rect in ([0,0,l-m,h],[r+m,0,w-r-m,h],[0,0,w,t-m],[0,b+m,w,h-b-m]):
        region = picture_field.intersection(rect,safe)
        if min(region[2:])>=36:
            yield region


def rhythm(kit, role, metrics, local, at, read, fps, previous, upright):
    room = at[1]-at[0]-read
    if room<round(fps*.18) or metrics["large_changes"] or local["movement"]>.08:
        return 0,0,"直切 · 变化大或阅读余量少"
    limit = {"instruction":.18,"metric":.24,"caption":.14,"credit":.46,"lyric":.58}.get(role,.48)
    if metrics["peak_delta"]>.055 or metrics["moving_share"]>.055:
        limit = min(limit,.12)
    if previous and previous["role"]==role:
        limit *= .65
    budget = min(room,round(fps*min(limit,kit["motion"]["rise_s"])))
    delay = round(budget*.37)
    return budget-delay,delay,"分组淡入" if upright else "分组揭示"


def solve(project,seg,item,kit,copy,previous=None):
    scope = item.get("typeset")
    w,h,fps = project["canvas"]
    unit = min(w,h)
    at = scope["at"] if scope else [0,seg["frames"]]
    role,why = classify(scope["role"] if scope else "auto",copy[0][1],project["type"])
    read = reading_frames([t for _,t,_ in copy],fps)
    state = dict(name="responsive",applied=False,role=role,classified_by=why,at=at,read_frames=read,
                 mode="overlay" if scope else "exterior")
    if at[1]-at[0]<read:
        return [],dict(state,reason="完整阅读时间不足，不截字、不延长镜头")
    field,metrics = picture_field.probe(project,seg,item,at,bool(scope))
    state["picture"] = metrics
    avoid = [r["box"] for r in seg.get("avoid",[]) if overlaps(at,r.get("at",[0,seg["frames"]]))]
    cx,cy = metrics["centre"]
    # Balance the visual mass without chasing it from frame to frame.
    aim_x = .5+max(-.28,min(.28,(.5-cx)*1.3)) if scope else .5
    aim_y = {"credit":.79,"lyric":.76,"caption":.8,"instruction":.23}.get(role,.46)
    aim_y = max(.18,min(.82,aim_y+(.5-cy)*.68))
    floor = max(24,round(unit*.029))
    nominal = round(unit*{"credit":.061,"caption":.056,"instruction":.078,
                          "lyric":.073,"metric":.123}.get(role,.105))
    can_stack = (role in ("title","lyric","credit") and
                 all(re.fullmatch(r"[\u3400-\u9fff ]{1,12}",t) for _,t,_ in copy))
    best = None
    rejected = dict(geometry=0,avoid=0,contrast=0,texture=0,glyph=0)
    state["rejected"] = rejected
    for strong,compact in ((False,False),(True,False),(False,True)):
        # Test condensed originals before sacrificing a line or lowering the reading floor.
        if compact and (role not in ("title","metric") or best and best[0]<.2):
            continue
        fonts = [font_for(t,role,level!="lead",strong,project["type"],compact) for _,t,level in copy]
        if not all(fonts):
            rejected["glyph"] += 1
            continue
        for left,top,aw,ah in areas(project["canvas"],seg,scope,field.rect):
            if min(aw,ah)<floor:
                rejected["geometry"] += 1
                continue
            for upright in ([False,True] if can_stack and not compact else [False]):
                for scale in (1,.84,.7):
                    size = max(round(unit*.045),round(nominal*scale))
                    shape = group(copy,fonts,size,min(aw,round(w*.78)),upright,floor)
                    if not shape or shape[1][0]>aw or shape[1][1]>ah:
                        rejected["geometry"] += 1
                        continue
                    gw,gh = shape[1]
                    # Include an optical balance point, not just the corners and centre.
                    def anchors(origin,room,extent,target):
                        pos = (target-origin-extent/2)/max(1,room-extent)
                        return sorted({0,.5,1,min(1,max(0,round(pos,3)))})
                    for ax in anchors(left,aw,gw,aim_x*w):
                        for ay in anchors(top,ah,gh,aim_y*h):
                            x = left+round((aw-gw)*ax)
                            y = top+round((ah-gh)*ay)
                            rect = [x,y,gw,gh]
                            if any(hits(rect,r) for r in avoid):
                                rejected["avoid"] += 1
                                continue
                            signal = field.read(rect)
                            if signal["contrast"]<4.5:
                                rejected["contrast"] += 1
                                continue
                            if signal["texture"]>.21 or signal["movement"]>.19:
                                rejected["texture"] += 1
                                continue
                            prefer_bold = (signal["contrast"]<7 or signal["texture"]>.05 or
                                           signal["movement"]>.045 or metrics["peak_delta"]>.09)
                            if not strong and prefer_bold:
                                continue
                            px,py = (x+gw/2)/w,(y+gh/2)/h
                            align = 0 if ax<.35 else 1 if ax>.65 else .5
                            cost = (abs(px-aim_x)*1.65+abs(py-aim_y)*1.5 + (1-scale)*.95
                                    +(.19 if compact else 0)
                                    +(.24 if not upright and shape[0][0]["box"][3]>size*1.5 else 0)
                                    +signal["texture"]*4+signal["movement"]*3+1/signal["contrast"]
                                    +(.25 if upright and aw>=ah*.55 else 0)
                                    +(.23 if strong and not prefer_bold else 0))
                            if previous and previous["role"]==role:
                                cost += .14*(previous["align"]!=align)+.1*(previous["upright"]!=upright)
                                cost += .09*(previous["hierarchy"][0]["font"]!=fonts[0][0])
                            if best is None or cost<best[0]:
                                best = cost,position(shape,x,y,align,upright),rect,signal,align,upright,strong,compact
    if best is None:
        return [],dict(state,reason="缺字、空间、避让或跨帧可读性不达标，保留原画")
    _,layers,box,signal,align,upright,strong,compact = best
    rise,delay,style = rhythm(kit,role,metrics,signal,at,read,fps,previous,upright)
    for i,layer in enumerate(layers):
        layer.update(at=[at[0]+(delay if i else 0),at[1]],rise=rise,color=signal["color"])
    settle = max(l["at"][0]+l["rise"] for l in layers)
    return layers,dict(state,applied=True,reason="在可用空间内平衡画面重心、避让与阅读时间",
        box=box,signal=signal,align=align,upright=upright,reinforced=strong,condensed=compact,
        rhythm=style,settled_by_frame=settle,hold_frames=at[1]-settle,
        hierarchy=[dict(level=entry[2],**layer) for entry,layer in zip(copy,layers,strict=True)])


def apply(project,items,kit):
    """Never implicitly authorize text on protected, hand-directed or evidence shots."""
    need(kit["staging"]==select(),"编排规则或字库清单已变，重新规划")
    decisions = project["staging_decisions"] = {}
    previous = None
    for seg in project["segments"]:
        sid = seg["id"]
        item = items[sid]
        scope = item.get("typeset")
        graphics = seg["layers"][1:]
        title = next((l for l in graphics if l.get("name") in ("hero","title_"+sid)),None)
        manual = (seg.get("locks") or seg.get("captions") or any(item.get(k) for k in
                  ("layer_policy","panel","focus","overlays","effects","pauses","action")))
        if scope:
            need(not manual and seg.get("protect") and not graphics and not seg.get("clean_layers"),
                 "已有人工布局、字幕或操作锁，不能自动叠字")
            copy = [("lead",scope["title"],"lead")]
            if scope["detail"]:
                copy.append(("support",scope["detail"],"support"))
        elif (manual or seg.get("protect") or not title or "clean_layers" not in seg or
              any(l["kind"] not in ("chapter","reveal","end","type","metric","ruler") for l in graphics)):
            decisions[sid] = dict(name="responsive",applied=False,reason="保护、手动布局或未授权的原画段")
            previous = None
            continue
        else:
            seg["bg"] = kit["style"]["bg"]
            copy = [(title["name"],title["text"],"lead")]
            for layer in graphics:
                if layer["kind"]=="chapter":
                    copy.append(("index_"+sid,layer["number"]+"  "+layer["text"],"index"))
                elif layer["kind"] in ("type","metric"):
                    copy.append((layer["name"],layer["text"],"support"))
        layers,state = solve(project,seg,item,kit,copy,previous)
        decisions[sid] = state
        previous = state if layers else None
        if scope:
            item["layer_policy"] = dict(mode="overlay" if layers else "keep",scope=scope,
                                        effects=[dict(effect="typeset",**l) for l in layers])
        elif layers:
            seg["layers"][1:] = layers
        else:
            # Never leave an empty graphic panel when all its text was rejected.
            seg["layers"] = deepcopy(seg["clean_layers"])
    return project
