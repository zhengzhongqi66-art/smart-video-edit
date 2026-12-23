"""Frame-aware copy planner. Compile normal editable layers; no decisions during playback."""
from copy import deepcopy
from collections import Counter
import re

from pipeline import digest, key, need, ROOT
from editclock import overlaps
from components import picture_field, typefaces, type_pair, visual_text, visual_layout, visual_clock, art_direction
from components.visual_text import measure, reading_frames
from motion import copy_layout

ROLES = ("auto","title","lyric","credit","instruction","metric","caption")
HAN = re.compile(r"[\u3400-\u9fff]")


def select():
    files = ("components/responsive.py","components/layer_policy.py","src/direction.py")
    return dict(name="responsive",label="按实拍留白、内容和阅读时间联合编排",
                visual_engine=visual_layout.compiler(),compiler=key([digest(ROOT/name) for name in files]))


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


def group(copy,fonts,size,limit,upright,floor):
    """Role hierarchy uses optical support sizes and preserves the authored headline size."""
    gap = round(size*.27)
    layers,metrics = [],[]
    advance = extent = 0
    for (name,text,level),(face,weight) in zip(copy,fonts,strict=True):
        if level=="lead":
            px = size
        else:
            nominal = max(floor,round(size*(.4 if level=="index" else .49)))
            px = max(floor,type_pair.adapt(text,face,weight,nominal)[0])
            if px>size*.66:return None
        row = dict(text=text,font=face,weight=weight,size=px,name=name)
        dims = measure(row,limit,upright)
        if not dims or not upright and not copy_layout(row,*dims):return None
        w,h = dims
        row["box"] = [0,0,w,h]
        layers.append(row)
        metrics.append(type_pair.optics(face,weight,px,text))
        advance += (w if upright else h)+gap
        extent = max(extent,h if upright else w)
    pair = type_pair.review(layers,metrics,0,hierarchy=True)
    if not pair:return None
    advance -= gap
    return layers, (advance,extent) if upright else (extent,advance),gap,0,pair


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


def entrance(kit,role,measures,signals,room,fps,previous):
    if (room<round(fps*.18) or any(m["large_changes"] for m in measures)
            or any(s["movement"]>.08 for s in signals)):
        return 0
    limit = {"instruction":.18,"metric":.24,"caption":.14,"credit":.46,"lyric":.58}.get(role,.48)
    if any(m["peak_delta"]>.055 or m["moving_share"]>.055 for m in measures):
        limit = min(limit,.12)
    if previous and previous["role"]==role:limit *= .65
    return round(fps*min(limit,kit["motion"]["rise_s"]))


def fonts_for(copy,role,genre,strong,compact):
    """A high-risk shot must be able to retreat to one real, fully covering family."""
    chosen = [font_for(t,role,level!="lead",strong,genre,compact) for _,t,level in copy]
    if not all(chosen):return
    yield chosen
    if len({f for f,_ in chosen})==1:return
    for face in dict.fromkeys([chosen[0][0],"notosanssc"]):
        lo,hi = typefaces.catalogue()[face]["weights"]
        if strong and hi<500 or any(typefaces.missing(face,t) for _,t,_ in copy):continue
        yield [(face,max(lo,min(hi,weight))) for _,weight in chosen]
        return


