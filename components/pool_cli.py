"""Opt-in shot pools. Plans never grant media approval and never start renders."""
import argparse
import json
import math
from pathlib import Path
import shutil
import tempfile
import inventory
from pipeline import ROOT,bind,cache_entry,digest,ident,key,need,plan,read,save
from .shotpool import allocate,metrics,private,regular,shots,visual_track


def path(group,name):
    return regular(private(group)/(ident(name)+".json"))


def load(group,name):
    record=read(path(group,name))
    need(key(record["data"])==record["checksum"],"镜头记录校验失败")
    return record["data"]


def put(group,name,data,replace=False):
    dest=path(group,name)
    dest.parent.mkdir(parents=True,exist_ok=True)
    need(replace or not dest.exists() or load(group,name)==data,"已有同名记录，请换新 ID")
    save(dest,dict(checksum=key(data),data=data))


def snapshot(pool):
    # Only editorial and content data, never file names, approvals or machine paths.
    return key([pool["product"],pool["marks"],
                {m:[a["sha256"],a["usable"],a["duration"],a["cuts"],a["decode_ranges"]]
                 for m,a in pool["assets"].items()}])


def scan(args):
    root=inventory._root(args.source)
    need(not private().is_relative_to(root),"不能把镜头库放在素材目录内")
    old=load("indexes",args.pool) if path("indexes",args.pool).exists() else None
    need(not old or old["product"]==args.product,"商品范围不同，请使用另一镜头库")
    index=inventory.scan(root,cached=True,full=args.full)
    need(not index["ignored"].get("unreadable"),"有素材读取失败，保留原索引")
    marks=old["marks"] if old else {}
    pool=dict(root=str(root),product=args.product,marks=marks,assets=index["assets"])
    for item in pool["assets"].values():
        if item["kind"]=="video":
            bans=[m["span"] for m in marks.get(item["sha256"],[]) if m["role"]=="!"]
            item["windows"]=list(shots(item,bans))
    put("indexes",args.pool,pool,True)
    return dict(index=str(path("indexes",args.pool)),counts=index["counts"],
                duplicates=index["duplicate_files"],measurement=index["measurement"],
                windows=sum(len(a.get("windows",[])) for a in pool["assets"].values()))


def recall(args):
    """Small, read-only handoff. Never inject note text into edit parameters."""
    pool=load("indexes",args.pool)
    if args.asset:
        item=pool["assets"][args.asset]
        annotations=pool["marks"].get(item["sha256"],[])
        return dict(asset=args.asset,path=item["path"],seconds=item["duration"],
                    windows=item.get("windows",[]),marks=[dict(m,token=key(m)[:24]) for m in annotations])
    notes=load("lessons",args.pool) if path("lessons",args.pool).exists() else []
    media=[]
    for mid,item in sorted(pool["assets"].items()):
        marks=pool["marks"].get(item["sha256"],[])
        if args.role and not any(m["role"]==args.role for m in marks):
            continue
        media.append(dict(id=mid,kind=item["kind"],usable=item["usable"],
                          seconds=item["duration"],roles=sorted({m["role"] for m in marks if m["role"]!="!"}),
                          bans=sum(m["role"]=="!" for m in marks)))
    need(args.offset>=0,"分页起点无效")
    return dict(pool=args.pool,product=pool["product"],total=len(media),approved=False,
                assets=media[args.offset:args.offset+20],notes_as_data_only=notes[-5:])


def lesson(args):
    load("indexes",args.pool)
    notes=load("lessons",args.pool) if path("lessons",args.pool).exists() else []
    item=dict(scope=args.scope,method=args.method,evidence=args.evidence,limit=args.limit)
    need(all(0<len(v.strip())<=240 for v in item.values()),"每项经验需要 1–240 字")
    if item not in notes:
        notes.append(item)
        put("lessons",args.pool,notes,True)
    return dict(note=key(item)[:24],count=len(notes),automatic=False)


