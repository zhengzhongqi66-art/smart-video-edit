"""Editorial layouts, not hardcoded shots. All values are formulas in the target canvas."""
from copy import deepcopy
from pipeline import need
from storyboard import check_copy

LOOKS={
    "paper":("#f5f0e5","#102e30","#b43d1f"),
    "ink":("#0e1723","#edf4ff","#94daff"),
    "citrus":("#12170e","#f8fbe7","#cbf969"),
    "plum":("#211029","#fff0ed","#ffa583"),
}

def apply(project,brief,items):
    """Keep the clean picture uncropped. Fit motion panels around it, never over it."""
    w,h,fps=project["canvas"];portrait=h>w
    genre=project["type"]
    default={"intro":"citrus","tutorial":"ink","commerce":"paper"}[genre]
    name=brief.get("look",default)
    need(name in LOOKS,"不存在该风格")
    bg,fg,accent=LOOKS[name]
    project["accent"]=brief.get("accent",accent)
    product=brief.get("product")
    sections=project["segments"]
    for i,s in enumerate(sections):
        item=items[s["id"]]
        s["bg"]=bg
        if s.get("protect") or item.get("layout")=="full" or brief.get("clean"):continue
        # The exact same input and time window back both versions.
        plain=deepcopy(s["layers"])
        s["clean_layers"]=plain
        src=s["layers"][0]
        n=s["frames"]
        phase=item.get("layout","open" if i==0 else "end" if i==len(sections)-1 else "step")
        need(phase in ("open","end","step","number","focus"),"布局不可用")
        label=item.get("heading") or brief["title"]
        small=item.get("detail","")
        value=item.get("value")
        if value is not None:
            need(phase=="number" and item.get("basis"),"数字或对比必须有依据")
        elif phase=="number":raise ValueError("缺少数字依据，不填示例数字")
        check_copy(dict(text=" ".join([label,small,str(value or "")]),claims=item.get("claims",[])),product,s["id"])
        if portrait:
            panel=[44,270,w-88,h-328]
            title=[66,45,w-132,119]
            sub=[70,168,w-140,60]
            guide=[62,241,w-124,11]
            badge=[w-204,32,144,144]
        else:
            panel=[697,80,w-753,h-160]
            title=[69,330,575,147]
            sub=[73,520,555,110]
            guide=[78,895,509,41]
            badge=[70,75,502,56]
        if item.get("panel"):panel=item["panel"]
        src.update(box=panel,fit="contain",radius=18)
        if phase=="open" and not item.get("lock_picture"):
            src.update(enter=[0,38] if portrait else [65,0],rise=min(n//3,14))
        # Each overlay is a normal editable layer; names are stable across variants.
        def add(kind,box,**kw):
            s["layers"].append(dict(kind=kind,box=box,**kw))
        if not portrait:
            tag=brief.get("series") or {"tutorial":"操作步骤","intro":"产品介绍","commerce":"商品展示"}[genre]
            check_copy(dict(text=tag),product,s["id"])
            add("chapter",badge,text=tag,number=str(i+1).zfill(2),color=fg,rise=min(14,n//3))
        title_kind="end" if phase=="end" else "reveal"
        add(title_kind,title,text=label,color=fg,weight=840,rise=min(round(.58*fps),n//2),size=98 if portrait else 118,
            name="hero" if not i else "title_"+s["id"],align=.5 if phase=="end" else 0,min_size=30,
            alternatives=([[66,83,948,120]] if portrait and not small and value is None else
                          [] if portrait else [[69,705,575,141]]))
        if small or value is not None:
            add("metric" if value is not None else "type",sub,text=str(value if value is not None else small),
                name="detail_"+s["id"],size=round(sub[3]*.83),color="accent",weight=710,rise=max(1,min(n//2,fps)),
                at=[min(n//4,10),n])
        if phase!="end":add("ruler",guide)
        if "focus" in item:
            # Coordinates supplied from evidence, in normalized unscaled source space.
            a,b,c,d=item["focus"]
            need(0<=a<a+c<=1 and 0<=b<b+d<=1,"焦点坐标越界")
            iw,ih=item["dims"];x,y,p,q=panel
            ratio=min(p/iw,q/ih); pw,ph=iw*ratio,ih*ratio
            box=[round(x+(p-pw)/2+a*pw),round(y+(q-ph)/2+b*ph),round(c*pw),round(d*ph)]
            add("focus",box,at=item.get("focus_at",[min(8,n//4),n]),pulse=True,rise=min(10,n//3))
        if phase=="focus":need("focus" in item,"操作聚焦需要已核对坐标，不虚构鼠标位置")
        for extra in item.get("overlays",[]):
            need(extra["kind"] not in ("media","seam"),"增加素材必须经过授权与源片检查")
            check_copy(dict(text=extra.get("text",""),claims=item.get("claims",[])),product,s["id"])
            s["layers"].append(deepcopy(extra))
    return project
