"""One timeline, one content-addressed segment cache and one final mux for every genre."""
from pathlib import Path
from datetime import datetime
from contextlib import closing
from fractions import Fraction
import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess as sp
import time
import uuid

import motion
import smoothness
from components.bridge import map_to_program
from meter import event

ROOT=Path(__file__).resolve().parents[1]
from components.canvas import default_font
FONT=default_font()
TYPES=("intro","commerce","tutorial")
AUDIO={".wav",".mp3",".m4a",".flac",".aac",".ogg"}
def need(test,msg):
    if not test:raise ValueError(msg)
def ident(name):
    need(isinstance(name,str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}",name),f"ID 仅用英数字、-、_：{name}")
    return name
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def save(p,data):
    temp=p.with_name("."+uuid.uuid4().hex+".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf8")
    temp.replace(p)
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def key(data):return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()).hexdigest()
def clock():return datetime.now().strftime("%Y%m%d-%H%M%S-%f")
def local(folder,name):
    need(isinstance(name,str) and name and not name.startswith(("\\","/")) and
         not re.search(":",name[2:] if re.match("^[A-Za-z]:[/\\\\]",name) else name),"只接受本地文件路径")
    p=(folder/name).resolve()
    need(not str(p).startswith("\\\\") and p.is_file(),f"找不到本地文件：{name}")
    return p
def probe(p):
    return json.loads(sp.check_output(["ffprobe","-v","error","-protocol_whitelist","file,pipe",
        "-show_entries","stream=codec_type,codec_name,width,height,avg_frame_rate,duration,nb_frames,sample_rate,start_time,time_base:stream_side_data=rotation:format=duration",
        "-of","json",str(p)]))
def media_info(p):
    ext=p.suffix.lower()
    need(ext in motion.VIDEO|motion.IMAGES|AUDIO,f"不支持的媒体：{p.name}")
    if ext in motion.IMAGES:
        with motion.Image.open(p) as f:
            dims=motion.ImageOps.exif_transpose(f).size
        return dict(dims=dims,duration=None,audio=None)
    info=probe(p)
    video=next((s for s in info["streams"] if s["codec_type"]=="video"),None)
    audio=next((s for s in info["streams"] if s["codec_type"]=="audio"),None)
    def duration(s):return float(s.get("duration",info["format"]["duration"])) if s else None
    rot=next((r["rotation"] for r in (video or {}).get("side_data_list",[]) if "rotation" in r),0)
    dims=[video["width"],video["height"]] if video else None
    if dims and abs(rot)%180==90:dims.reverse()
    return dict(dims=dims,duration=duration(video),audio=duration(audio),
                rotation=rot,time_base=video.get("time_base") if video else None)

def bind(folder,p,replace=False):
    locks=folder/"sources.lock.json"
    prev=read(locks) if locks.exists() else {}
    data={}
    for ref,item in p["assets"].items():
        ident(ref)
        need(item.get("role")=="source" and item.get("confirmed") is True,f"{ref} 不是已确认试剪的本地素材")
        path=local(folder,item["path"])
        sha=digest(path)
        need(item.get("sha256",sha)==sha,f"{ref} 自编译后内容变动，请重核素材")
        need(replace or prev.get(ref,sha)==sha,f"{ref} 内容有变化，核对后才可 bind --replace")
        data[ref]=sha
    save(locks,data)
    return data

def get_assets(folder,p,*,snapshot_locks=None):
    if snapshot_locks is None:
        lock=folder/"sources.lock.json"
        need(lock.exists(),"尚未绑定，先检查素材和授权，再执行 bind")
        locks=read(lock)
    else:
        locks=snapshot_locks
        need(isinstance(locks,dict) and locks.keys()==p["assets"].keys(),"快照素材锁与清单不一致")
    out={}
    for ref,item in p["assets"].items():
        ident(ref)
        need(item.get("role")=="source" and item.get("confirmed") is True,"参考片或未确认素材不能进入时间轴")
        path=local(folder,item["path"])
        sha=digest(path)
        need(locks.get(ref)==sha,f"素材 {ref} 未绑定或内容改变，不自动换片")
        need(item.get("sha256",sha)==sha and item.get("allowed_in_final",True) is True and
             item.get("use")!="analysis_only" and not item.get("packaging_issue"),"当前素材来源、授权或包装状态冲突")
        out[ref]=dict(path=path,sha256=sha,**media_info(path))
    return out