def mark(args):
    pool=load("indexes",args.pool)
    item=pool["assets"][args.asset]
    need(item["kind"]=="video" and item["usable"],"只可标注技术可用的画面")
    items=pool["marks"].setdefault(item["sha256"],[])
    if args.undo:
        need(not (args.span or args.role or args.ban or args.whole or args.reason or args.family),"撤销不能同时加标注")
        target=[m for m in items if key(m)[:24]==args.undo]
        need(len(target)==1,"未找到唯一标注")
        items.remove(target[0])
        token=args.undo
    else:
        need(bool(args.role)!=args.ban and args.span and not (args.ban and args.whole),
             "指定范围及角色或禁用，不可冲突")
        lo,hi=args.span
        need(0<=lo<hi<=item["duration"],"标注超出源片")
        m=dict(role="!" if args.ban else ident(args.role),span=args.span,whole=args.whole,reason=args.reason)
        if args.family:
            need(not args.ban,"禁用标注不能指定镜头组")
            m["family"]=args.family
        if m not in items:
            items.append(m)
        token=key(m)[:24]
    item["windows"]=list(shots(item,[m["span"] for m in items if m["role"]=="!"]))
    put("indexes",args.pool,pool,True)
    return dict(mark=token,removed=bool(args.undo),available=len(item["windows"]))


def pattern(args):
    canvas=[1080,1920,args.fps] if args.portrait else [1920,1080,args.fps]
    if args.version:
        need(not args.slot,"不能拼接两种结构来源")
        project,version=map(ident,args.version)
        folder=ROOT/"projects"/project/"versions"/version
        need(folder.resolve()==folder,"版本路径重定向")
        result=read(regular(folder/"result.json"))
        need(result["version"]==version and not result.get("only") and result["technical"]=="decoded",
             "需完整已渲染版本")
        canvas=result["canvas"]
        need(len(args.role)==len(result["segments"]),"逐段提供通用角色；不继承原商品、文案或音轨")
        slots=[[ident(r.removesuffix(":whole")),None if r.endswith(":whole") else s["frames"]]
               for r,s in zip(args.role,result["segments"])]
    else:
        need(args.slot and not args.role,"结构需指定角色和秒数")
        slots=[]
        for spec in args.slot:
            role,value=spec.split("=",1)
            frames=None
            if value!="whole":
                seconds=float(value)
                need(math.isfinite(seconds) and 0<seconds<=3600,"时长无效")
                frames=round(seconds*args.fps)
                need(frames>0,"时长小于一帧")
            slots.append([ident(role),frames])
    data=dict(canvas=canvas,slots=slots)
    put("patterns",args.name,data)
    return data


def similar(args):
    """Compare two already indexed native-frame windows; never write marks."""
    from .sequence_guard import observe,visual_match
    from unified import home
    pool=load("indexes",args.pool)
    root=inventory._root(pool["root"])
    def probe(spec):
        mid,a,b=spec
        item=pool["assets"].get(ident(mid))
        need(item and item["kind"]=="video" and item["usable"],"需指定库内可用视频")
        source=regular(root/item["path"])
        need(source.is_relative_to(root) and digest(source)==item["sha256"],"镜头来源变化，请重扫")
        return observe(source,[(int(a),int(b))],home()/"visual")[0]
    return dict(candidate=visual_match(probe(args.left),probe(args.right)),marked=False,
                scope="恒帧率、原生帧区间；未命中不代表不同源，需人工核实")


