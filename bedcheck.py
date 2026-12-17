"""Local multiband continuity checks. Measurements only, no stem recognition or repairs."""
import json
import math
import os
from pathlib import Path
import subprocess as sp

import numpy as np

from inventory import FORMATS, _redirected
from pipeline import need


RATE = 48000
HOP = RATE//10
BLOCK = 10
FLOOR = -110.
# 10 Hz bins. Narrow low/mid bands prevent a strong foreground from hiding a
# weaker sustained component; retain the top octave for codec/filter changes.
BINS = np.unique(np.r_[np.arange(0,21,2),np.rint(np.geomspace(20,2300,57))]).astype(int)
EDGES = np.r_[BINS*10,RATE//2]
HANN = np.hanning(HOP).astype(np.float32)
NORMALIZE = 2 / (HOP * float(HANN@HANN))
METHOD = ("48 kHz stereo, M=(L+R)/2 S=(L-R)/2; 100 ms Hann power bands 0–24 kHz. "
          "Compare on the video clock with ±100 ms tolerance; compensate at most 2.5 dB of common gain. "
          "Require sustained differences, not single transients.")
LIMITS = ("只定位连续的频带、立体声宽度或电平变化，不能识别曲目、断言缺失音乐或代替听审。"
          "编码低通、声道折叠、音效及对白差异也会触发；同频掩蔽、等能量替换、极短断点和低于噪声门的声音可能漏检。"
          "区间为 0.1 秒粒度的疑点核心，不是精确剪口；未匹配时长按无信号比较，不补写音频。")
LOCAL = ["-protocol_whitelist","file,pipe","-format_whitelist",FORMATS]


def _local_path(path):
    name = str(path)
    need(not name.startswith(("//","\\\\")) and ":" not in name[len(Path(name).drive):]
         and ".." not in Path(name).parts,
         "仅接受本机音视频文件")
    path = Path(path).absolute()
    if os.name=="nt":
        import ctypes
        need(ctypes.windll.kernel32.GetDriveTypeW(path.anchor)!=4, "不读取网络映射盘")
    # Windows can represent the same local temporary directory by its 8.3 alias.
    for part in (*reversed(path.parents),path):
        need(not _redirected(part.lstat()), "媒体路径不可重定向")
    need(path.is_file(), "媒体路径不可用")
    return path.resolve()


def _info(path):
    data = json.loads(sp.check_output(["ffprobe","-v","error",*LOCAL,"-show_entries",
           "stream=codec_type,start_time,duration,sample_rate,channels:format=duration",
           "-of","json",str(path)],stderr=sp.DEVNULL,timeout=60))
    video = next((s for s in data["streams"] if s["codec_type"]=="video"),None)
    sound = next((s for s in data["streams"] if s["codec_type"]=="audio"),None)
    principal = video or sound
    need(principal, "没有音视频轨道")
    duration = float(principal.get("duration",data.get("format",{}).get("duration",0)))
    need(math.isfinite(duration) and 0<duration<=3600,"需要 1 小时以内且时长明确的片段，请按章核对")
    origin = float(principal.get("start_time",0))
    offset = float(sound.get("start_time",origin))-origin if sound else 0.
    need(math.isfinite(offset) and abs(offset)<=3600, "音轨时钟不可核实")
    return dict(duration=duration, sound=bool(sound),channels=int(sound["channels"]) if sound else 0,
                sample_rate=int(sound["sample_rate"]) if sound else None,origin_s=round(offset,6))


def _db(power):
    return (10*np.log10(np.maximum(power,10**(FLOOR/10)))).astype(np.float32)


def _energy(signal):
    # Shape: [short windows, M/S, samples]. No downmix before the side measurement.
    pair = signal.reshape(-1,HOP,2)
    ms = np.stack((pair[:,:,0]+pair[:,:,1],pair[:,:,0]-pair[:,:,1]),axis=1)*.5
    ms *= HANN
    bins = np.abs(np.fft.rfft(ms,axis=2))**2
    bins[:,:,[0,-1]] *= .5
    bands = np.add.reduceat(bins,BINS,axis=2)*NORMALIZE
    return _db(bands),_db(bands.sum(axis=2)),_db(bands.sum(axis=(1,2)))


def _features(path,profile,n):
    band = np.full((n,2,len(BINS)),FLOOR,dtype=np.float32)
    channels = np.full((n,2),FLOOR,dtype=np.float32)
    level = np.full(n,FLOOR,dtype=np.float32)
    if not profile["sound"]:
        return band,channels,level
    total = round(profile["duration"]*RATE)
    start = round(profile["origin_s"]*RATE)
    cmd = ["ffmpeg","-nostdin","-v","error","-xerror","-threads","2",*LOCAL,
           "-i",str(path),"-map","0:a:0","-vn","-sn","-dn","-ac","2","-ar",str(RATE),
           "-f","f32le","pipe:1"]
    # Read at most one second of PCM at a time. Account for negative or delayed
    # track starts explicitly; decoded AAC padding past the video is discarded.
    with sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.DEVNULL) as proc:
        try:
            skip = max(0,-start)
            while skip:
                data = proc.stdout.read(min(skip,RATE)*8)
                need(data and len(data)%8==0, "轨道早于画面且没有可比较样本")
                skip -= len(data)//8
            first = max(0,start)//HOP
            pad = max(0,start)%HOP
            decoded = 0
            for i in range(first,math.ceil(total/HOP),BLOCK):
                count = min(HOP*BLOCK,total-i*HOP)
                if count<=pad:
                    break
                data = proc.stdout.read((count-pad)*8)
                if not data:
                    break
                need(len(data)%8==0, "浮点音频解码长度异常")
                raw = np.frombuffer(data,dtype="<f4").reshape(-1,2)
                need(np.isfinite(raw).all(),"浮点音频采样异常")
                decoded += len(raw)
                m = math.ceil((len(raw)+pad)/HOP)
                block = np.zeros((m*HOP,2),dtype=np.float32)
                block[pad:pad+len(raw)] = raw
                pad = 0
                band[i:i+m],channels[i:i+m],level[i:i+m] = _energy(block)
            while proc.stdout.read(RATE*8):
                pass
            need(proc.wait()==0 and (decoded or start>=total),"未解码到可比较的音轨")
        finally:
            if proc.poll() is None:
                proc.kill()
    return band,channels,level