def validate(seg,canvas,assets):
    w,h,fps=canvas
    n=seg["frames"]
    need(type(n)==int and n>0 and seg["layers"],"段落为空或帧数错误")
    if any(l["kind"]=="shot" for l in seg["layers"]):
        from components.shotlib import validate_shot
        validate_shot(seg,canvas,assets)
    has_base=False
    for L in seg["layers"]:
        kind=L["kind"]
        need(kind in motion.KINDS,"未知动画："+kind)
        if "finish" in L:
            from components.ink_paint import validate as check_ink
            check_ink(L)
        if kind=="chart":
            from components.charts import validate as check_chart
            check_chart(L)
        if kind=="vector":
            from components.vector import validate as validate_vector
            validate_vector(L)
        if kind=="particles":
            from components.optics import emitter
            emitter(L)
        if "motif" in L:
            from components.arrangement import ADAPTERS
            need(kind=="reveal" and L["motif"] in ADAPTERS and 1<=len(L.get("text",""))<=10
                 and "box" in L and "color" in L and "motif_accent" in L and 0<L.get("rise",0)<=n//2,
                 "自适应标题参数不适用，请重新规划")
        need(L.get("curve","smooth") in motion.CURVES,"未注册的动画曲线")
        a,b=L.get("at",[0,n])
        need(type(a)==type(b)==int and 0<=a<b<=n, f"{seg['id']} 图层时间越界")
        if "time_map" in L:
            need(kind=="media" and not any(k in L for k in ("speed","still","path")) and
                 not (seg.get("protect") or "layer_policy" in seg or seg.get("markers") or seg.get("sound")),
                 "曲线变速需要独立无声视频，不能与受保护时钟、锚点、源路径、分轨或其他变速叠加")
        x,y,p,q=L.get("box",[0,0,w,h])
        need(all(type(k)==int for k in [x,y,p,q]) and 0<=x<x+p<=w and 0<=y<y+q<=h,"图层框越界")
        need(kind=="shot" or (kind in ("media","seam"))==("src" in L),"只有媒体、双轨与双源镜头使用 src")
        if kind in ("gather","scoreflow","trail","printtone"):
            from components.flowfx import validate as check_flow
            check_flow(L,b-a)
        if kind=="lightfield":
            from components.lightfield import validate_tracks
            validate_tracks(L,b-a)
        if kind=="column":
            from components.vertical import validate as validate_column
            validate_column(L,b-a)
        if kind in ("reveal","type","chapter","metric","end"):
            need(isinstance(L.get("text"),str) and 0<len(L["text"])<=100 and p>12,"请填写单行短文案")
        if "src" not in L:continue
        asset=assets[L["src"]]
        need(asset["dims"],"画面层不能引用纯音频")
        start=L.get("start",0)
        speed=L.get("speed",1)
        need(math.isfinite(start) and start>=0 and math.isfinite(speed) and speed>0 and L.get("zoom",1)>=1,"错误的入点、变速或推近")
        if "time_map" in L:
            from components.drivers import indices
            need(asset["duration"] is not None and not asset.get("audio"),"不能变速图片或带原声视频")
            table=indices(L,b-a)
            need(start+(table[-1]+1)/fps<=asset["duration"]+.001,"变速采样越过片尾")
        elif asset["duration"] is not None:
            end=start+(b-a)/fps*speed
            if "still" in L:need(0<=L["still"]<asset["duration"],"截帧越界")
            else:need(end<=asset["duration"]+.001,f"{L['src']} 源片短于时间轴：{end:.4f}s")
        for crop in ([L["crop"]] if "crop" in L else [])+[k[1:] for k in L.get("path",[])]:
            l,t,cw,ch=crop
            need(0<=l<l+cw<=asset["dims"][0] and 0<=t<t+ch<=asset["dims"][1],"源裁切越界")
        has_base |= kind=="media" and not L.get("decor",False)
    if "scene" in seg:
        from components.scene import Scene
        Scene(seg,canvas).check_avoid(seg)
    if "layer_policy" in seg:
        from components.layer_policy import validate as validate_overlay
        validate_overlay(seg,canvas)
    elif seg.get("protect"):
        need(has_base and all(L["kind"]=="media" and L.get("speed",1)==1 and
             not L.get("decor") and L.get("at",[0,n])==[0,n] and not any(k in L for k in
             ("path","enter","exit","fade","zoom","still","crop")) for L in seg["layers"]),
             "保护段只能连续原速放映；不能叠字、额外运动、截帧或改变速度")
    for m in seg.get("markers",[]):
        L=seg["layers"][m["layer"]]
        a,b=L.get("at",[0,n]);start=L.get("start",0);speed=L.get("speed",1)
        t=map_to_program([(start,start+(b-a)/fps*speed,a/fps,speed)],m["source_s"])
        need(t is not None,f"锚点已被剪去：{m['label']}")
        m["frame"]=min(b-1,round(t*fps))