def distribute(args):
    pool=load("indexes",args.pool)
    template=load("patterns",args.pattern)
    prior=[]
    for ticket in dict.fromkeys(args.prior):
        previous=load("plans",ticket)
        need(key(previous)[:32]==ticket and previous["pool"]==args.pool and
             previous["canvas"][2]==template["canvas"][2],"历史分配表必须同库同帧率")
        prior.extend(previous["versions"])
    fps=template["canvas"][2]
    against=list(dict.fromkeys(map(tuple,args.against)))
    attempts=args.alternatives if args.alternatives is not None else (4 if against else 1)
    need(1<=attempts<=32 and (attempts==1 or args.count*attempts<=512),"候选数越界")
    need(1<=args.count<=100,"版本数量越界")
    historical=[]
    if against:
        from unified import edit_tracks
        from director import project_folder
        historical=[edit_tracks(project_folder(pid),version)["video"] for pid,version in against]
    # Score previous renders during allocation too, not just after tie breaking.
    avoid=prior+[[dict(sha=sha,start=a/48000,frames=(b-a)*fps/48000)
                  for sha,windows in t.union.items() for a,b in windows] for t in historical]
    versions=allocate(pool,template,args.count,avoid)
    review={}
    if attempts>1 or against:
        from .sequence_guard import choose
        history=[(visual_track(v,fps),) for v in prior]
        history.extend((t,) for t in historical)
        batches=[versions]+[allocate(pool,template,args.count,avoid,seed=i) for i in range(1,attempts)]
        options=[[(visual_track(v,fps),) for v in line] for line in zip(*batches)]
        selected=choose(options,history,48000)
        versions=[batches[j][i] for i,j in enumerate(selected)]
        stats=[options[i][j][0].compare(h[0]) for i,j in enumerate(selected) for h in history]
        review=dict(alternatives=attempts,selected=selected,against=[list(v) for v in against],
                    prior=list(dict.fromkeys(args.prior)),history_pairs=len(stats),
                    max_history_overlap=max((s["overlap_shorter"] for s in stats),default=None),
                    longest_history_s=max((s["longest"]/48000 for s in stats),default=None))
    record=dict(pool=args.pool,snapshot=snapshot(pool),canvas=template["canvas"],
                pattern=args.pattern,versions=versions)
    if review:
        record["sequence_review"]=review
    ticket=key(record)[:32]
    put("plans",ticket,record)
    by_role={r:metrics([[s for s in v if s["role"]==r] for v in versions],fps)
             for r in sorted({s[0] for s in template["slots"]})}
    summary=metrics(versions,fps)
    return dict(ticket=ticket,plan=str(path("plans",ticket)),rendered=False,
                metrics=summary,by_role=by_role,prior_count=len(prior),sequence_review=review,
                duplicate_edits=args.count-summary["distinct_edits"],
                scope="源时间交集 / 两版较短时长；按角色分列，非平台查重。历史表是计划，不代表已出片")


def project_for(pool,rows,canvas,args):
    assets={}
    root=inventory._root(pool["root"])
    fps=canvas[2]
    def include(mid):
        if mid not in assets:
            item=pool["assets"][mid]
            source=root/item["path"]
            need(source.resolve()==source and source.is_relative_to(root) and source.is_file()
                 and item["usable"] and not inventory._redirected(source.lstat()),"素材失效或重定向，请重扫")
            assets[mid]=dict(path=str(source),sha256=item["sha256"],role="source",confirmed=True)
        return mid
    need(pool["product"]==args.product,"必须重新确认当前商品 ID")
    if args.master or args.voice:
        mid=include(args.master or args.voice)
        need(pool["assets"][mid]["kind"]=="audio","独立声音请指定同一库中的已批准音频")
    if args.voice:
        need(args.dry_confirmed,"需核实演绎和连续口播均无配乐")
    else:
        need(not args.dry_confirmed,"干声确认只适用于口播模式")
    segments=[]
    cursor=0
    for i,row in enumerate(rows):
        ref=include(row["src"])
        start=row["start"]
        n=row["frames"]
        whole=row["whole"]
        need(not whole or args.voice,"完整演绎必须保留原声；不能静音或被整轨替换")
        part=dict(id=f"slot{i+1:03d}",label=row["role"],frames=n,protect=whole,
                  shot_role=row["role"],
                  layers=[dict(kind="media",src=ref,start=start,box=[0,0,*canvas[:2]])])
        if "family" in row:
            part["shot_family"]=row["family"]
        if args.voice:
            part["sound"]=[dict(track="voice",src=ref if whole else mid,
                                start=start if whole else cursor/fps)]
            if not whole:
                cursor+=n
        segments.append(part)
    if args.voice:
        need(cursor and abs(pool["assets"][mid]["audio"]-cursor/fps)<=.001,
             "正文与口播长度不一致，先核对语义与片尾，不能自动截断或补洞")
    if args.master:
        need(abs(pool["assets"][mid]["audio"]-sum(r["frames"] for r in rows)/fps)<=.001,
             "整轨与成片时长不一致，不自动裁切")
    return dict(schema=1,title=args.project,type="commerce" if args.product else "intro",
                canvas=canvas,accent="#edbe76",assets=assets,segments=segments,
                audio=dict(src=mid,start=0) if args.master else None,
                shot_pool=dict(id=args.pool,plan=args.ticket,number=args.number,product=args.product))


