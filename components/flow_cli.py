"""Explicit routing. Only align can inspect a score; build never runs DTW."""
import argparse
import json
import tempfile
from pathlib import Path
from pipeline import ROOT,bind,digest,ident,key,local,media_info,need,plan,read,save

ROUTES={
    "title":"任意片型的轮廓粒子聚字，无音乐依赖",
    "tone":"仅做暖色暗角，净版移除；不加标题和声音",
    "trail":"任意片型的浅 S 引导线、边缘渐隐，无音乐依赖",
    "align":"仅提取跟奏事件；MIDI 对齐或导入校准表，不建片",
    "score":"只加跟奏谱带，需要已核对的同步 ID",
    "classical":"演奏组合：蓝金标题 + 右聚左隐谱带，保留原声",
}


def cache():
    folder=ROOT/"work"/"flow-cache"
    need(folder.resolve()==folder and not folder.is_symlink(),"缓存目录不能重定向")
    folder.mkdir(parents=True,exist_ok=True)
    return folder


def align(a,video,sha,info):
    from . import music_sync as sync
    path=local(Path.cwd(),a.midi or a.calibrated)
    need(info["audio"] and 0<=a.start and 1<=a.seconds<=299 and
         a.start+a.seconds<=info["audio"]+.001,"请明确 1–299 秒的有效演奏范围")
    source=dict(media=sha,start=a.start,seconds=a.seconds)
    method="midi" if a.midi else "calibrated"
    spec=dict(**source,method=method,score=digest(path),track=a.track,order=a.span,engine=digest(Path(sync.__file__)))
    token=key(spec)
    root=cache()
    dest=root/(token+".json")
    hit=dest.is_file()
    reused=False
    if hit:
        data=read(dest)
        need(key(data["spec"])==token and key(data["events"])==data["checksum"],"缓存校验失败")
    else:
        quality=None
        if a.midi:
            notes,track=sync.melody(path,a.track)
            notes=sync.play_order(notes,a.span)
            features=root/(key([source,spec["engine"]])+".features.json")
            reused=features.is_file()
            if reused:
                import numpy as np
                blob=read(features)
                need(key(blob["array"])==blob["checksum"],"音频特征缓存校验失败")
                matrix=np.asarray(blob["array"])
            else:
                matrix=sync.features(video,a.start,a.seconds)
                arr=matrix.tolist()
                save(features,dict(array=arr,checksum=key(arr)))
            events,quality=sync.follow(matrix,notes,track,a.start)
        else:
            need(a.track is None and not a.span,"校准表不接受 MIDI 轨号和反复区间")
            events=sync.calibrated(path)
        events=[e for e in events if a.start<=e[0]<a.start+a.seconds]
        need(events,"所选范围没有音符")
        data=dict(spec=spec,events=events,checksum=key(events),similarity=quality)
        save(dest,data)
    return dict(sync=token,events=len(data["events"]),cache_hit=hit,method=method,
                feature_hit=reused,similarity=data["similarity"],review_required=True)


def event_layer(token,sha,start,frames,fps):
    need(len(token)==64 and all(c in "0123456789abcdef" for c in token),"同步 ID 不合法")
    data=read(cache()/(token+".json"))
    spec=data["spec"]
    need(key(spec)==token and key(data["events"])==data["checksum"] and spec["media"]==sha,
         "同步表与视频不匹配，请重新核对源素材")
    need(spec["start"]<=start and start+frames/fps<=spec["start"]+spec["seconds"]+.001,
         "试剪超出同步区间")
    rows=data["events"]
    events=[]
    for j,(s,pitch) in enumerate(rows):
        t=(s-start)*fps
        if 0<=t<frames:
            hold=(rows[j+1][0]-s)*fps if j+1<len(rows) else fps*.5
            events.append([round(t,6),pitch,round(hold,6)])
    need(events,"试剪区间无演奏事件")
    return events