def prepare(project,shots,items,copy):
    """A linked group is ONE event; reject it as a whole if no common placement is safe."""
    canvas = project["canvas"]
    w,h,fps = canvas
    unit = min(w,h)
    seg = shots[0][1]
    sid = seg["id"]
    scope = items[sid].get("typeset")
    role,why = classify(scope["role"] if scope else "auto",copy[0][1],project["type"])
    at = scope["at"] if scope else [0,seg["frames"]]
    start = shots[0][0]+at[0]
    last_offset,last = shots[-1]
    end = last_offset+(items[last["id"]]["typeset"]["at"][1] if scope else last["frames"])
    read = reading_frames([t for _,t,_ in copy],fps)
    cue = dict(id=sid,at=[start,end],text=copy[0][1],role=role,first_window=at[1]-at[0],read_frames=read)
    state = dict(name="responsive",applied=False,role=role,classified_by=why,read_frames=read,
                 mode="overlay" if scope else "exterior")
    if end-start<read:
        return cue,[],dict(state,reason="完整阅读时间不足，不截字、不延长镜头")
    observed,avoid,measures = [],[],{}
    spaces = None
    for _,shot in shots:
        name = shot["id"]
        item = items[name]
        auth = item.get("typeset")
        span = auth["at"] if auth else [0,shot["frames"]]
        field,metrics = picture_field.probe(project,shot,item,span,bool(auth))
        observed.append((name,metrics["sample_frames"],field))
        measures[name] = metrics
        avoid.extend(r["box"] for r in shot.get("avoid",[]) if overlaps(span,r.get("at",[0,shot["frames"]])))
        regions = list(areas(canvas,shot,auth,field.rect))
        spaces = regions if spaces is None else [picture_field.intersection(a,b) for a in spaces for b in regions]
    state["measures"] = measures
    cx,cy = [sum(m["centre"][j] for m in measures.values())/len(shots) for j in (0,1)]
    busy = any(m["peak_delta"]>.09 for m in measures.values())
    aim_x = .5+max(-.28,min(.28,(.5-cx)*1.3)) if scope else .5
    aim_y = {"credit":.79,"lyric":.76,"caption":.8,"instruction":.23}.get(role,.46)
    target = [aim_x*w,max(.18,min(.82,aim_y+(.5-cy)*.68))*h]
    floor = max(24,round(unit*.029))
    nominal = round(unit*{"credit":.061,"caption":.056,"instruction":.078,
                          "lyric":.073,"metric":.123}.get(role,.105))
    can_stack = role in ("title","lyric","credit") and all(
        re.fullmatch(r"[\u3400-\u9fff ]{1,12}",t) for _,t,_ in copy)
    profile = project.get("kit",{}).get("art_direction")
    voices = []
    if profile and role in ("title","credit","lyric"):
        voices = [art_direction.voice(profile,t,"support" if level!="lead" else
                                       ("body" if role=="credit" else "display")) for _,t,level in copy]
        state["art_from"] = profile["origin"]
        state["matched"] = bool(all(voices))
    styled = bool(voices and all(voices))
    if styled:
        if profile["vertical"]>.62 and can_stack:target=[w*(.86 if cx<.5 else .14),h*.5]
        nominal = round(unit*max(.052,min(.105,voices[0]["scale"])))
    rejected = Counter(geometry=0,avoid=0,contrast=0,texture=0,glyph=0)
    options = {}

    def consider(shape,space,size,upright,scale,strong,compact,penalty=0.,inline=False,directed=False):
        if not shape or any(a>b for a,b in zip(shape[1],space[2:])):
            rejected["geometry"] += 1
            return
        pair = shape[-1]
        if directed:
            for row,voice in zip(shape[0],voices,strict=True):
                row["finish"] = art_direction.finish(voice,profile)
            if upright and shape[1][1]>.60*h:return
        for box,signals,align,cost in visual_layout.search(shape,space,target,canvas,observed,avoid,
                max(1,round(size*.4)),strong,end-start,rejected,busy=busy):
            cost += ((1-scale)*.95+(.19 if compact else 0)+penalty
                     +(.24 if not upright and shape[0][0]["box"][3]>size*1.5 else 0)
                     +(.25 if upright and space[2]>=space[3]*.55 else 0))
            form = "inline" if inline else "column" if upright else "line"
            if styled and not inline:
                cost += (0 if directed else 1.6)+(.80 if upright!=(profile["vertical"]>.62) else 0)
            tag = form,align,pair["mixed"]
            if tag in options and cost>=options[tag]["cost"]:continue
            layers = visual_layout.place(shape,*box[:2],align,upright)
            options[tag] = dict(cost=round(cost,5),form=form,box=box,align=align,pairing=pair,
                                signals=signals,layers=layers,reinforced=strong,condensed=compact)

    # An exact focus span or a script change may justify an inline hierarchy.
    mixed = dict(id=sid,text=cue["text"],mood="quiet" if role in ("credit","lyric") else "story",energy=.4)
    if scope and "focus" in scope:mixed["focus"] = scope["focus"]
    mixed["parts"] = visual_text.parts(mixed)
    if scope and len(copy)==1 and (mixed.get("focus") or mixed.get("script_runs") and role!="metric"):
        palette = type_pair.system([mixed],"modern" if project["type"]=="commerce" else "auto")
        for space in spaces:
            for scale in (1,.84,.7):
                size = round(nominal*scale)
                shape = visual_layout.shape(mixed,palette,False,True,size,False,space[2],True)
                if not shape or not shape[-1]["mixed"]:continue
                for i,l in enumerate(shape[0]):l["name"] = "lead_"+str(i)
                consider(visual_layout.inline(shape,size),space,size,False,scale,False,False,-.2,True)
    if styled:
        fonts = [(v["font"],v["weight"]) for v in voices]
        for space in spaces:
            for upright in ((False,True) if can_stack else (False,)):
                for scale in (1,.87):
                    size = round(nominal*scale)
                    if min(space[2:])<floor:continue
                    shape = group(copy,fonts,size,min(space[2],round(w*.78)),upright,floor)
                    consider(shape,space,size,upright,scale,False,False,directed=True)
    for strong,compact in ((False,False),(True,False),(False,True)):
        if compact and role not in ("title","metric"):continue
        families = list(fonts_for(copy,role,project["type"],strong,compact))
        if not families:rejected["glyph"]+=1
        for space in spaces:
            aw,ah = space[2:]
            if min(aw,ah)<floor:
                rejected["geometry"]+=1
                continue
            for upright in ([False,True] if can_stack and not compact else [False]):
                for scale in (1,.84,.7):
                    size = max(round(unit*.045),round(nominal*scale))
                    for index,fonts in enumerate(families):
                        shape = group(copy,fonts,size,min(aw,round(w*.78)),upright,floor)
                        consider(shape,space,size,upright,scale,strong,compact,index*.13)
    state.update(rejected=dict(rejected),candidates=len(options))
    if not options:state["reason"] = "缺字、空间、避让或跨帧可读性不达标，保留原画"
    return cue,sorted(options.values(),key=lambda c:c["cost"]),state


