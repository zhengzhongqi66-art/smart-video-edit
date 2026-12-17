"""Match a specified reference to measured source windows. Descriptors never leave the process."""
from pathlib import Path
import subprocess as sp
import numpy as np
import math
from pipeline import digest,probe,ident,need,save,ROOT,clock,read,local

RATE=4000

def _decode(path,args):
    return sp.check_output(["ffmpeg","-v","error","-nostdin","-threads","3","-protocol_whitelist","file,pipe",
      "-format_whitelist","mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav,mp3,aac,flac,ogg",
      "-i",str(path),"-filter_threads","2",*args,"pipe:1"],timeout=180)

def audio(path):
    return np.frombuffer(_decode(path,["-map","0:a:0","-vn","-ar",str(RATE),"-ac","1","-f","f32le"]),dtype="<f4")

def lum(path,rate=7):
    img=np.frombuffer(_decode(path,["-map","0:v:0","-an","-vf",f"fps={rate},scale=18:32:flags=area",
                               "-pix_fmt","gray","-f","rawvideo"]),dtype="uint8").reshape(-1,32,18)
    # Exclude outer edges; compare luminance structure only, not content labels.
    need(len(img)>0,"视频过短，采样不到可对位的帧")
    x=img[:,2:29,1:17].astype(np.float32).reshape(len(img),-1)
    x-=x.mean(axis=1,keepdims=True)
    return x/np.maximum(1,np.linalg.norm(x,axis=1,keepdims=True))

class Correlator:
    """Peak normalized waveform similarity; reject silence and partial overlaps."""
    def __init__(self,x,max_block=5):
        self.length=len(x)
        self.size=1<<(self.length+round(max_block*RATE)-1).bit_length()
        self.spec=np.fft.rfft(x,self.size)
        self.energy=np.r_[0,np.cumsum(np.square(x.astype("float64")))]
    def find(self,y):
        n=len(y)
        if not 0<n<=self.length or n+self.length>self.size or np.linalg.norm(y)<.01:return None,0.
        dot=np.fft.irfft(self.spec*np.fft.rfft(y[::-1],self.size),self.size)[n-1:self.length]
        norm=np.sqrt(np.maximum(self.energy[n:]-self.energy[:-n],1e-9))*np.linalg.norm(y)
        score=dot/norm
        ix=int(np.argmax(score))
        return ix/RATE,round(float(score[ix]),5)

def match(engine,x,block=2.0):
    n=int(block*RATE)
    links=[]
    for start in range(0,len(x),n):
        if len(x)-start<n*.42:break
        t,score=engine.find(x[start:start+n])
        if t is not None:links.append(dict(position=start/RATE,ref_s=t,score=score,offset=round(t-start/RATE,5)))
    return links

def ranges(links,threshold=.40,tolerance=.10):
    runs=[]
    for r in links:
        if r["score"]<threshold:continue
        if not runs or abs(runs[-1][-1]["offset"]-r["offset"])>tolerance or r["position"]-runs[-1][-1]["position"]>4.1:
            runs.append([])
        runs[-1].append(r)
    return [dict(source_start=group[0]["position"],last_window=group[-1]["position"],
            offset=float(np.median([r["offset"] for r in group])),matches=len(group),
            mean=round(float(np.mean([r["score"] for r in group])),4)) for group in runs]

def compare(a,b,hz=7):
    sim=_similarity(a,b)
    top=sim.argmax(axis=1);scores=sim.max(axis=1)
    return [dict(position=round(i/hz,4),ref_s=round(t/hz,4),
                 score=round(float(scores[i]),5),offset=round((t-i)/hz,5)) for i,t in enumerate(top)]

from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import cv2 as cv
import argparse
import json
import time
import sys
from meter import event

def _similarity(a,b):
    return cv.gemm(a,b,1,None,0,flags=cv.GEMM_2_T)