def _near(x):
    y=x.copy()
    np.maximum(y[1:],x[:-1],out=y[1:])
    np.maximum(y[:-1],x[1:],out=y[:-1])
    return y


def _persistent(mask):
    """Only retain cells supported by >=4 of five windows in the SAME band."""
    if len(mask)<5:
        return np.zeros_like(mask)
    count = np.zeros_like(mask[:-4],dtype=np.uint8)
    for j in range(5):
        count += mask[j:j+len(count)]
    passed = count>=4
    keep = np.zeros_like(mask)
    for j in range(5):
        keep[j:j+len(passed)] |= passed
    return keep & mask


def _deficit(target,actual,mix):
    # Test each occupied frequency band, including a narrow low-level bed.
    active = target>=np.maximum(-62.,mix[:,None,None]-35)
    loss = target-_near(actual)
    moderate = active & (loss>=6.5)
    broad = moderate.sum(axis=2,keepdims=True)>=3
    return _persistent(active & ((loss>=10)|(moderate & broad)))


def _regions(mask):
    rows=np.flatnonzero(mask)
    for group in np.split(rows,np.flatnonzero(np.diff(rows)>2)+1):
        if len(group)>=4:
            yield int(group[0]),int(group[-1])+1


def _measure(ref,out,duration):
    x,xc,xmix=ref
    y,yc,ymix=out
    common=(xmix>-55)&(ymix>-55)
    raw_gain=float(np.median(ymix[common]-xmix[common])) if common.any() else None
    gain=float(np.clip(raw_gain or 0.,-2.5,2.5))
    down=_deficit(x,y-gain,xmix)
    up=_deficit(y,x+gain,ymix)
    lower=down.any(axis=2)
    higher=up.any(axis=2)
    silent=_persistent((xmix>-55)&(_near(ymix)<-68))
    added=_persistent((ymix>-55)&(_near(xmix)<-68))
    side=_persistent((xc[:,1]>=np.maximum(-60.,xmix-33)) &
                     (xc[:,1]+gain-_near(yc[:,1])>=9))
    attenuation=_persistent((xmix>-55)&(xmix+gain-_near(ymix)>=7))
    switched=(lower & higher).any(axis=1)
    masks=[("output_silence",silent),("unexpected_output_audio",added),
           ("mix_level_loss",attenuation),("side_loss",side),
           ("spectral_change",switched),("mid_band_loss",lower[:,0]),
           ("side_band_loss",lower[:,1]),("band_gain",higher.any(axis=1))]
    risks=[]
    covered=np.zeros(len(xmix),dtype=bool)
    for kind,mask in masks:
        for a,b in _regions(mask & ~covered):
            covered[a:b]=True
            row=dict(program=[a/10,round(min(b/10,duration),6)],kind=kind,
                     reference_mix_dbfs=round(float(np.median(xmix[a:b])),2),
                     output_mix_dbfs=round(float(np.median(ymix[a:b])),2))
            selected = up if kind in ("band_gain","unexpected_output_audio") else down
            counts=selected[a:b].sum(axis=0)
            if kind=="side_loss":
                counts[0]=0
            if counts.max()>0:
                channel,k=np.unravel_index(int(counts.argmax()),counts.shape)
                row.update(channel="mid" if channel==0 else "side",band_hz=[int(EDGES[k]),int(EDGES[k+1])],
                           band_delta_db=round(float(np.median(y[a:b,channel,k]-x[a:b,channel,k])),2))
            if kind=="side_loss":
                row["side_delta_db"]=round(float(np.median(yc[a:b,1]-xc[a:b,1])),2)
            risks.append(row)
    return dict(risks=sorted(risks,key=lambda r:r["program"][0]),
                median_mix_delta_db=round(raw_gain,3) if raw_gain is not None else None,
                comparison_gain_db=round(gain,3),common_active_s=int(common.sum())/10)


def compare_bed(reference:Path,output:Path):
    """Return evidence intervals only. Inputs and samples never appear in the report."""
    paths=[_local_path(reference),_local_path(output)]
    ref,out=map(_info,paths)
    seconds=max(ref["duration"],out["duration"])
    n=math.ceil(seconds*10)
    data=_measure(_features(paths[0],ref,n),_features(paths[1],out,n),seconds)
    for row in data["risks"]:
        if row["kind"]=="output_silence" and not out["sound"]:
            row["kind"]="missing_output_audio"
    return dict(method=METHOD,limitations=LIMITS,reference=ref,output=out,rate=RATE,
                window_s=.1,numeric_floor_dbfs=FLOOR,active_floor_dbfs=-62,
                short_comparison=n<5,**data)
