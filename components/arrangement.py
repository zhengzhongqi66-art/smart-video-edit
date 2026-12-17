"""Deterministic editorial routing. Use existing title cells; never re-cut a source."""
from pathlib import Path
from pipeline import digest, key, need
from components import shotlib

# Full-frame cards are NOT safe overlays. Only these have a bounded title adapter.
ADAPTERS = {"blur-slide":"blur", "paper-title-card":"paper",
            "split-text-stagger":"split", "brace-expand":"brace"}
EVIDENCE = {"demo","product","work","result","action","verify","entry","operation",
            "reaction","change","proof","process","reading","example","comparison"}
PURPOSE = {"hook":"开场问题","effect":"效果导入","chapter":"章节切换",
           "cta":"收尾提示","closing":"收尾标题","open":"引入","end":"收尾标题"}


def compiler():
    return key([digest(Path(__file__)),shotlib.renderer_key("blur-slide")])


def select():
    return dict(name="adaptive",label="按内容角色和阅读时间选择标题动效",compiler=compiler())


def candidates(kit,role):
    # Preference order, not an obligation to fill a slot.
    if kit["type"]=="tutorial":
        return ["brace-expand","blur-slide"] if role=="chapter" else []
    if role in ("end","cta","closing"):
        return ["blur-slide","paper-title-card"]
    if kit["type"]=="commerce":
        return ["split-text-stagger","blur-slide"] if kit["recipe"]=="fast" else ["paper-title-card","blur-slide"]
    if kit["recipe"]=="tech" or role=="chapter":
        return ["brace-expand","blur-slide"]
    return ["blur-slide","split-text-stagger"]


def decide(kit,canvas,shots,clean=False):
    """shots: ordered (source spec, frame count, effective title) triples."""
    fps=canvas[2]
    result=[]
    start=0
    last=-100*fps
    recent={}
    previous=-2
    for index,(item,n,text) in enumerate(shots):
        sid=item.get("id")
        role=item.get("staging_role",sid)
        if role not in EVIDENCE and role not in PURPOSE:
            role=item.get("layout",role)
        def keep(reason):
            return dict(applied=False,reason=reason,role=role)
        if clean:
            state=keep("净版不添加包装")
        elif "layer_policy" in item:
            state=keep("按指定叠加策略处理，不追加自动标题")
        elif item.get("protect") or item.get("locks") or item.get("layout")=="full":
            state=keep("原样保留全屏实录或受保护片段")
        elif sid in EVIDENCE or role in EVIDENCE or any(item.get(k) for k in
                ("action","pauses","avoid","panel","focus","overlays","captions","srt","claims")):
            state=keep("保留演示、商品证据、阅读窗口或手工布局")
        elif item.get("layout") in ("number","focus") or item.get("value") is not None:
            state=keep("数字和焦点沿用已核实的原布局")
        elif role not in PURPOSE or not candidates(kit,role):
            state=keep("无明确的标题用途，不按文件名或位置猜测")
        elif not text or not text.strip() or not text.isprintable() or len(text)>10:
            state=keep("标题缺失或过长，保留原生排版")
        elif n<round(fps*max(1.6,.76+.19*len(text))):
            state=keep("剩余阅读时间不足，不加动效")
        elif previous==index-1 or start-last<4*fps:
            state=keep("相邻段或距上次强调不足四秒，留出观看间隔")
        else:
            options=[slug for slug in candidates(kit,role) if start-recent.get(slug,-100*fps)>=9*fps]
            if not options:
                state=keep("九秒内已用过可用动效，不重复")
            else:
                slug=options[0]
                spec=shotlib.lookup(slug)
                need(slug in ADAPTERS and spec["inputs"]==["text"],"不是已适配的标题镜头")
                state=dict(applied=True,name="adaptive",role=role,number=spec["number"],
                           shot=slug,label=spec["label"],picture_fixed=True,
                           settled_by_frame=min(n//2,round(fps*.72)),
                           reason=PURPOSE[role]+"，只替换原有标题入场")
                recent[slug]=last=start
                previous=index
        result.append(state)
        start+=n
    return result


def apply(project,items,kit):
    from editclock import hits
    need(kit["staging"]==select(),"编排版本已变，重新规划")
    rows=[];titles=[]
    for i,seg in enumerate(project["segments"]):
        item=dict(items[seg["id"]],id=seg["id"])
        for flag in ("protect","locks","avoid","captions"):
            if seg.get(flag):item[flag]=seg[flag]
        layers=seg["layers"]
        title=next((l for l in layers if l.get("name")==("title_"+seg["id"] if i else "hero")),None)
        if ("clean_layers" not in seg or not title or layers[0]["kind"]!="media"
                or title["kind"] not in ("reveal","end")
                or any(l["kind"] not in ("chapter","reveal","type","ruler","end") for l in layers[1:])
                or hits(title["box"],layers[0]["box"])):
            item["protect"]=True
        titles.append(title)
        rows.append((item,seg["frames"],(title or {}).get("text","")))
    decisions=decide(kit,project["canvas"],rows)
    project["staging_decisions"]={}
    for seg,title,state in zip(project["segments"],titles,decisions,strict=True):
        project["staging_decisions"][seg["id"]]=state
        if not state["applied"]:continue
        # No changes to the picture layer, source clock, clean version, anchors, or sound.
        seg["staging"]=state
        title.update(kind="reveal",motif=state["shot"],rise=state["settled_by_frame"],
                     motif_accent=project["accent"])
    return project


def paint(im,layer,frame):
    """Adapt the same glyph engines to one clipped box, preserving the live background."""
    from components.shot_type import _run, braces
    x,y,w,h=layer["box"]
    cell=im.crop((x,y,x+w,y+h))
    text=layer["text"]
    mode=ADAPTERS[layer["motif"]]
    fg=layer["color"];accent=layer["motif_accent"]
    t=min(1,frame/max(1,layer["rise"]))
    if mode=="brace":
        braces(cell,text,w/2,h/2,h*.58,w*.71,t,fg,accent,margin=h*.23)
    else:
        _run(cell,text,w/2,h*.46,round(h*.57),w*.91,t,mode,accent,foreground=fg)
    im.paste(cell,(x,y))
