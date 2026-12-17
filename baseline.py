"""Read-only V5.4 importer. Do not import or execute the scripts in a media folder."""
import ast
from fractions import Fraction
import os
from pathlib import Path
import re
import soundfile as sf
from pipeline import ROOT, read, save, digest, probe, need, local

def _frames(path):
    streams=probe(path)["streams"]
    videos=[s for s in streams if s["codec_type"]=="video"]
    sounds=[s for s in streams if s["codec_type"]=="audio"]
    need(len(videos)==len(sounds)==1,"基版轨道不唯一")
    v=videos[0]; n=int(v["nb_frames"])
    need([v["width"],v["height"],Fraction(v["avg_frame_rate"])]==[1920,1080,30],"基版时钟或画幅错误")
    need(all(abs(float(s["duration"])-n/30)<1/30 for s in (v,sounds[0])),"基版轨道时长错误")
    return n

def _seams(txt):
    values=[]
    for node in ast.walk(ast.parse(txt)):
        if isinstance(node,ast.Subscript) and isinstance(node.value,ast.Dict):
            try: data=ast.literal_eval(node.value)
            except (ValueError,TypeError):continue
            if set(data)=={"07","09","11"}:values.append(data)
    need(len(values)==1,"历史接缝缺失或不唯一")
    return values[0]

def _subs(path):
    def ms(s):
        h,m,s0,d=map(int,re.split("[:,]",s))
        return (h*3600+m*60+s0)*1000+d
    for block in re.split(r"\n\s*\n",path.read_text("utf-8-sig").strip()):
        _,timecode,content=block.split("\n",2)
        a,b=map(ms,timecode.split(" --> "))
        yield a,b,content.strip()

def import54(folder,base=None):
    base=Path(base or ROOT/"media/AI剪辑流程/工程").resolve()
    need(not folder.exists() and not folder.resolve().is_relative_to(base),"只读基准导入需要新项目")
    orig=read(local(base,"build/assembly.json"))
    movie=local(base,orig["video"]);speech=local(base.parent/"素材",orig["source"])
    need(digest(movie)==orig["master_sha256"] and digest(speech)==orig["source_sha256"],"原始成片或人声摘要变化")
    need(_frames(movie)==orig["frames"],"主片帧数不符")
    joins=_seams(local(base,"review54.py").read_text("utf-8-sig"))
    srt=list(_subs(local(base,"V5.4-配音对位.srt")))
    edits=[]
    p=dict(schema=1,title="V5.4 可复剪基准",canvas=[1920,1080,30],accent="#c0fc48",
           type="intro",assets={},segments=[],audio=None)
    locks={};pos=0;offsets={};lines=0
    def include(asset,path):
        need(path.resolve().is_relative_to(base),"素材超出历史目录")
        p["assets"][asset]=dict(path=Path(os.path.relpath(path,folder)).as_posix(),role="source",confirmed=True)
        locks[asset]=digest(path)
    for i,a,b in orig["clips"]:
        tag="04B" if i=="4B" else f"{int(i):02d}"
        need(pos==a and a<b,"分段时间轴缺帧或重叠")
        files=list((base/"分段").glob(tag+"-*.mp4"))
        need(len(files)==1 and _frames(files[0])==b-a,tag+" 分段缺失或不匹配")
        name=files[0].stem
        wave=local(base,"build/"+name+".wav")
        info=sf.info(wave)
        need(info.samplerate==48000 and info.frames==(b-a)*1600,"混音与剪辑表不一致")
        include("v"+tag,files[0]);include("a"+tag,wave)
        s=dict(id=tag,label=name,frames=b-a,layers=[dict(kind="media",src="v"+tag,fit="contain")],
               sound=[dict(track="original",src="a"+tag,locked=True)],captions=[],markers=[],
               protect=tag in {"04B","07","08","09","10","11","13"})
        if tag in joins:
            k=joins[tag];need(0<=k<b-a,tag+" 接缝越界")
            s["markers"].append(dict(layer=0,source_s=k/30,label=tag+" 接缝"))
            offsets[tag]=(pos+k)/30
        for delay,x,y,text in orig["voice"].get(str(i),[]):
            need(lines<len(srt),"口播缺少对应 SRT")
            start,end,caption=srt[lines]
            # V5.4 mix.py::voice removes a breath and crossfades 440 samples in line 31.
            shortening=0
            if tag=="15" and x<324.368<324.558<y:
                shortening=(round(324.558*48000)-round(324.368*48000)+440)/48000
                edits.append(dict(cue=lines+1,cut_s=[324.368,324.558],crossfade_samples=440))
            need(caption==text and abs(start-(a/30+delay)*1000)<=1 and
                 abs(end-(a/30+delay+y-x-shortening)*1000)<=1,f"第 {lines+1} 句口播与字幕冲突")
            s["captions"].append(dict(at=[round(delay*30),round((delay+y-x-shortening)*30)],text=text,
                                      source_s=[x,y],source_ms=[start,end]))
            lines+=1
        p["segments"].append(s);pos=b
    need(lines==len(srt) and pos==orig["frames"],"口播数或累计帧错误")
    audit=dict(master_sha256=orig["master_sha256"],frames=pos,segments=len(p["segments"]),
               source_edits=edits,speech_count=lines,join_seconds=offsets,source="V5.4/assembly",visual_review=False)
    folder.mkdir(parents=True)
    save(folder/"project.json",p);save(folder/"sources.lock.json",locks)
    save(folder/"baseline.json",audit)
    return audit