def _coarse(source,ref):
    """Find contiguous matching runs, not just a lucky single-frame likeness."""
    # At 7Hz even a two-second insert in a long take can qualify.
    links=compare(source,ref)
    strong=sum(p["score"]>.87 for p in links)
    best=max((g["matches"] for g in ranges(links,.83,.30)),default=0)
    return dict(samples=len(links),strong=strong,longest=best,
                score=round(strong/max(1,len(links)),4),
                eligible=best>=7 and strong>=5)

def _profile(path):
    data=probe(path)
    stream=next(x for x in data["streams"] if x["codec_type"]=="video")
    rate=Fraction(stream["avg_frame_rate"])
    duration=float(stream.get("duration",data["format"]["duration"]))
    need(duration>0 and 0<rate<=120,"未知视频时间基")
    return dict(duration=duration,fps=float(rate),width=stream["width"],height=stream["height"],
        audio=any(x["codec_type"]=="audio" for x in data["streams"]))

def _rate_fit(positions,hz):
    """Fit a continuous change of playback speed on a confident but drifting match.

    A jump is NOT a speed transition. A fit must explain sustained motion across
    the full window to within a few frames. No source or target timestamps assumed.
    """
    n=len(positions)
    if n<3*hz or len(np.unique(positions))<n*.52:return []
    sample=np.unique(np.linspace(0,n-1,min(n,320),dtype=int))
    x=sample.astype(float)
    y=positions[sample]
    def fit(knot):
        columns=[np.ones(len(x)),x]
        if knot:columns.append(np.maximum(x-knot,0))
        matrix=np.column_stack(columns)
        beta=np.linalg.lstsq(matrix,y,rcond=None)[0]
        err=np.abs(y-matrix@beta)
        return float(np.mean(np.minimum(err,12)**2)),beta
    best,coeff=fit(None)
    pivot=None
    pad=max(hz,round(n*.1))
    for k in range(pad,n-pad,max(1,n//160)):
        cost,vector=fit(k)
        if cost+(.4 if pivot is None else 0)<best and abs(vector[2])>.04:
            best,coeff,pivot=cost,vector,k
    a,r=coeff[:2]
    stops=[0,n] if not pivot else [0,pivot,n]
    rates=[r] if not pivot else [r,r+coeff[2]]
    if not all(.75<=v<=1.28 for v in rates) or max(abs(v-1) for v in rates)<.045:return []
    result=[]
    for lo,hi,v in zip(stops,stops[1:],rates):
        predicted=a+np.arange(hi-lo)*v
        p90=float(np.percentile(np.abs(positions[lo:hi]-predicted),90))
        if p90>max(2.5,.10*hz):return []
        result.append((lo,hi,float(a),float(v),p90))
        a+=v*(hi-lo)
    return result

def _path(ref,sources,hz):
    """Local sequence alignment with a cut penalty, explicit null state, and time-bounded blocks."""
    need(len(ref)>0,"参考视频无可用帧")
    ids=list(sources); lengths=[len(sources[k]) for k in ids]
    need(ids and min(lengths)>0,"没有能可靠对上的源片，换片类任务须改用结构迁移")
    bank=np.vstack([sources[k] for k in ids])
    m,n=len(bank),len(ref)
    need(n*(m+1)<=140_000_000,"精对位超出内存预算，请缩小可剪素材范围或按章节定位")
    # The final state is a gap: returning an explicit miss is cheaper than forcing a bad clip.
    dtype=np.uint16 if m<65534 else np.uint32
    previous=np.zeros(m+1,np.float32)
    back=np.empty((n,m+1),dtype=dtype)
    labels=np.repeat(np.arange(len(ids)),lengths)
    absolute=np.arange(m+1,dtype=dtype)
    change1=np.flatnonzero(np.diff(labels))+1
    for origin in range(0,n,224):
        block=_similarity(ref[origin:origin+224],bank)
        for j,val in enumerate(block):
            pos=origin+j
            winner=int(previous.argmax());best=float(previous[winner])
            reset=best-.52
            # Hold, advance or drop a frame. Never walk into the next file without a cut.
            score=previous.copy()-.018
            prev=absolute.copy()
            for shift,penalty in [(1,0),(2,.024)]:
                move=previous[:m-shift]-penalty
                better=move>score[shift:m]
                for x in change1:better[max(0,x-shift):x]=False
                np.copyto(score[shift:m],move,where=better)
                np.copyto(prev[shift:m],absolute[:m-shift],where=better)
            jump=score<reset
            score[jump]=reset;prev[jump]=winner
            score[:m]+=val-.76
            if previous[-1]>=best-.29:
                score[-1]=previous[-1];prev[-1]=m
            else:score[-1]=best-.29;prev[-1]=winner
            previous=score-score.max()
            back[pos]=prev
    selected=np.empty(n,dtype=int)
    w=int(previous.argmax())
    for i in range(n-1,-1,-1):
        selected[i]=w;w=int(back[i,w])
    confidence=np.zeros(n,dtype=float)
    valid=selected<m
    confidence[valid]=np.einsum('ij,ij->i',ref[valid],bank[selected[valid]])
    state=np.r_[labels,-1][selected]
    cuts=np.flatnonzero((np.diff(state)!=0)|(np.diff(selected)<0)|(np.diff(selected)>2))+1
    offsets=np.r_[0,np.cumsum(lengths)]
    parts=[]
    for indices in np.split(np.arange(n),cuts):
        a,b=int(indices[0]),int(indices[-1])+1
        k=int(state[a])
        if k<0:
            parts.append(dict(src=None,ref_frames=[a,b],status="gap"))
            continue
        positions=selected[a:b]-offsets[k]
        # Median removes one-frame repeated/drop jitter from a differing source FPS.
        delta=positions-np.arange(len(positions))
        median=int(round(float(np.median(delta))))
        error=np.abs(delta-median)
        mean=float(np.mean(confidence[a:b]))
        certainty="match" if mean>=.83 and np.percentile(error,90)<=max(3,hz*.16) else "check"
        if certainty=="check" and mean>=.90:
            fit=_rate_fit(positions,hz)
            if fit:
                for lo,hi,start,rate,residual in fit:
                    parts.append(dict(src=ids[k],ref_frames=[a+lo,a+hi],source_first=int(positions[lo]),
                         source_last=int(positions[hi-1]),source_offset=round(start,5),
                         alignment_p90_frames=round(residual,2),score=round(float(np.mean(confidence[a+lo:a+hi])),5),
                         measured_rate=round(rate,7),status="retime"))
                continue
        parts.append(dict(src=ids[k],ref_frames=[a,b],source_first=int(positions[0]),source_last=int(positions[-1]),
            source_offset=median,alignment_p90_frames=round(float(np.percentile(error,90)),2),
            score=round(mean,5),status=certainty))
    return parts

def _pictures(path,files,hz,profile):
    target=lum(path,hz)
    bank={k:lum(p,hz) for k,p in files.items()}
    parts=_path(target,bank,hz)
    for q in parts:
        a,b=q["ref_frames"]
        q["program"]=[a/hz,min(profile["duration"],b/hz)]
        if q["src"] is not None:
            src=q["src"]
            d=_profile(files[src])["duration"]
            length=(b-a)/hz*q.get("measured_rate",1)
            start=max(0,min(q["source_offset"]/hz,d-length))
            q["source"]=[round(start,6),round(min(d,start+length),6)]
            q["duration_shortfall_s"]=round(max(0,length-d),6)
    return parts

def align(reference,root,inventory,out,*,pictures_only=False):
    start=time.monotonic()
    from inventory import _root
    root=_root(root)
    need(inventory["schema"]=="source-inventory/v1","错误的源素材索引")
    refhash=digest(reference);profile=_profile(reference)
    hz=max(12,min(round(profile["fps"]),30))
    ref=lum(reference,7)
    def evaluate(entry):
        k,item=entry
        if item["kind"]!="video" or not item["usable"] or item["sha256"]==refhash:return None
        from studio import blocked
        if blocked(item) or item.get("status")!="sampled":return None
        path=local(root,item["path"])
        need(path.is_relative_to(root) and digest(path)==item["sha256"],"扫描后素材内容改变，请重新扫描")
        if (item.get("duration") or 0)<.9:return None
        result=_coarse(lum(path),ref)
        return dict(id=ident(k),path=item["path"],sha256=item["sha256"],**result)
    with ThreadPoolExecutor(max_workers=3) as pool:
        candidates=[r for r in pool.map(evaluate,inventory["assets"].items()) if r]
    candidates.sort(key=lambda r:(-r["longest"],-r["score"],r["id"]))
    out.mkdir(parents=True,exist_ok=False)
    save(out/"candidates.json",candidates)
    chosen={i["id"]:local(root,i["path"]) for i in candidates if i["eligible"]}
    event("shortlist",elapsed_s=time.monotonic()-start,analyzed_s=profile["duration"])
    if not chosen:
        report=dict(status="no_match",reason="无同源素材，不能用素材回套代替换品结构迁移",
                    reference_sha256=refhash,candidate_count=len(candidates),parts=[])
        save(out/"alignment.json",report)
        return report
    stage=time.monotonic()
    parts=_pictures(reference,chosen,hz,profile)
    event("align_video",elapsed_s=time.monotonic()-stage)
    visual_ids=list(dict.fromkeys(x["src"] for x in parts if x["src"]))
    if not visual_ids:
        report=dict(status="no_match",reason="初筛后无连续同源画面",reference_sha256=refhash,
                    candidate_count=len(candidates),parts=parts)
        save(out/"alignment.json",report)
        return report
    assets={k:dict(path=inventory["assets"][k]["path"],sha256=inventory["assets"][k]["sha256"]) for k in visual_ids}
    report=dict(status="picture_map",reference_sha256=refhash,reference=profile,
                match_fps=hz,candidate_count=len(candidates),shortlisted=len(chosen),sources=assets,parts=parts,
                elapsed_s=round(time.monotonic()-start,3),semantics="not_viewed",reference_use="analysis_only")
    save(out/"alignment.json",report)
    if not pictures_only and profile["audio"]:
        add_audio(reference,root,out)
    return read(out/"alignment.json")

def add_audio(reference,root,out):
    from voicealign import match_sound
    report=read(out/"alignment.json")
    need(digest(reference)==report["reference_sha256"],"对标片已改变")
    paths={}
    for k,item in report["sources"].items():
        path=local(root,item["path"])
        need(path.is_relative_to(root.resolve()) and digest(path)==item["sha256"],"音源文件改变")
        if _profile(path)["audio"]:paths[k]=path
    t=time.monotonic()
    report["sound"]=match_sound(reference,paths,report["reference"]["duration"])
    report["elapsed_s"]+=round(time.monotonic()-t,3)
    report["status"]="analyzed"
    event("align_audio",elapsed_s=time.monotonic()-t)
    save(out/"alignment.json",report)
    return report

def _summary(report,folder):
    """Plain private edit list. This does not infer language, products, or intent."""
    labels={"match":"已对位","check":"需复核","gap":"缺画面","retime":"实测变速待核"}
    lines=["# 对标对位 · 待人工核对","",
        "只比较源时间和图像/波形相似度。参考片不入剪；未确认内容含义或商品事实。",
        "",f"参考 SHA-256：{report['reference_sha256']}","",
        "| 成片秒 | 可剪素材 | 源秒 | 相关系数 | 状态 |","|---|---|---|---:|---|"]
    def span(t):return "–".join(f"{v:.3f}" for v in t)
    for item in report["parts"]:
        path=report.get("sources",{}).get(item["src"],{}).get("path","—")
        lines.append(f"| {span(item['program'])} | {path} | {span(item.get('source',[]))} "
                     f"| {item.get('score','—')} | {labels[item['status']]} {item.get('measured_rate','')} |")
    if report.get("reason"):lines.append(report["reason"])
    if "sound" in report:
        sound=report["sound"]
        lines+=["","## 独立声音剪点",""]
        for item in sound["spans"]:
            lines.append(f"- {span(item['program'])} ← {report['sources'][item['src']]['path']} / {span(item['source'])}")
        lines+=["","**未对上声音，保留为空，不补参考原音**："+("、".join(map(span,sound["gaps"])) or "无")]
    (folder/"对位表.md").write_text("\n".join(lines)+"\n","utf8")


def cli(argv):
    from inventory import scan,_root
    import motion
    from meter import measure
    from pipeline import TYPES
    parser=argparse.ArgumentParser(prog="director.cmd match",description="从候选目录定位同源剪点；换品另走结构迁移")
    parser.add_argument("id",type=ident)
    parser.add_argument("reference")
    parser.add_argument("folder",type=Path)
    parser.add_argument("--inventory")
    parser.add_argument("--type",choices=TYPES,default="commerce")
    parser.add_argument("--pitch")
    parser.add_argument("--reuse-version",nargs=2,type=ident,metavar=("PROJECT","VERSION"))
    parser.add_argument("--headroom-db",type=float,default=0,help="统一降低未锁定的匹配原声 0–6 dB")
    parser.add_argument("--approved-sources",action="store_true",help="允许匹配到的可剪素材建内部试剪工程")
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--_analyze",action="store_true",help=argparse.SUPPRESS)
    a=parser.parse_args(argv)
    need(0<=a.headroom_db<=6,"预留电平应为 0–6 dB")
    need(not a.preview or a.approved_sources,"试剪必须先确认源素材范围")
    base=ROOT/".local"/"alignments"
    base.mkdir(parents=True,exist_ok=True)
    need(base.resolve()==base,"对位目录不能重定向")
    if a.approved_sources:
        if a.pitch or a.type=="tutorial":
            from planning import load
            load(a.id,a.pitch,a.type)
        need(not (ROOT/"projects"/a.id).exists(),"项目 ID 已占用，不覆盖")
    if not a._analyze:
        cmd=[sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"match",a.id,
             str(local(Path.cwd(),a.reference)),str(_root(a.folder)),"--type",a.type,"--headroom-db",str(a.headroom_db),"--_analyze"]
        if a.approved_sources:cmd.append("--approved-sources")
        if a.pitch:cmd+=["--pitch",a.pitch]
        if a.reuse_version:cmd+=["--reuse-version",*a.reuse_version]
        if a.inventory:cmd+=["--inventory",str(local(Path.cwd(),a.inventory))]
        rc=measure(a.id,cmd,base)
        if rc or not a.preview:return rc
        return sp.call([sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"render",a.id]+(["--pitch",a.pitch] if a.pitch else []),cwd=ROOT)
    root=_root(a.folder)
    reference=local(Path.cwd(),a.reference)
    need(reference.suffix.lower() in motion.VIDEO,"仅对本机普通视频定位")
    if a.inventory:
        inventory=read(local(Path.cwd(),a.inventory))
    else:
        start=time.monotonic()
        inventory=scan(root)
        event("scan",elapsed_s=time.monotonic()-start)
    folder=base/(a.id+"-"+clock())
    report=align(reference,root,inventory,folder)
    need(digest(reference)==report["reference_sha256"],"扫描过程中参考片变动，停止建工程")
    if not a.inventory:save(folder/"inventory.json",inventory)
    _summary(report,folder)
    print(json.dumps(dict(report=(folder/"对位表.md").as_posix(),status=report["status"],
                candidates=report["candidate_count"],sources=len(report.get("sources",{})),parts=len(report["parts"]),
                checks=[p["program"] for p in report["parts"] if p["status"]!="match"],
                matched_s=report.get("sound",{}).get("matched_s")),ensure_ascii=False),flush=True)
    if a.approved_sources:
        need(report.get("sources") and all(t["src"] for t in report["parts"]),"存在画面缺口，不替剪，请用分镜或结构迁移")
        from conformplan import create
        info=create(a.id,root,report,a.type,headroom_db=a.headroom_db,reuse=a.reuse_version)
        save(folder/"plan.json",info)
        print(json.dumps({k:info[k] for k in ("project","frames","fps","seconds")},ensure_ascii=False))
    return 0