def cache_entry(folder,code,extension):
    file=folder/"cache"/(code+"."+extension)
    record=file.with_suffix(".json")
    try:hit=file.is_file() and record.is_file() and read(record)["sha256"]==digest(file)
    except (ValueError,KeyError,TypeError):hit=False
    return dict(file=file,hit=hit,key=code)
def cache_write(entry,fn):
    file=entry["file"]
    temp=file.with_name("building-"+uuid.uuid4().hex+file.suffix)
    file.parent.mkdir(exist_ok=True)
    try:
        fn(temp)
        sha=digest(temp)
        temp.replace(file)
        save(file.with_suffix(".json"),dict(sha256=sha))
    finally:
        temp.unlink(missing_ok=True)

def master_clock(cue,src,offset,frames,fps,ffversion):
    """A whole-track cache is bound to content, source time and the exact encoder version."""
    start=cue.get("start",0)+offset/fps
    need(src["audio"] and start>=0 and start+frames/fps<=src["audio"]+.001,"原音轨长度不够，不能自动补音或换音")
    return start,key(["a","aac-256-48k-v1",ffversion,src["sha256"],start,frames,fps])

def plan(folder,project,clean=False,only=None,*,snapshot_locks=None):
    need(project["schema"]==1 and project["type"] in TYPES,"版本或类型不正确")
    if "visual_engine" in project or any("visual_phase" in l for s in project["segments"] for l in s["layers"]):
        from components.visual_clock import check as check_visual
        check_visual(project)
    if ({"mv","mv_key"} & project.keys() or project.get("format")=="mv-director/v1" or
            any("mv_phase" in l for s in project["segments"] for l in s["layers"])):
        from components.mv import check as check_mv
        check_mv(project)
    canvas=project["canvas"]
    w,h,fps=canvas
    need([w,h] in ([1920,1080],[1080,1920]) and fps in [24,25,30],"请使用全高清横/竖屏与 24/25/30 fps")
    from editclock import check_locks,layout,project_timeline
    basic=project.get("motion_mode","full")=="basic"
    for cmd in (("ffmpeg","ffprobe") if basic else ("node","ffmpeg","ffprobe")):
        need(shutil.which(cmd),f"缺本机组件：{cmd}，未自动下载")
    need(FONT.is_file(),"缺少本机 Noto Sans SC")
    assets=get_assets(folder,project,snapshot_locks=snapshot_locks)
    if "shot_pool" in project and snapshot_locks is None:
        from components.pool_cli import guard
        guard(project,assets)
    check_locks(folder,project,assets)
    ffversion=sp.check_output(["ffmpeg","-version"]).splitlines()[0].decode()
    libraries=[ROOT/"src"/"motion.py",ROOT/"src"/"pipeline.py",ROOT/"src"/"smoothness.py",ROOT/"components/bridge.py",ROOT/"components/canvas.py",FONT]
    if not basic:libraries.append(ROOT/"components/numeric.cjs")
    engine=key([digest(p) for p in libraries]+[motion.np.__version__,motion.Image.__version__,
         motion.c.cv.__version__,ffversion,basic])
    need(not (project.get("audio") and any(s.get("sound") for s in project["segments"])),
         "整轨和分轨不能同时指定")
    need(project.get("mode","cut")=="cut","当前任务只交分析或创作，不可渲染")
    rows=[];cursor=0;ids=set()
    for original in project["segments"]:
        s=copy.deepcopy(original)
        id=ident(s["id"])
        need(id not in ids,"段 ID 重复");ids.add(id)
        chosen=None
        if "takes" in s and (only is None or only==id):
            need(project["type"]=="commerce" and not any(project.get(k) for k in
                 ("parent","story_plan","conform","audio","audio_design")) and
                 not any(k in s for k in ("protect","sound","layer_policy","locks","markers","clean_layers","scene"))
                 and s["layers"] and s["layers"][0]["kind"]=="media"
                 and set(s["layers"][0]) <= {"kind","src","start","speed","fit","box","action"}
                 and type(s["frames"]) is int and s["frames"]>0,
                 id+" 仅未锁定、无声的新电商底片可用候选镜头")
            chosen=smoothness.choose_take(s,assets,fps)
            s["layers"][0]=chosen
        if "layers" in s:
            original_layers=s["layers"]
            for mark in s.get("markers",[]):
                index=mark["layer"]
                need(type(index)==int and 0<=index<len(original_layers) and original_layers[index].get("enabled",True),
                     "锚点的原图层被关闭或不存在")
                mark["layer"]=sum(l.get("enabled",True) and l.get("intensity",1)!=0 for l in original_layers[:index])
        need(not (basic and "scene" in s),"场景动画需要完整预览，不能用基础模式改变轨迹")
        layout(s,canvas,False)
        validate(s,canvas,assets)
        for layer in s["layers"]:
            if layer["kind"]=="scoreflow":
                master=project.get("audio")
                need(master and master.get("src") in assets,"跟奏需要已绑定整轨")
                a,b=layer.get("at",[0,s["frames"]])
                signature=key([assets[master["src"]]["sha256"],
                               float(master.get("start",0))+(cursor+a)/fps,b-a,fps,layer["events"]])
                need(layer.get("binding")==signature,"跟奏素材、时间或事件变化，请重新绑定同步表")
        if "inputs" in s.get("scene",{}):
            from components.drivers import signature
            need(signature(s,canvas,assets,project.get("audio"),cursor)==s["scene"]["inputs"]["signature"],
                 "分析来源、时钟或控制值已变化，需要重新提取驱动")
        if clean:
            s["layers"]=s.get("clean_layers",[l for l in s["layers"] if l["kind"]=="media" and not l.get("decor")])
            s.pop("markers",None)
            s.pop("layer_policy",None)
            layout(s,canvas,True)
            need(s["layers"],f"纯图形段 {id} 请提供 clean_layers")
            validate(s,canvas,assets)
        if any("time_map" in l for l in s["layers"]):
            need(not basic,"曲线变速需要完整预览")
        if only is None or only==id:
            deps={l["src"]:assets[l["src"]]["sha256"] for l in s["layers"] if "src" in l}
            if any("font" in l for l in s["layers"]):
                from components.typefaces import fingerprints
                deps["$fonts"]=[digest(ROOT/"components/typefaces.py"),fingerprints(s["layers"])]
            if any("finish" in l or l.get("visual_phase",l.get("mv_phase",{})).get("mode")=="unfold" for l in s["layers"]):
                deps["$ink"]=digest(ROOT/"components/ink_paint.py")
            if any(l["kind"]=="column" for l in s["layers"]):
                deps["$column"]=digest(ROOT/"components/vertical.py")
            if any("time_map" in l for l in s["layers"]):
                deps["$clock"]=[digest(ROOT/"components/drivers.py"),digest(ROOT/"components/scene.py")]
            if "scene" in s:
                deps["$scene"]=[s["scene"],digest(ROOT/"components/scene.py"),
                                digest(ROOT/"components/scene_paint.py"),digest(ROOT/"components/scene_fx.py")]
            if any(l["kind"]=="chart" for l in s["layers"]):
                deps["$charts"]=digest(ROOT/"components/charts.py")
            if "scene" in s or any(l["kind"]=="vector" or "motif" in l.get("finish",{}) for l in s["layers"]):
                from components.vector import FONTTOOLS
                deps["$vector"]=[FONTTOOLS,digest(ROOT/"components/vector.py")]
            if "scene" in s or any(l["kind"]=="particles" for l in s["layers"]):
                deps["$optics"]=digest(ROOT/"components/optics.py")
                need(not basic,"粒子和场景动画需要完整预览")
            if any("motif" in l for l in s["layers"]):
                from components.arrangement import compiler
                deps["$motif"]=compiler()
            if any(l["kind"] in ("gather","scoreflow","trail","printtone") for l in s["layers"]):
                deps["$flow"]=digest(ROOT/"components/flowfx.py")
            if any(l["kind"]=="scoreflow" for l in s["layers"]):
                deps["$score"]=digest(ROOT/"components/scoreflow.py")
            if any(l["kind"]=="lightfield" for l in s["layers"]):
                deps["$lightfield"]=digest(ROOT/"components/lightfield.py")
            if any(l["kind"]=="shot" for l in s["layers"]):
                from components.shotlib import renderer_key
                deps["$shot"]=renderer_key(s["layers"][-1]["shot"])
            checks=[] if project.get("conform") else smoothness.guard(s,assets,fps,project["type"]=="commerce")
            code=key(["v",engine,canvas,project["accent"],s.get("bg"),s["frames"],s["layers"],deps,checks])
            entry=cache_entry(folder,code,"mp4")
            rows.append(dict(seg=s,offset=cursor,motion_checks=checks,chosen=chosen,**entry))
        cursor+=s["frames"]
    need(rows,"找不到指定段")
    frames=sum(row["seg"]["frames"] for row in rows)
    project_timeline(rows,canvas,assets)
    audio=None
    if project.get("audio"):
        a=project["audio"];src=assets[a["src"]]
        start,code=master_clock(a,src,rows[0]["offset"],frames,fps,ffversion)
        audio=dict(src=src["path"],start=start,encoder=ffversion,**cache_entry(folder,code,"m4a"))
    elif any(r["seg"].get("sound") for r in rows):
        from syncmix import prepare
        audio=prepare(folder,rows,assets,fps,ffversion)
    return rows,audio,assets,frames

