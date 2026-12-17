"""Local shot registry. Public shot IDs identify a design, never executable templates."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

import pipeline as p
from pipeline import need

# Variant, local label, source category, recipe ID, reel, seconds, required inputs.
_ROWS = [
    ["blur-slide","柔焦滑入","typography","blur-slide","type",2,"text"],
    ["brace-expand","花括号开幕","typography","brace-expand","type",2,"text"],
    ["glitch-cycle","字符故障轮播","typography","glitch-cycle","type",3.2,"items4"],
    ["gradient-word-sweep","渐变充能","typography","gradient-word-sweep","type",2.4,"text"],
    ["marker-underline-title","手绘划线","typography","marker-underline-title","type",2,"text"],
    ["paper-title-card","纸张压印","typography","paper-title-card","type",2,"text"],
    ["pill-slot-cycle","胶囊换词","typography","pill-slot-cycle","type",3,"text items3"],
    ["title-demote-to-label","大字转角标","typography","title-demote-to-label","type",2.6,"text media"],
    ["split-text-stagger","逐字弹起","typography","type-assembly-moves","type",2,"text"],
    ["font-weight-pump","字重踩点","typography","type-rhythm-sync","type",2.4,"text"],
    ["error-retype","退格改口","typography","typewriter-moves","type",2.8,"text items1"],
    ["crane-rise-reveal","拉升揭示","opening","crane-rise-reveal","cut",2.4,"media"],
    ["crash-zoom-punch","急推回弹","camera","crash-zoom-punch","cut",1.8,"media"],
    ["jump-cut-punch-in","三级跳切","rhythm","rhythm-interrupt-moves","cut",2,"media"],
    ["sakuga-timing-shift","抽帧变速","rhythm","sakuga-timing-shift","cut",2,"media"],
    ["freeze-annotate","定格圈注","rhythm","speed-ramp-freeze","cut",2.6,"media text"],
    ["paparazzi-flash","连闪定格","rhythm","beat-cut-moves","cut",2.2,"media"],
    ["bottom-push-stack-wipe","整屏上推","transition","bottom-push-stack-wipe","cut",1.8,"pair"],
    ["circle-match-iris","圆心光圈","transition","circle-match-iris","cut",2,"pair"],
    ["barn-door-split","对开门","transition","page-turn-transitions","cut",1.8,"pair"],
    ["flash-cut","闪白切换","transition","shot-transitions","cut",1.6,"pair"],
    ["brand-frame-snap","画框换色","effects","brand-frame-snap","light",2,"pair"],
    ["reticle-lock-on","四角锁定","effects","fui-hud-moves","light",2,"media"],
    ["glow-orb-ambient","流动光场","effects","glow-flyline-moves","light",2.6,"media"],
    ["attention-bounce","图标弹跳","effects","icon-performance-moves","light",2.4,"media"],
    ["anime-impact","反色冲击","effects","impact-feedback","light",1.8,"media"],
    ["spotlight-sweep","聚光扫字","effects","light-play-moves","light",2.6,"text"],
    ["sheen-sweep","镜面扫光","effects","light-play-moves","light",2,"media"],
    ["misregistration-hit","套印错位","effects","riso-print-hits","light",2,"text"],
    ["scan-bracket-sweep","扫描取景","effects","scan-bracket-sweep","light",2.8,"media"],
    ["corner-spotlight-reveal","角落显影","effects","spotlight-sweep-moves","light",2,"media"],
    ["before-after-slider-scrub","对比拉杆","data","before-after-slider-scrub","ui",2.8,"pair"],
    ["chip-grid-single-select-blackout","单选反转","interaction","chip-grid-single-select-blackout","ui",2.4,"items5"],
    ["contact-shadow-lift","悬浮投影","ui-entrance","element-body-moves","ui",2,"media"],
    ["tape-scroll-fixed-pointer","刻度急停","data","gauge-readout-moves","ui",2.6,"number"],
    ["hashtag-to-pill-materialize","话题成签","interaction","hashtag-to-pill-materialize","ui",2.4,"text"],
    ["list-reveal","列表错峰","ui-entrance","list-reveal","ui",2.6,"items6"],
    ["radial-wave","点阵回波","ui-entrance","radial-wave","ui",2.6,""],
    ["changelog-scroll-brake","滚动急停","data","scroll-brake-moves","ui",2.8,"items6"],
    ["value-stagger-gradient","渐变柱列","ui-entrance","value-stagger-gradient","ui",2.6,""],
]
from components import medium, reel3
CATEGORIES={"opening":"开场与品牌","camera":"摄影机运动","transition":"转场","typography":"动态字体","ui-entrance":"UI 入场","interaction":"交互演示","data":"数据可视化","effects":"光效与强调","rhythm":"节奏设计","outro":"片尾"}
_ROWS.extend(medium.ROWS)
_ROWS.extend(reel3.ROWS)
GROUPS = ("type","cut","light","ui")+medium.GROUPS+reel3.GROUPS
SHOTS = {slug:dict(id=slug,number=i,label=label,category=cat,card=card,group=group,
                   category_name=CATEGORIES[cat],seconds=seconds,inputs=req.split(),status="local-interpretation")
         for i,(slug,label,cat,card,group,seconds,req) in enumerate(_ROWS,1)}
SAMPLES = {
    "blur-slide": "打开 新视野", "brace-expand": "无限可能",
    "glitch-cycle": ["读取信号","解析波形","校准频率","连接完成"],
    "gradient-word-sweep": "灵感通电", "marker-underline-title": "抓住这一刻",
    "paper-title-card": "留一点 空白", "pill-slot-cycle": ["让画面","流动","呼吸","发光"],
    "title-demote-to-label": "声音地图", "split-text-stagger": "逐帧展开",
    "font-weight-pump": "重音节拍", "error-retype": ["重新想象","简单重复"],
    "freeze-annotate": "旋转中心", "spotlight-sweep": "光落在这里", "misregistration-hit": "独立印刷",
    "chip-grid-single-select-blackout": ["切分","聚焦","调色","节奏","预览"],
    "hashtag-to-pill-materialize": "灵感采样",
    "list-reveal": ["选择素材","标记切点","分配节奏","设计标题","检视声音","导出预览"],
    "changelog-scroll-brake": ["草图","构图","光影","声音","校色","最终合成"],
}


SAMPLES.update(medium.COPY)
SAMPLES.update(reel3.COPY)


def catalog(query="", group=None, category=None):
    if category:
        matches=[k for k,v in CATEGORIES.items() if category in (k,v)]
        need(matches,"未知镜头分类")
        category=matches[0]
    def match(s):
        if query.isdecimal():
            return len(query)<=3 and int(query)==s["number"]
        return query.casefold() in " ".join([s["id"],s["label"],s["card"],s["category"],
                                             s["category_name"]]).casefold()
    return [s.copy() for s in SHOTS.values() if (not category or s["category"]==category)
            and (not group or s["group"]==group) and match(s)]


def categories(rows=None):
    rows=catalog() if rows is None else rows
    return [dict(id=k,name=v,count=len(ids),numbers=ids) for k,v in CATEGORIES.items()
            if (ids:=[s["number"] for s in rows if s["category"]==k])]


def renderer_key(slug):
    group=SHOTS[slug]["group"]
    files=["shotlib.py","shotpaint.py","shot_"+group+".py"]
    if group in medium.GROUPS:files.extend(["medium.py","stage.py"])
    if group in reel3.GROUPS:files.extend(["reel3.py","stage.py","spatial.py"])
    return p.key([p.digest(Path(__file__).with_name(f)) for f in files])


def lookup(name):
    need(isinstance(name,str),"需要镜头编号或名称")
    if name.isdecimal() and len(name)<=3:name=str(int(name)).zfill(2)
    hits = [s for s in SHOTS.values() if name in (s["id"],s["label"],f'{s["number"]:02d}')]
    if not hits:
        hits = [s for s in SHOTS.values() if name == s["card"]]
    need(len(hits)==1, "镜头不存在或卡名对应多个效果，请指定唯一效果名")
    return hits[0]


def _copy(v, limit):
    need(isinstance(v,str) and v.isprintable() and v.strip() and len(v)<=limit,
         f"需要 1–{limit} 个可见字符；不能静默截断")


def _parameters(s, L):
    req=s["inputs"]
    if "text" in req:
        _copy(L.get("text"), 12 if "items3" in req else 24)
    else:
        need("text" not in L,"该镜头不接收主标题")
    count=next((int(t[5:]) for t in req if t.startswith("items")),0)
    texts=L.get("items",[])
    need(isinstance(texts,list) and len(texts)==count,f'该镜头要求 {count} 项文案')
    for item in texts:_copy(item, 9 if count in (3,5) else 18)
    if "number" in req:
        need(type(L.get("value")) is int and 1<=L["value"]<=9999,"刻度必须提供核实的 1–9999 整数")
    else:need("value" not in L,"该镜头不接受数值")
    if "selected" in L:
        need(count==5 and type(L["selected"]) is int and 0<=L["selected"]<5,"单选索引仅限 0–4")
    anchor=L.get("anchor",[.5,.5])
    need(isinstance(anchor,list) and len(anchor)==2 and
         all(type(x) in (float,int) and 0<=x<=1 for x in anchor),"焦点比例越界")


def _freeze(media,n,fps):
    # Pause on a real source frame and resume with the following frame.
    a,b=round(n*.32),round(n*.63)
    t=media.get("start",0)+a/fps
    return [dict(media,at=[0,a]),dict(media,at=[a,b],still=t),
            dict(media,at=[b,n],start=t+1/fps)]


def validate_shot(seg, canvas, assets):
    n=seg["frames"]; fps=canvas[2]
    layers=seg["layers"]
    need(not seg.get("protect") and not seg.get("avoid") and not seg.get("locks"),
         "镜头包装不能覆盖保护区、锁定段或关键操作区")
    need(n>=fps and layers[-1]["kind"]=="shot" and all(l["kind"]=="media" for l in layers[:-1]),
         "参数镜头至少一秒，只能放在连续媒体之上")
    L=layers[-1]
    need(set(L)<={"kind","shot","name","text","items","value","selected","anchor","demo","src","start"},
         "未知镜头参数，不能更改局部时钟或引入插件")
    spec=lookup(L["shot"])
    need(L["shot"]==spec["id"],"工程使用唯一效果名")
    _parameters(spec,L)
    if "demo" in L:
        need(L["demo"] is True and len(layers)==1 and "src" not in L and not seg.get("sound"),
             "演示镜头不得冒充实录")
        return
    req=spec["inputs"]
    pair="pair" in req
    need(("src" in L)==pair and ("start" not in L or pair),"双源镜头需要对应的第二份素材")
    media=layers[:-1]
    need(bool(media)==(pair or "media" in req),"缺失或多余画面，不能用示例素材补位")
    if pair:
        need(assets[media[0]["src"]]["sha256"]!=assets[L["src"]]["sha256"],"双源须两份不同素材")
    if spec["id"]=="freeze-annotate":
        need(media and not seg.get("sound") and not seg.get("markers"),"定格镜头仅限独立画面，禁止错移原声或锚点")
        first={k:v for k,v in media[0].items() if k!="at"}
        need(first.get("speed",1)==1 and "still" not in first and media==_freeze(first,n,fps),
             "定格源时钟须按原速衔接")
    elif media:
        need(len(media)==1 and media[0].get("at",[0,n])==[0,n],"源画面须完整覆盖镜头")


def segment(name, *, fps=30, sid=None, seconds=None, media=(), starts=(), text=None, items=(),
            anchor=None, selected=None, value=None, demo=False):
    """Use bound local asset IDs. No hidden data, implicit filenames or audio edits."""
    spec=lookup(name)
    key=spec["id"]
    sid=p.ident(sid or key)
    seconds=spec["seconds"] if seconds is None else seconds
    need(type(seconds) in (float,int) and 1<=seconds<=30 and fps in (24,25,30),"镜头时长限 1–30 秒")
    n=round(seconds*fps)
    L=dict(kind="shot",shot=key,name="shot_"+sid)
    req=spec["inputs"]
    if demo:
        need(not media and not starts and all(v is None for v in (text,anchor,selected,value)) and not items,
             "样片不能混用真实输入")
        L["demo"]=True
        sample=SAMPLES.get(key,[])
        parts=[sample] if isinstance(sample,str) else list(sample)
        if "text" in req:text=parts.pop(0)
        items=parts
        if "number" in req:value=88 if spec["group"] in medium.GROUPS else 128
    for k,v in dict(text=text,anchor=anchor,selected=selected,value=value).items():
        if v is not None:L[k]=v
    if items:L["items"]=list(items)
    _parameters(spec,L)
    count=0 if demo else 2 if "pair" in req else int("media" in req)
    need(len(media)==count and (not starts or len(starts)==count),f"需要 {count} 份本地画面及对应入点")
    starts=starts or [0.]*count
    need(all(math.isfinite(t) and t>=0 for t in starts),"入点须为非负秒数")
    layers=[]
    if media:
        src=dict(kind="media",src=p.ident(media[0]),start=starts[0],fit="contain")
        layers=_freeze(src,n,fps) if key=="freeze-annotate" else [src]
    if count==2:L.update(src=p.ident(media[1]),start=starts[1])
    return dict(id=sid,label=f'{spec["number"]:02d} · {spec["label"]}',frames=n,
                bg="#0b101c",layers=layers+[L],sound=[],captions=[],markers=[])


def build(a):
    from director import project_folder
    folder=project_folder(a.project)
    need(folder.resolve()==folder and not folder.exists() and not os.path.isreserved(folder.name),
         "需全新项目 ID，不覆盖工作稿")
    assets={}
    if a.demo:
        need(not any([a.shot,a.media,a.start,a.text is not None,a.item,a.value is not None,
                      a.selected is not None,a.anchor,a.seconds is not None,a.approved_sources]),"演示不能带生产参数")
        # Reel selection only affects playback; the catalogue always spans all releases.
        need(sum(bool(v) for v in (a.reel,a.group,a.category))<=1,"演示只选合集、分组或镜头分类之一")
        chosen=catalog(group=a.group,category=a.category)
        if not (a.group or a.category):
            groups={1:GROUPS[:4],2:medium.GROUPS,3:reel3.GROUPS}
            chosen=[s for s in chosen if s["group"] in groups[a.reel or 1]]
        need(chosen,"没有可演示的镜头")
        clips=[segment(s["id"],fps=a.fps,demo=True) for s in chosen]
    else:
        need(a.shot and not a.group and not a.reel and not a.category and bool(a.media)==a.approved_sources,"单镜头需指定效果；有素材须核准本次使用")
        for idx,item in enumerate(a.media):
            from studio import RESERVED
            path=p.local(Path.cwd(),item)
            need(not any(part.casefold() in RESERVED for part in path.parts),
                 "参考、草稿或未确认目录不能作为镜头源")
            need(path.suffix.lower() in p.motion.IMAGES|p.motion.VIDEO,"只接收本地画面")
            assets["m"+str(idx)]=dict(path=path.as_posix(),role="source",confirmed=True)
        clips=[segment(a.shot,fps=a.fps,media=list(assets),starts=a.start,seconds=a.seconds,
                       text=a.text,items=a.item,selected=a.selected,anchor=a.anchor,value=a.value)]
    canvas=[1080,1920] if a.portrait else [1920,1080]
    proj=dict(schema=1,title="镜头库 · 动作样本" if a.demo else clips[0]["label"],type="intro",
              canvas=[*canvas,a.fps],accent="#bcfa67",assets=assets,audio=None,segments=clips,
              shot_demo=a.demo,visual_only=True)
    folder.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        stage=Path(temp)/"draft"
        stage.mkdir()
        p.save(stage/"project.json",proj)
        p.bind(stage,proj)
        rows,_,_,n=p.plan(stage,proj)
        need(p.read(stage/"project.json")==proj and not folder.exists(),"预检冲突")
        stage.rename(folder)
    return dict(project=a.project,demo=a.demo,visual_only=True,rendered=False,frames=n,
                shots=[dict(id=r["seg"]["id"],start=r["offset"]/a.fps,frames=r["seg"]["frames"]) for r in rows])


def cli(argv):
    ap=argparse.ArgumentParser(prog="director.cmd skill shots",allow_abbrev=False)
    ap.add_argument("--query",default="")
    ap.add_argument("--group",choices=GROUPS)
    ap.add_argument("--category",help="用途类别，中文名称或原始 ID")
    ap.add_argument("--reel",type=int,choices=(1,2,3),help="仅选演示合辑，不影响镜头分类")
    ap.add_argument("--project",type=p.ident)
    ap.add_argument("--demo",action="store_true")
    ap.add_argument("--shot")
    ap.add_argument("--media",action="append",default=[])
    ap.add_argument("--start",action="append",type=float,default=[])
    ap.add_argument("--text")
    ap.add_argument("--item",action="append",default=[])
    ap.add_argument("--selected",type=int)
    ap.add_argument("--anchor",nargs=2,type=float)
    ap.add_argument("--seconds",type=float)
    ap.add_argument("--value",type=int)
    ap.add_argument("--approved-sources",action="store_true")
    ap.add_argument("--fps",choices=[24,25,30],type=int,default=30)
    ap.add_argument("--portrait",action="store_true")
    args=ap.parse_args(argv)
    if args.project:
        need(not args.query,"建档与检索分开")
        result=build(args)
    else:
        need(not any([args.demo,args.shot,args.media,args.start,args.text is not None,args.item,
                      args.selected is not None,args.anchor,args.value is not None,args.approved_sources,
                      args.seconds is not None,args.portrait,args.reel]),"建档需要新项目 ID")
        matches=catalog(args.query,args.group,args.category)
        result=dict(count=len(matches),categories=categories(matches),shots=matches)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return 0
