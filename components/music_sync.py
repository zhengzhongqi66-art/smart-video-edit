"""Local, bounded score following. No music synthesis or network access."""
from collections import defaultdict, deque
import csv
import subprocess
import numpy as np


def melody(path,track=None):
    try:
        import mido
    except ImportError as e:
        raise ValueError("仅 MIDI 分析需要可选依赖 mido；可改用已校准的同步表") from e
    score=mido.MidiFile(path)
    if score.type==2 or score.ticks_per_beat<=0:
        raise ValueError("只支持共享拍时钟的 MIDI 0/1")
    rows=[]
    for idx,tr in enumerate(score.tracks):
        tick=0
        pending=defaultdict(deque)
        for msg in tr:
            tick+=msg.time
            if msg.type not in ("note_on","note_off") or msg.channel==9:
                continue
            key=(msg.channel,msg.note)
            if msg.type=="note_on" and msg.velocity:
                pending[key].append(tick)
            elif pending[key]:
                start=pending[key].popleft()
                if tick>start:
                    rows.append((start/score.ticks_per_beat,msg.note,tick/score.ticks_per_beat,idx))
    if not rows:
        raise ValueError("没有完整的有音高音符")
    if track is None:
        track=max({r[3] for r in rows},key=lambda t:np.median([r[1] for r in rows if r[3]==t]))
    if not any(r[3]==track for r in rows):
        raise ValueError("指定轨道无音符")
    return sorted(rows),track


def play_order(notes, spans):
    """Rebuild the performed sequence from reviewed half-open beat intervals."""
    if not spans:
        return notes
    last=max(n[2] for n in notes)
    cursor=0
    out=[]
    for lo,hi in spans:
        if not 0<=lo<hi<=last or len(out)+len(notes)>500000:
            raise ValueError("反复范围超出乐谱或展开过长")
        out.extend((cursor+s-lo,p,cursor+min(end,hi)-lo,tr)
                   for s,p,end,tr in notes if lo<=s<hi)
        cursor+=hi-lo
    if not out:
        raise ValueError("反复区间没有音符")
    return out


def features(path,start,seconds):
    cmd=["ffmpeg","-v","error","-protocol_whitelist","file,pipe","-ss",str(start),"-i",str(path),
         "-t",str(seconds),"-map","0:a:0","-ac","1","-ar","8000","-f","s16le","pipe:1"]
    x=np.frombuffer(subprocess.check_output(cmd),"<i2")
    if len(x)<seconds*8000-400 or np.max(np.abs(x.astype(float)),initial=0)<8:
        raise ValueError("演奏音轨不足或静音")
    windows=np.lib.stride_tricks.sliding_window_view(np.pad(x,800),1600)[::400]
    frequencies=440*2**((np.arange(30,99)-69)/12)*4096/8000
    chunks=[]
    for pos in range(0,len(windows),256):
        fft=abs(np.fft.rfft(windows[pos:pos+256]*np.hanning(1600),4096))
        chunks.append(np.stack([fft[:,round(f*.98):round(f*1.02)+1].max(1) for f in frequencies],1))
    a=np.vstack(chunks)
    a=(a/np.percentile(a,96,0).clip(100)**.55)**.8
    return a/(np.linalg.norm(a,axis=1,keepdims=True)+1e-6)


def follow(a,notes,track,start):
    first=min(r[0] for r in notes)
    length=max(r[2] for r in notes)-first
    n=len(a)
    if not .5<=length<=10000 or n*n>36000000:
        raise ValueError("片段过长或过短，请按乐句分段")
    # Normalise the reference to the measured duration. Keep only two cost rows.
    ref=np.zeros((n,69),dtype="f")
    def index(beat):
        return min(n-1,round((beat-first)*(n-1)/length))
    top={}
    for beat,p,end,tr in notes:
        if tr==track:
            top[beat]=max(top.get(beat,-1),p)
        for off,weight in ((0,1),(12,.46),(19,.19)):
            if 30<=p+off<99:
                ref[index(beat):index(end)+1,p+off-30]+=weight*(1 if tr==track else .65)
    ref/=np.linalg.norm(ref,axis=1,keepdims=True)+1e-6
    route=np.zeros((n,n),dtype=np.uint8)
    prev=np.full(n+1,np.inf)
    older=prev.copy()
    prev[0]=0
    for k in range(n):
        sim=np.einsum("ij,j->i",ref,a[k])
        choices=np.stack((prev[:-1],np.r_[np.inf,prev[:-2]]+.085,older[:-1]+.085))
        route[k]=choices.argmin(axis=0)
        older,prev=prev,np.r_[np.inf,choices.min(axis=0)+.66-sim]
    i=j=n
    path=[]
    while i and j:
        step=route[i-1,j-1]
        path.append((j-1,i-1,float(a[i-1]@ref[j-1])))
        i-=1+int(step==2)
        j-=1+int(step==1)
    q,t,c=np.asarray(path[::-1]).T
    if not top:
        raise ValueError("反复范围内没有指定旋律")
    events=[]
    for b,p in sorted(top.items()):
        sec=start+float(np.interp(index(b),q,t))/20
        if events and sec<=events[-1][0]:
            continue
        events.append([sec,p])
    return events,round(float(c.mean()),4)


def calibrated(path):
    events=[]
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or row[0].startswith("#"):
                continue
            if len(row)!=3:
                raise ValueError("同步表应为拍号位置、源秒、MIDI 音高")
            beat,sec,p=map(float,row)
            if not (np.isfinite(beat) and np.isfinite(sec) and sec>=0 and 0<=p<=127 and p.is_integer()
                    and (not events or sec>events[-1][0])):
                raise ValueError("同步表时间或音高无效")
            events.append([sec,int(p)])
    if not events:
        raise ValueError("空同步表")
    return events