def build(a,video,sha,info):
    dest=ROOT/"projects"/ident(a.project)
    need(dest.resolve()==dest and not dest.exists(),"请使用新项目 ID，禁止覆盖或重定向")
    n,fps=a.frames,a.fps
    need(n>=2 and a.start>=0 and info["dims"] and a.start+n/fps<=info["duration"]+.001,
         "需要足够长的本地视频")
    w,h=(1080,1920) if info["dims"][1]>info["dims"][0] else (1920,1080)
    layers=[dict(kind="media",src="clip",start=a.start,box=[0,0,w,h])]
    if a.mode=="tone" or getattr(a,"warm",False):
        layers.append(dict(kind="printtone",box=[0,0,w,h]))
    appearance=dict(ink=a.ink,halo=a.halo,dust=a.dust,softness=.6)
    if a.mode in ("title","classical"):
        if getattr(a,"weight",None) is not None:
            from .typefaces import catalogue
            spec=catalogue().get(a.font)
            need(spec and spec["weights"][0]<=a.weight<=spec["weights"][1],"所选字体没有该字重")
            appearance["weight"]=a.weight
        end=min(n,round(7.5*fps)) if a.mode=="classical" else n
        layers.append(dict(kind="gather",name="headline",text=a.title,font=a.font,
                           box=[w//24,h//2,w*2//5,h//5],at=[0,end],fall=min(fps,end//3),**appearance))
        for label,top in (("composer",.43),("subtitle",.70)):
            text=getattr(a,label,None)
            if text:
                layers.append(dict(kind="gather",name=label,text=text,font=a.font,
                                   box=[w//24,int(h*top),w*2//5,int(h*.065)],
                                   at=[0,end],fall=min(fps,end//3),**appearance))
    if a.mode in ("score","classical"):
        need(info["audio"],"跟奏需要演奏原声")
        events=event_layer(a.sync,sha,a.start,n,fps)
        layers.append(dict(kind="scoreflow",name="melody",events=events,bend=a.bend,
                           binding=key([sha,float(a.start),n,fps,events]),
                           box=[0,h-h//4,w,h//4],rise=min(fps,n//4),fall=min(fps,n//4),**appearance))
    if a.mode=="trail":
        layers.append(dict(kind="trail",name="guide",bend=a.bend,box=[0,h*3//4,w,h//5],
                           ink=a.ink,halo=a.halo))
    p=dict(schema=1,type=a.type,title=getattr(a,"title",a.mode),accent=a.ink,canvas=[w,h,fps],
           assets={"clip":dict(path=str(video),sha256=sha,confirmed=True,role="source")},
           audio=dict(src="clip",start=a.start) if info["audio"] else None,
           flow=dict(route=a.mode,sync=getattr(a,"sync",None)),
           segments=[dict(id="main",frames=n,layers=layers)])
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder=Path(tmp)
        save(folder/"project.json",p)
        bind(folder,p)
        plan(folder,p)
        folder.rename(dest)
    return dict(project=dest.name,route=a.mode,frames=n,rendered=False,analysis_run=False)


def cli(argv):
    parser=argparse.ArgumentParser(prog="director.cmd flow",allow_abbrev=False)
    sub=parser.add_subparsers(dest="mode")
    for mode,help_text in ROUTES.items():
        p=sub.add_parser(mode,help=help_text,allow_abbrev=False)
        p.add_argument("--video",required=True)
        p.add_argument("--approved-sources",required=True,action="store_true")
        p.add_argument("--start",type=float,default=0.0)
        if mode=="align":
            g=p.add_mutually_exclusive_group(required=True)
            g.add_argument("--midi")
            g.add_argument("--calibrated")
            p.add_argument("--seconds",type=float,required=True)
            p.add_argument("--track",type=int)
            p.add_argument("--span",nargs=2,type=float,action="append",metavar=("FROM","TO"),
                           help="现场顺序，按拍指定左闭右开区间；可重复")
            continue
        p.add_argument("--project",required=True)
        p.add_argument("--frames",type=int,required=True)
        p.add_argument("--fps",type=int,choices=[24,25,30],default=24)
        p.add_argument("--type",choices=["intro","tutorial"],default="intro")
        p.add_argument("--ink",default="#dfbc81")
        p.add_argument("--halo",default="#3964a7")
        if mode not in ("trail","tone"):
            p.add_argument("--dust",type=float,default=.78)
        else:
            p.set_defaults(dust=0)
        if mode not in ("title","tone"):
            p.add_argument("--bend",type=float,default=.075)
        if mode in ("title","classical"):
            p.add_argument("--title",required=True)
            p.add_argument("--font",default="zcoolxiaowei")
            p.add_argument("--weight",type=int,help="真实字重，先用 fonts 核对")
            p.add_argument("--composer")
            p.add_argument("--subtitle")
        if mode=="classical":
            p.add_argument("--warm",action="store_true",help="只在获准时对底片做暖调暗角")
        if mode in ("score","classical"):
            p.add_argument("--sync",required=True)
            p.add_argument("--reviewed-sync",action="store_true",required=True)
    a=parser.parse_args(argv)
    if not a.mode:
        print(json.dumps(ROUTES,ensure_ascii=False))
        return
    path=local(Path.cwd(),a.video)
    result=(align if a.mode=="align" else build)(a,path,digest(path),media_info(path))
    print(json.dumps(result,ensure_ascii=False))