def encode(dest,canvas,seg,assets,accent,interpolate=()):
    w,h,fps=canvas
    cmd=motion.FF+["-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{h}","-r",str(fps),"-i","pipe:0",
        "-an","-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast","-threads","5","-crf","16",
        "-bf","0","-g",str(2*fps),"-video_track_timescale","90000","-colorspace","bt709","-color_trc","bt709",
        "-color_primaries","bt709","-vf","scale=out_color_matrix=bt709",str(dest)]
    with sp.Popen(cmd,stdin=sp.PIPE,bufsize=8<<20) as proc:
        try:
            with closing(motion.compose(canvas,seg,assets,accent,interpolate=interpolate)) as sequence:
                for image in sequence:proc.stdin.write(image.tobytes())
            proc.stdin.close()
            need(proc.wait()==0,"编码失败")
        finally:
            if proc.poll() is None:proc.kill()
    check(dest,canvas,seg["frames"],False)

def check(path,canvas,frames,sound):
    w,h,fps=canvas
    streams=probe(path)["streams"]
    need(len(streams)==1+int(sound),"音视频轨道数不符")
    v=streams[0]
    need(v.get("codec_name")=="h264" and v["width"]==w and v["height"]==h and Fraction(v["avg_frame_rate"])==fps and
         int(v["nb_frames"])==frames and abs(float(v["duration"])-frames/fps)<1/fps,"成片分辨率、帧数或时钟错误")
    if sound:
        a=streams[1]
        need(a["codec_type"]=="audio" and a.get("codec_name")=="aac" and int(a["sample_rate"])==48000 and
             abs(float(a["duration"])-frames/fps)<1/fps and
             abs(float(a["start_time"])-float(v["start_time"]))<1/fps,"音画时长或起点不符")
    return streams