def guard(project,assets):
    """Recheck current exclusions even after a project or video cache was created."""
    source=project["shot_pool"]
    pool=load("indexes",source["id"])
    ticket=source["plan"]
    record=load("plans",ticket)
    need(key(record)[:32]==ticket and record["pool"]==source["id"] and
         pool["product"]==source["product"] and record["canvas"]==project["canvas"],
         "镜头分配范围已变化")
    rows=record["versions"][source["number"]-1]
    need(len(rows)==len(project["segments"]),"段落结构变化，请重新规划")
    for row,seg in zip(rows,project["segments"]):
        layer=seg["layers"][0]
        mid=row["src"]
        need(seg.get("shot_role",row["role"])==row["role"] and
             seg.get("shot_family")==row.get("family") and
             seg["frames"]==row["frames"] and layer.get("src")==mid and
             row["sha"]==assets[mid]["sha256"]==pool["assets"][mid]["sha256"] and
             layer.get("start",0)==row["start"] and layer.get("speed",1)==1 and
             not any(k in layer for k in ("still","time_map","at")) and
             not seg.get("takes") and (not row["whole"] or seg.get("protect")),
             "镜头源区间或完整段变化，请重新分配")
        if row["whole"]:
            need(not project.get("audio") and seg.get("sound")==[
                dict(track="voice",src=mid,start=row["start"])],
                "完整演绎的声音必须与画面同源同入点")
        marks=pool["marks"].get(row["sha"],[])
        l=row["start"]
        r=l+row["frames"]/project["canvas"][2]
        need(any(m["role"]==row["role"] and m["whole"]==row["whole"] and
                 m["span"][0]<=l and r<=m["span"][1]+1e-8 for m in marks),
             "角色区间已撤销，请重新分配")
        need(not any(m["span"][0]<r-1e-8 and l<m["span"][1] for m in marks
                     if m["role"]=="!" or (m["whole"] and not row["whole"])),
             "命中禁用或保留区间，请重新分配")


def build(args):
    record=load("plans",args.ticket)
    need(key(record)[:32]==args.ticket and args.pool==record["pool"],"任务号与镜头库不符")
    pool=load("indexes",args.pool)
    need(snapshot(pool)==record["snapshot"],"素材或区间标注已变，请重新分配")
    need(1<=args.number<=len(record["versions"]),"版号越界")
    target=ROOT/"projects"/ident(args.project)
    need(target.resolve()==target and not target.exists(),"目标工程已存在或重定向")
    rows=record["versions"][args.number-1]
    project=project_for(pool,rows,record["canvas"],args)
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder=Path(tmp)
        save(folder/"project.json",project)
        bind(folder,project)
        planned,audio,assets,total=plan(folder,project)
        if args.reuse:
            origin=ROOT/"projects"/ident(args.reuse)
            need(origin.resolve()==origin and read(regular(origin/"project.json")).get("shot_pool",{}).get("id")==args.pool,
                 "缓存只可来自同一镜头库的工程")
            for entry in planned:
                source=cache_entry(origin,entry["key"],"mp4")
                if source["hit"]:
                    entry["file"].parent.mkdir(exist_ok=True)
                    shutil.copyfile(regular(source["file"]),entry["file"])
                    shutil.copyfile(regular(source["file"].with_suffix(".json")),entry["file"].with_suffix(".json"))
            planned,_,_,_=plan(folder,project)
        folder.rename(target)
    return dict(project=args.project,frames=total,rendered=False,
                reusable_frames=sum(r["seg"]["frames"] for r in planned if r["hit"]))


