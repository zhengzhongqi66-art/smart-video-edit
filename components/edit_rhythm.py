"""Measure audio dynamics and fit ordered footage to optional, authored event windows."""
import subprocess as sp
import numpy as np

from components.drivers import sound_features
from motion import FF
from pipeline import need


def listen(path,n,fps,*,measured=False):
    """One normalization over the entire stereo master, including rests. No BPM/pitch claim."""
    need(0<n<=fps*1200,"整轨需在 20 分钟内")
    samples = n*(48000//fps)
    cmd = FF+["-protocol_whitelist","file,pipe","-i",str(path),"-map","0:a:0","-vn","-ac","2",
              "-af",f"aresample=48000,atrim=end_sample={samples+(48000 if measured else 0)}","-f","f32le","pipe:1"]
    raw = sp.check_output(cmd)
    pcm = np.frombuffer(raw,dtype="<f4")
    if measured:
        # Compressed containers can count encoder delay as audio. Trust decoded full frames.
        available = pcm.size//2
        need(abs(available-samples)<4800,"整轨解码时长与媒体清单相差过大")
        n = min(n,available//(48000//fps))
        samples = n*(48000//fps)
        need(n>0,"整轨不足一帧")
        pcm = pcm[:2*samples]
    need(pcm.size==samples*2 and np.isfinite(pcm).all(),"整轨缺样或异常，不补音")
    need(float(abs(pcm).max())>.0001,"整轨无可分析信号")
    bands = sound_features(pcm,fps)
    envelope = .68*bands["level"]+.19*bands["bass"]+.13*bands["air"]
    radius = min(fps//3,(n-1)//2)
    smoothed = np.convolve(np.pad(envelope,radius,mode="edge"),np.ones(2*radius+1)/(2*radius+1),"valid")
    lo,hi = np.quantile(smoothed,[.12,.92])
    # Do not inflate a steady bed or silence into a false crescendo.
    drive = (np.clip((smoothed-lo)/(hi-lo),0,1) if hi-lo>.1 else smoothed*.6)
    # A spectral peak in a long decaying note is not sufficient reason to cut.
    change = np.maximum.reduce([np.diff(bands[k],prepend=0.) for k in ("level","bass","mid","air")])
    events = np.flatnonzero((bands["onset"]>0) & (change>.055)).tolist()
    if measured:return drive,events,available/48000
    return drive,events


def allocate(lengths,n,windows,pulses,drive,fps,marks=()):
    """Choose real edits by global cost, never by silently extending, reordering or looping footage."""
    need(lengths and sum(lengths)>=n,"镜头可用时长不足，不定格、循环或截断主轨")
    if len(lengths)==1:return [0,n],[]
    minimum = round(.65*fps)
    count = len(lengths)
    need(min(lengths)>=minimum and n>=count*minimum,"镜头过密或单镜头不足 0.65 秒")
    edges = {f for window in windows for f in window}
    accents = set(pulses)
    points = set(marks)
    # Allocate shorter shots in louder passages; protect the first reading interval of each window.
    mass = np.r_[0,np.cumsum(.75+.65*drive)]
    stride = mass[-1]/count
    choices = sorted(edges|accents|points)
    previous = {0:0.}
    back = []
    for i,limit in enumerate(lengths,1):
        lo = max(i*minimum,n-sum(lengths[i:]))
        hi = min(n-(count-i)*minimum,sum(lengths[:i]))
        ideal = int(np.searchsorted(mass,i*stride))
        candidates = {lo,hi,min(hi,max(lo,ideal))}
        candidates.update(f for f in choices if lo<=f<=hi and abs(f-ideal)<=3*fps)
        # Preserve reachability even with short clips far from any accent.
        candidates.update((max(lo,min(hi,min(previous)+minimum)),min(hi,max(previous)+limit)))
        costs,trace = {},{}
        for f in sorted(candidates):
            options = [(cost+.85*((mass[f]-mass[p])/stride-1)**2,p) for p,cost in previous.items()
                       if minimum<=f-p<=limit]
            if not options:continue
            cost,parent = min(options)
            penalty = 0 if f==n else (.4 if any(0<f-a<fps*.4 for a,_ in windows) else 0)
            cost += .65*((mass[f]-i*stride)/stride)**2+penalty
            costs[f] = cost-.24*(f in accents)-.21*(f in edges)-.18*(f in points)
            trace[f] = parent
        need(costs,"没有满足长度约束的切点组合")
        previous = costs
        back.append(trace)
    result = [n]
    for trace in reversed(back):result.append(trace[result[-1]])
    result.reverse()
    return result,[dict(frame=f,onset=f in accents,boundary=f in edges,mark=f in points,
                        energy=round(float(drive[f]),4)) for f in result[1:-1]]