def finish(project,shots,items,kit,copy,cue,choice,state,previous):
    fps = project["canvas"][2]
    measures = state.pop("measures",{})
    rows = {seg["id"]:[] for _,seg in shots}
    if choice:
        a,b = cue["at"]
        inline = choice["form"]=="inline"
        cue["entrance"] = entrance(kit,cue["role"],measures.values(),choice["signals"].values(),
                                   b-a-state["read_frames"],fps,previous)
        cue["together"] = inline
        visual_clock.timing(cue,choice,fps)
        clock = cue["motion"]
        for seg,layer in visual_clock.slices(cue,choice,shots):
            layer["rise"] = clock["attack"] if len(shots)==1 else 0
            rows[seg["id"]].append(layer)
        state.update(applied=True,reason="平衡画面重心、避让与阅读时间",
                     upright=choice["form"]=="column",hold_frames=clock["hold"],motion=clock,
                     rhythm={"wipe":"分组揭示","fade":"分组淡入","cut":clock["basis"]}[clock["mode"]])
        state.update({k:choice[k] for k in ("box","align","reinforced","condensed","pairing","form")})
        if "art_from" in state:
            state["art_applied"] = "finish" in choice["layers"][0]
    for offset,seg in shots:
        sid = seg["id"]
        scope = items[sid].get("typeset")
        layers = rows[sid]
        info = dict(state,at=scope["at"] if scope else [0,seg["frames"]])
        if scope and scope.get("focus"):
            info["focus"] = dict(text=scope["focus"],applied=bool(choice and inline))
        if measures:info["picture"] = measures[sid]
        if choice:
            levels = ["lead"]*len(layers) if inline else [entry[2] for entry in copy]
            if inline and scope.get("focus"):levels[choice["pairing"]["lead"]] = "focus"
            info.update(signal=choice["signals"][sid],settled_by_frame=max(info["at"][0],b-clock["hold"]-offset),
                        hierarchy=[dict(level=k,**l) for k,l in zip(levels,layers,strict=True)])
            if len(shots)>1:info["continuity"] = dict(shots=scope["carry"],window=cue["at"],offset=offset)
        yield layers,info


def solve(project,seg,item,kit,copy,previous=None):
    shots,items = [(0,seg)],{seg["id"]:item}
    cue,options,state = prepare(project,shots,items,copy)
    choice = visual_layout.direct([cue],{cue["id"]:options},project["canvas"][2])[0]
    return next(finish(project,shots,items,kit,copy,cue,choice,state,previous))


def apply(project,items,kit):
    """Never implicitly authorize text on protected, hand-directed or evidence shots."""
    need(kit["staging"]==select(),"编排规则或字库清单已变，重新规划")
    decisions = project["staging_decisions"] = {}
    project["visual_engine"] = kit["staging"]["visual_engine"]
    events,pools,requests = [],{},{}
    offset = 0
    timeline = []
    for seg in project["segments"]:
        timeline.append((offset,seg))
        offset += seg["frames"]
    for i,(offset,seg) in enumerate(timeline):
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
            events.append(dict(id=sid))
            continue
        else:
            seg["bg"] = kit["style"]["bg"]
            copy = [(title["name"],title["text"],"lead")]
            for layer in graphics:
                if layer["kind"]=="chapter":
                    copy.append(("index_"+sid,layer["number"]+"  "+layer["text"],"index"))
                elif layer["kind"] in ("type","metric"):
                    copy.append((layer["name"],layer["text"],"support"))
        chain = scope.get("carry",[sid]) if scope else [sid]
        if chain[0]!=sid:continue
        shots = timeline[i:i+len(chain)]
        need([s["id"] for _,s in shots]==chain,"续显只允许相邻的已授权段")
        cue,options,state = prepare(project,shots,items,copy)
        events.append(cue)
        pools[sid] = options
        requests[sid] = shots,copy,state

    previous = None
    seen = Counter()
    for event in events:
        if "text" in event:
            seen[event["text"]]+=1
            event["occurrence"] = seen[event["text"]]
    for event,choice in zip(events,visual_layout.direct(events,pools,project["canvas"][2]),strict=True):
        if event["id"] not in requests:
            previous = None
            continue
        shots,copy,state = requests[event["id"]]
        output = finish(project,shots,items,kit,copy,event,choice,state,previous)
        for (_,seg),(layers,info) in zip(shots,output,strict=True):
            sid = seg["id"]
            item = items[sid]
            decisions[sid] = info
            previous = info if layers else None
            if item.get("typeset"):
                if any("finish" in l for l in layers):
                    item["typeset"]["ink"] = {l["name"]:l["finish"] for l in layers}
                item["layer_policy"] = dict(mode="overlay" if layers else "keep",scope=item["typeset"],
                                            effects=[dict(effect="typeset",**l) for l in layers])
            elif layers:
                seg["layers"][1:] = layers
            else:
                seg["layers"] = deepcopy(seg["clean_layers"])
    return project