def concat_script(rows,fps):
    # ffconcat parses durations in integer microseconds. Quantize absolute
    # boundaries once, not each duration (drift breaks exact CFR checks).
    lines=["ffconcat version 1.0"]
    frames=previous=0
    for row in rows:
        frames+=row["seg"]["frames"]
        end=round(Fraction(frames*1_000_000,1)/fps)
        seconds,micros=divmod(end-previous,1_000_000)
        lines.extend(("file ../../cache/"+row["file"].name,f"duration {seconds}.{micros:06d}"))
        previous=end
    return "\n".join(lines)+"\n"


def render(folder,project,clean=False,only=None):
    if project.get("conform") or project["type"]=="commerce" or project.get("audio_design"):
        from soundguard import require
        require(project)
    start=time.monotonic()
    version=clock()
    target=folder/"versions"/version
    canvas=project["canvas"];fps=canvas[2]
    rows,audio,assets,n=plan(folder,project,clean,only)
    event("prepare",version=version,parent=project.get("parent"),elapsed_s=time.monotonic()-start)
    # Soft capacity preflight. Actual stream sizes vary; all final paths remain atomic.
    estimate=4_000_000+sum(r["seg"]["frames"]*canvas[0]*canvas[1]//12 for r in rows if not r["hit"])
    if audio and "spec" in audio and not audio["hit"]:estimate+=audio["spec"]["samples"]*40
    need(shutil.disk_usage(folder).free>estimate,f"磁盘可用空间不足，预计至少需要 {estimate} 字节")
    target.mkdir(parents=True)
    snapshot=copy.deepcopy(project)
    selected={r["seg"]["id"]:r["chosen"] for r in rows if r["chosen"]}
    for part in snapshot["segments"]:
        if part["id"] in selected:
            part["layers"][0]=selected[part["id"]]
            del part["takes"]
    save(target/"project.json",snapshot)
    save(target/"sources.lock.json",read(folder/"sources.lock.json"))
    from editclock import write_timeline
    sidecars=write_timeline(target,rows,canvas,assets)
    warnings=[]
    summary=[]
    for row in rows:
        s=row["seg"];hit=row["hit"];count=s["frames"]
        when=time.monotonic()
        token=motion._BASIC.set(project.get("motion_mode")=="basic")
        try:
            flow={item["layer"] for item in row["motion_checks"] if item["method"]=="mci"}
            if not hit:cache_write(row,lambda tmp:encode(tmp,canvas,s,assets,project["accent"],flow))
        finally:motion._BASIC.reset(token)
        event("video",segment=s["id"],frames=count,elapsed_s=time.monotonic()-when,reused=hit,
              source=row["key"],encoded_frames=0 if hit else count,rendered_frames=0 if hit else count)
        summary.append(dict(id=s["id"],label=s.get("label",s["id"]),frames=count,offset=row["offset"]-rows[0]["offset"],
            reused=hit,source=row["key"],markers=s.get("markers",[]),protect=s.get("protect",False)))
        if any("font" in l for l in s["layers"]):
            from components.typefaces import evidence
            summary[-1]["typography"]=[evidence(l,count) for l in s["layers"] if "font" in l]
        print(s["id"],"复用" if hit else "新绘",count,"帧",flush=True)
    if audio:
        when=time.monotonic()
        if "spec" in audio:
            from syncmix import materialize
            report=materialize(folder,audio,assets)
            warnings=report["warnings"]
        elif not audio["hit"]:
            cache_write(audio,lambda tmp:sp.run(motion.FF+["-protocol_whitelist","file,pipe","-ss",str(audio["start"]),
                "-i",str(audio["src"]),"-t",f"{n/fps:.9f}","-map","0:a:0","-vn","-ar","48000","-map_metadata","-1",
                "-c:a","aac","-b:a","256k",str(tmp)],check=True))
        event("audio",elapsed_s=time.monotonic()-when,source=audio["key"],reused=audio["hit"])
    when=time.monotonic()
    listing=target/"segments.ffconcat"
    listing.write_text(concat_script(rows,fps),encoding="ascii")
    dest=target/"rendering.mp4"
    cmd=motion.FF+["-protocol_whitelist","file,pipe","-f","concat","-safe","0","-i",str(listing)]
    if audio:cmd+=["-i",str(audio["file"])]
    cmd+=["-map","0:v:0"]+(["-map","1:a:0"] if audio else [])
    sp.run(cmd+["-c","copy","-map_metadata","-1","-movflags","+faststart",str(dest)],check=True)
    event("mux",elapsed_s=time.monotonic()-when,copied_frames=n,bytes=dest.stat().st_size)
    when=time.monotonic()
    streams=check(dest,canvas,n,bool(audio))
    sp.run(motion.FF+["-xerror","-i",str(dest),"-f","null","-"],check=True)
    audit=smoothness.verify(dest,rows,fps,n)
    save(target/"smoothness.json",audit)
    quality=dict(frames=n,interpolated_layers=sum(s["method"]=="mci" for s in audit["shots"]),
                 findings=len(audit["events"]),first=audit["events"][:10])
    event("verify",elapsed_s=time.monotonic()-when)
    sha=digest(dest)
    dest.rename(target/"movie.mp4")
    save(target/"result.json",dict(version=version,variant="clean" if clean else "design",only=only,
         parent=project.get("parent"),run_id=os.environ.get("M0_METER_RUN"),frames=n,canvas=canvas,
         segments=summary,sha256=sha,smoothness=quality,audio_cache=audio["key"] if audio else None,
         master_encoder=audio.get("encoder") if audio else None,
         audio_reused=audio["hit"] if audio else None,streams=streams,global_offset=rows[0]["offset"],
         stems=audio.get("stems") if audio else None,sidecars=sidecars,audio_warnings=warnings,
         motion_mode=project.get("motion_mode","full"),technical="decoded",human_confirmation=False))
    event("preview",version=version,frames=n,media_s=n/fps)
    print(target/"movie.mp4")
