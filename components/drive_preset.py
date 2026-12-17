"""Create new data- or signal-driven drafts without touching the input project."""
import argparse
import json
from pathlib import Path
import tempfile

from PIL import Image
import pipeline as p
from components import charts


def chart_project(stage,a):
    if a.compare:
        data=charts.comparison(a.compare[0],a.compare[1:])
        p.need(not a.unit and not a.note,"同口径计时使用固定单位和说明")
        unit,note="秒","本机同段两次重绘  /  单次记录，不代表平均性能"
    else:
        data=charts.from_csv(a.csv)
        unit,note=a.unit,a.note
    canvas=[1080,1920,24] if a.portrait else [1920,1080,24]
    w,h=canvas[:2]
    Image.new("RGB",(16,16),"#0b3034").save(stage/"paper.png")
    layer=dict(kind="chart",name="data",data=data,style=a.style,title=a.title,unit=unit,note=note,
               digits=a.digits,box=[48,48,w-96,h-96])
    seg=dict(id="data",frames=120,label=a.title,layers=[dict(kind="media",src="paper"),layer],
             scene=dict(nodes=dict(data=dict(scale=[[0,.94,"smooth"],[20,1]]))))
    return dict(schema=1,type="intro",title=a.title,canvas=canvas,accent="#078673",segments=[seg],
                assets=dict(paper=dict(path="paper.png",role="source",confirmed=True)),audio=None,visual_only=True)


def ramp(text):
    try:
        return [[int(i),int(k)] for i,k in (pair.split(":") for pair in text.split(","))]
    except ValueError as err:
        raise argparse.ArgumentTypeError("变速格式：输出帧:源偏移帧,输出帧:源偏移帧") from err


def signal_project(stage,a):
    from components import drivers
    demo=a.action=="demo"
    if demo:
        from components import drive_fixture as fx
        fx.artwork(stage)
        fx.music(stage)
        a.video,a.music,a.frames,a.roi,a.ramp="disc.mp4","rhythm.wav",fx.N,[142,185,164,164],fx.RAMP
    react=bool(a.music or (not demo and a.react))
    p.need(2<=a.frames<=4096 and (a.roi or react or a.ramp),"请选择跟踪框、声音驱动或时间映射")
    def source(path):
        return dict(path=path if demo else str(p.local(Path.cwd(),path)),role="source",confirmed=True)
    sources=dict(video=source(a.video))
    if a.music:
        sources["music"]=source(a.music)
    p.bind(stage,dict(assets=sources))
    assets=p.get_assets(stage,dict(assets=sources))
    video=assets["video"]
    p.need(video["dims"] and video["duration"],"需要本地视频作为底片")
    p.need(not (video["audio"] and (a.music or a.ramp)),"已有原声：不能自动覆盖、丢弃或错位")
    audio=dict(src="music") if a.music else (dict(src="video") if video["audio"] else None)
    p.need(not react or audio,"无可供驱动的声音")
    sw,sh=video["dims"]
    rate=fx.FPS if demo else a.fps
    canvas=[1920,1080,rate] if sw>=sh else [1080,1920,rate]
    w,h,fps=canvas
    base=dict(kind="media",src="video",fit="contain")
    if a.ramp is not None:
        base["time_map"]=a.ramp
    nodes={}
    seg=dict(id="sync",frames=a.frames,label="循声" if demo else "素材联动",layers=[base])
    if a.roi:
        x,y,r,b=a.roi
        scale=min(w/sw,h/sh)
        box=[round((w-sw*scale)/2+x*scale),round((h-sh*scale)/2+y*scale),round(r*scale),round(b*scale)]
        seg["layers"].append(dict(kind="focus",box=box,name="lock"))
        nodes["lock"]=dict(x=dict(bind="dx"),y=dict(bind="dy"),scale=dict(bind="extent"))
    if react:
        # A decorative group is optional; all five channels remain available to any scene property.
        if a.roi:
            nodes["lock"]["effects"]=[dict(kind="glow",color="accent",radius=12,
                                          amount=dict(bind="onset",mul=2))]
        for j,band in enumerate(("bass","mid","air")):
            for k in range(8):
                name=band+str(k)
                left=324+576*j+32*k if demo else round(w*(.07+.3*j+.033*k))
                bottom=997 if demo else h-90
                bw=21 if demo else round(w*.023)
                bar=dict(kind="vector",name=name,box=[left,bottom-100,bw,100],viewBox=[0,0,bw,100],
                         d=f"M0 0 L{bw} 0 L{bw} 100 L0 100 Z",fill=["#174cbd","#ed4921","#15806e"][j])
                seg["layers"].append(bar)
                nodes[name]=dict(pivot=[left,bottom],sy=dict(bind=band,add=.075,mul=.32+.16*min(k,7-k)))
        nodes["bass0"]["opacity"]=dict(bind="level",add=.55,mul=.45)
    p.validate(seg,canvas,assets)
    if nodes:
        seg["scene"]=dict(nodes=nodes)
        drivers.bake(seg,canvas,assets,audio,roi=a.roi,sound=react)
    return dict(schema=1,type="intro",title=seg["label"],canvas=canvas,accent="#174cbd",
                segments=[seg],assets=sources,audio=audio,visual_only=not audio)


def build(a):
    from director import project_folder
    folder=project_folder(a.project)
    p.need(not folder.exists(),"只建立新工程，不覆盖已有项目")
    folder.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        stage=Path(temp)/"draft"
        stage.mkdir()
        proj=chart_project(stage,a) if a.action=="chart" else signal_project(stage,a)
        p.save(stage/"project.json",proj)
        p.bind(stage,proj)
        p.plan(stage,proj)
        p.plan(stage,proj,clean=True)
        p.need(not folder.exists() and p.read(stage/"project.json")==proj,"新建工程冲突")
        stage.rename(folder)
    seg=proj["segments"][0]
    return dict(project=a.project,segment=seg["id"],frames=seg["frames"],canvas=proj["canvas"],
                controls=list(seg.get("scene",{}).get("controls",{})),rendered=False,visual_only=not proj.get("audio"))


def cli(argv):
    ap=argparse.ArgumentParser(prog="director.cmd skill drive",allow_abbrev=False)
    sub=ap.add_subparsers(dest="action",required=True)
    chart=sub.add_parser("chart",allow_abbrev=False)
    chart.add_argument("--project",required=True,type=p.ident)
    chart.add_argument("--title",required=True)
    chart.add_argument("--unit")
    chart.add_argument("--note")
    chart.add_argument("--style",choices=["bars","line"],default="bars")
    chart.add_argument("--digits",type=int,default=2)
    chart.add_argument("--portrait",action="store_true")
    src=chart.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv")
    src.add_argument("--compare",nargs=3,metavar=("PROJECT","A","B"))
    demo=sub.add_parser("demo",allow_abbrev=False)
    demo.add_argument("--project",required=True,type=p.ident)
    clip=sub.add_parser("clip",allow_abbrev=False)
    clip.add_argument("--project",required=True,type=p.ident)
    clip.add_argument("--video",required=True)
    clip.add_argument("--frames",type=int,required=True)
    clip.add_argument("--fps",type=int,choices=[24,25,30],default=24)
    sound=clip.add_mutually_exclusive_group()
    sound.add_argument("--music")
    sound.add_argument("--react",action="store_true",help="分析底片自己的原声")
    clip.add_argument("--roi",nargs=4,type=int)
    clip.add_argument("--ramp",type=ramp)
    print(json.dumps(build(ap.parse_args(argv)),ensure_ascii=False))
    return 0