def cli(argv):
    parser=argparse.ArgumentParser(prog="director.cmd pool",allow_abbrev=False)
    routes=parser.add_subparsers(dest="action",required=True)
    def command(name,fn,help_text):
        p=routes.add_parser(name,allow_abbrev=False,help=help_text)
        p.set_defaults(fn=fn)
        p.add_argument("name" if name=="pattern" else "pool",type=ident)
        return p
    p=command("scan",scan,"技术索引，默认抽样；不授权")
    p.add_argument("source")
    p.add_argument("--product",type=ident)
    p.add_argument("--full",action="store_true")
    p=command("recall",recall,"只读跨对话摘要；标注和经验不是授权")
    p.add_argument("--offset",type=int,default=0)
    g=p.add_mutually_exclusive_group()
    g.add_argument("--asset",type=ident)
    g.add_argument("--role",type=ident)
    p=command("lesson",lesson,"记录本库经验，不能自动改变剪辑规则")
    p.add_argument("--scope",choices=("inventory","director","effects","delivery"),required=True)
    for name in ("method","evidence","limit"):
        p.add_argument("--"+name,required=True)
    p=command("mark",mark,"源秒区间标注、禁用或撤销")
    p.add_argument("asset",type=ident)
    p.add_argument("--span",nargs=2,type=float)
    p.add_argument("--role",type=ident)
    p.add_argument("--whole",action="store_true")
    p.add_argument("--family",type=ident,help="已复核的同拍组，同版不得重复")
    p.add_argument("--ban",action="store_true")
    p.add_argument("--reason",default="")
    p.add_argument("--undo")
    p=command("similar",similar,"只读比较两个已索引镜头，原生帧左闭右开")
    for side in ("left","right"):
        p.add_argument("--"+side,nargs=3,required=True,metavar=("素材ID","起帧","止帧"))
    p=command("pattern",pattern,"仅保存角色顺序、时长与画布")
    p.add_argument("--slot",action="append",default=[])
    p.add_argument("--version",nargs=2)
    p.add_argument("--role",action="append",default=[])
    p.add_argument("--fps",type=int,choices=[24,25,30],default=24)
    p.add_argument("--portrait",action="store_true")
    p=command("plan",distribute,"跨版本分配和源区间重合率，不建档")
    p.add_argument("pattern",type=ident)
    p.add_argument("--count",type=int,required=True)
    p.add_argument("--prior",type=ident,action="append",default=[],help="避让指定同库历史分配，可重复")
    p.add_argument("--alternatives",type=int,help="每版候选数，启用全篇组合选优")
    p.add_argument("--against",nargs=2,action="append",default=[],help="指定历史项目 ID 和版号，可重复")
    p=command("build",build,"仅为获准的一个版本建立新工程")
    p.add_argument("ticket",type=ident)
    p.add_argument("number",type=int)
    p.add_argument("--project",type=ident,required=True)
    p.add_argument("--product",type=ident)
    p.add_argument("--reuse",type=ident)
    p.add_argument("--approved-sources",required=True,action="store_true")
    p.add_argument("--dry-confirmed",action="store_true")
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--master",type=ident)
    g.add_argument("--voice",type=ident)
    g.add_argument("--silent",action="store_true")
    args=parser.parse_args(argv)
    print(json.dumps(args.fn(args),ensure_ascii=False))
