"""Fixed-clock technical comparison only; no judgment, edits or source selection."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import subprocess as sp

import numpy as np

import conform
import delivery
from pipeline import ROOT, clock, digest, ident, local, motion, need, read
from voicealign import _decode  # conform.audio at 4 kHz, trimming padding and retaining PTS origin


RATE = conform.RATE
THRESHOLD = .85


def _stats(values):
    n = len(values)
    low = int(np.count_nonzero(values < THRESHOLD))
    return dict(samples=n, mean=round(float(np.mean(values,dtype=np.float64)),7) if n else None,
                below_085=low, below_085_ratio=round(low/n,7) if n else None)


def _dots(x,y):
    return np.einsum("ij,ij->i", x,y).clip(-1,1)


def _video(x,y,hz,result,neighbors=False):
    n = min(len(x),len(y))
    need(n>0 and np.isfinite(x).all() and np.isfinite(y).all(), "没有可用的画面样本")
    scores = _dots(x[:n],y[:n])
    frame_rate = result["canvas"][2]
    weakest = None
    if n >= hz:
        sums = np.r_[0,np.cumsum(scores,dtype=np.float64)]
        i = int(np.argmin(sums[hz:]-sums[:-hz]))
        weakest = dict(program_s=[round(i/hz,6),round((i+hz)/hz,6)],sample_range=[i,i+hz],
                       **_stats(scores[i:i+hz]))
    sections = []
    for row in result["segments"]:
        a,b = row["offset"],row["offset"]+row["frames"]
        first,last = [(t*hz + frame_rate-1)//frame_rate for t in (a,b)]
        vals = scores[first:last]
        sections.append(dict(id=ident(row["id"]),program_s=[round(a/frame_rate,6),round(b/frame_rate,6)],
                             movie_frames=[a,b],expected_samples=last-first,**_stats(vals)))
    data = dict(hz=hz, method="same_time_centered_luma_dot", threshold=THRESHOLD,
                reference_samples=len(x),movie_samples=len(y),unpaired_reference=len(x)-n,
                unpaired_movie=len(y)-n,weakest_1s=weakest,segments=sections,**_stats(scores))
    if neighbors:
        data["diagnostics"] = {
            "movie_one_sample_earlier":_stats(_dots(x[1:n],y[:n-1])),
            "movie_one_sample_later":_stats(_dots(x[:n-1],y[1:n]))}
    return data


def _correlation(x,y):
    if not len(x):
        return None
    a,b = (s.astype(np.float64)-s.mean(dtype=np.float64) for s in (x,y))
    denom = np.linalg.norm(a)*np.linalg.norm(b)
    if denom<=len(x)*1e-12:
        return None
    return round(float(np.clip(a@b/denom,-1,1)),7)


def _lag(x,y):
    """Diagnostic only. Positive delay means the movie signal is later."""
    pad = RATE//10
    if len(x) < RATE//2 or min(x.std(),y.std())<1e-6:
        return None
    a = x[pad:-pad].astype(np.float32)
    a = a-a.mean()
    width = len(a)
    corr = np.correlate(y.astype(np.float32),a,"valid")
    z = y.astype(np.float64)
    def sums(data):
        q = np.r_[0,np.cumsum(data)]
        return q[width:]-q[:-width]
    energy = np.maximum(0,sums(z*z)-sums(z)**2/width)
    denom = np.sqrt(energy)*np.linalg.norm(a)
    scores = np.divide(corr,denom,out=np.zeros_like(denom),where=denom>width*1e-12)
    winner = int(np.argmax(scores))
    peak = float(scores[winner])
    # Don't invent a unique delay for periodic tones, silence or unrelated speech.
    outside = scores[np.abs(np.arange(len(scores))-winner)>4]
    unique = peak>.4 and np.max(outside)<peak-.003 and 0<winner<len(scores)-1
    return dict(search_ms=100, movie_delay_ms=round((winner-pad)*1000/RATE,3) if unique else None,
                diagnostic_correlation=round(min(1.,peak),7),reliable=bool(unique))


def _audio(x,start_x,y,start_y,limit):
    a = max(0,start_x,start_y)
    b = min(limit,start_x+len(x),start_y+len(y))
    n = max(0,b-a)
    left = x[a-start_x:a-start_x+n]
    right = y[a-start_y:a-start_y+n]
    same = _correlation(left,right)
    status = "measured" if same is not None else "no_overlap" if not n else "constant_or_silent"
    return dict(status=status,hz=RATE,reference_origin_s=start_x/RATE,movie_origin_s=start_y/RATE,
                compared_samples=n,program_s=[a/RATE,b/RATE] if n else None,
                unpaired_video_clock_s=(limit-n)/RATE,pearson_same_time=same,
                lag_diagnostic=_lag(left,right))


def _sample_peak(movie):
    """Do not downmix, resample or limit. AAC may decode above digital full scale."""
    cmd = ["ffmpeg","-nostdin","-v","error","-xerror","-protocol_whitelist","file,pipe",
           "-i",str(movie),"-map","0:a:0","-vn","-sn","-dn","-c:a","pcm_f32le","-f","f32le","pipe:1"]
    peak = 0.
    count = over = 0
    with sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.DEVNULL) as proc:
        try:
            while True:
                chunk = proc.stdout.read(1<<20)
                if not chunk:
                    break
                samples = np.abs(np.frombuffer(chunk,dtype="<f4"))
                need(np.isfinite(samples).all(), "浮点解码异常")
                count += len(samples)
                over += int(np.count_nonzero(samples>1.))
                peak = max(peak,float(samples.max()))
            need(proc.wait()==0 and count>0, "成片声音解码失败")
        finally:
            if proc.poll() is None:
                proc.kill()
    return dict(method="ffmpeg_native_f32_all_channels",true_peak=False,channel_samples=count,
                linear=round(peak,9),dbfs=round(20*math.log10(peak),5) if peak else None,
                above_full_scale_samples=over)


def _gaps(project,seconds):
    rows = project["conform"].get("timing",{}).get("gaps")
    if rows is None:
        return dict(source="not_provided",program_s=None,seconds=None)
    need(isinstance(rows,list), "音轨缺口记录不完整")
    end,total = 0.,0.
    result = []
    for a,b in rows:
        need(all(type(t) in (float,int) and math.isfinite(t) for t in (a,b))
             and end<=a<b<=seconds+1/48000, "项目音轨缺口越界或重叠")
        result.append([a,b])
        end,total = b,total+b-a
    return dict(source="snapshot_conform_timing",program_s=result,seconds=round(total,7))


def _output(pid,version,name):
    root = ROOT/".local"/"comparisons"
    need(root.resolve()==root, "报告目录不能重定向")
    if name is None:
        name = f"{pid}-{version}-{clock()}.json"
    need(isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,137}\.json",name),
         "仅接受新报告名 NAME.json")
    out = root/name
    need(not re.fullmatch(r"(?i:con|aux|nul|prn|com[0-9]|lpt[0-9])\.json",name)
         and out.resolve()==out and not out.exists() and not out.is_symlink(), "报告已存在或路径不安全")
    return out


def compare(pid,version,reference,*,out=None,neighbors=False):
    """Calculate on the named finished version only. Never use the mutable draft."""
    pid,version = ident(pid),ident(version)
    dst = _output(pid,version,out)
    folder = ROOT/"projects"/pid
    base = folder/"versions"/version
    movie = base/"movie.mp4"
    need(all(p.resolve()==p for p in (base,movie,base/"result.json",base/"project.json")),
         "项目或版本路径不可重定向")
    reference = str(reference)
    need(Path(reference).suffix.lower() in motion.VIDEO, "需要指定本地视频")
    path = local(Path.cwd(),reference)
    need(path==Path.cwd()/reference and path!=movie, "不接受重定向或成片本身作为参考")
    audit = delivery.verify(folder,version)
    result = read(base/"result.json")
    need(result["only"] is None and result["global_offset"]==0, "整片复测不接受局部版本")
    need(audit["technical"]=="pass" and result["sha256"]==audit["sha256"]
         and digest(base/"project.json")==result["sidecars"]["project.json"], "版本快照发生变化")
    project = read(base/"project.json")
    sha = digest(path)
    need(project.get("conform",{}).get("reference_sha256")==sha, "参考摘要不属于指定版本")
    vinfo = conform._profile(path)
    hz = max(12,min(round(vinfo["fps"]),30))
    video = _video(conform.lum(path,hz),conform.lum(movie,hz),hz,result,neighbors)
    movie_seconds = result["frames"]/result["canvas"][2]
    ref_seconds = vinfo["duration"]
    limit = round(min(ref_seconds,movie_seconds)*RATE)
    if vinfo["audio"] and audit["sound"]:
        x,start_x = _decode(path,reference=True)
        y,start_y = _decode(movie,reference=True)
        sound = _audio(x,start_x,y,start_y,limit)
    else:
        sound = dict(status="missing_track",hz=RATE,pearson_same_time=None,compared_samples=0,
                     lag_diagnostic=None,program_s=None)
    from bedcheck import compare_bed
    sound["bed"]=compare_bed(path,movie)
    sound.update(reference_present=vinfo["audio"],movie_present=audit["sound"],
                 planned_gaps=_gaps(project,movie_seconds),
                 movie_sample_peak=_sample_peak(movie) if audit["sound"] else None)
    need(digest(path)==sha and digest(movie)==result["sha256"] and
         digest(base/"project.json")==result["sidecars"]["project.json"] and
         read(base/"result.json")==result, "复测中输入改变，不保存报告")
    report = dict(schema="technical-comparison/v1",project_id=pid,version=version,
                  measured_utc=datetime.now(timezone.utc).isoformat(),technical="verified",
                  human_review="not_performed",reference_sha256=sha,movie_sha256=result["sha256"],
                  reference_s=ref_seconds,movie_s=movie_seconds,delta_ms=round((movie_seconds-ref_seconds)*1000,4),
                  video=video,audio=sound,report=dst.relative_to(ROOT).as_posix())
    body = json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)
    dst.parent.mkdir(exist_ok=True,parents=True)
    with dst.open("x",encoding="utf8",newline="\n") as f:
        f.write(body+"\n")
    return report


def cli(argv):
    p = argparse.ArgumentParser(prog="director.cmd compare",description="仅做定点技术复测，不替代审片")
    p.add_argument("project")
    p.add_argument("version")
    p.add_argument("reference")
    p.add_argument("--out",help=".local/comparisons 下的新报告名 NAME.json")
    p.add_argument("--neighbors",action="store_true",help="分列 ±1 采样帧诊断，不调整主指标")
    args = p.parse_args(argv)
    try:
        data = compare(args.project,args.version,args.reference,out=args.out,neighbors=args.neighbors)
        print(json.dumps(data,ensure_ascii=False,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,IndexError,ArithmeticError,sp.SubprocessError) as exc:
        msg = str(exc)
        if not isinstance(exc,ValueError) or any(t in msg for t in ("/","\\",":","：")):
            msg = "指定快照、参考或媒体数据未能核实，复测未完成"
        print(json.dumps(dict(error=msg),ensure_ascii=False))
        return 2
