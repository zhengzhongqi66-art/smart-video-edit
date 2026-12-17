"""Local media -> frame indices and frozen scalar scene controls. No model inference."""
from contextlib import ExitStack
import subprocess as sp

import cv2 as cv
import numpy as np

import motion
from components.scene import Track
from pipeline import need, key


def indices(layer,n):
    """Source offsets on the composition fps grid, after the source in-point."""
    keys=layer["time_map"]
    need(isinstance(keys,list) and 2<=len(keys)<=n<=4096,"变速需要完整的分段关键帧")
    track=Track(keys,n,{},(0,32767))
    need(track.frames[0]==track.values[0]==0 and track.frames[-1]==n-1 and
         all(type(v) is int for v in track.values) and
         all(a<=b for a,b in zip(track.values,track.values[1:])) and
         set(track.curves)<={"linear","smooth"},"变速须从双零开始，连续向前或定格，覆盖末帧")
    return [round(track.at(i)) for i in range(n)]


def remapped(movie,table):
    k=-1
    for target in table:
        while k<target:
            image=next(movie)
            k+=1
        yield image


def sound_features(pcm,fps):
    """Stereo power, no phase cancellation. Values normalized per clip, not dB readings."""
    hop=48000//fps
    samples=pcm.reshape(-1,hop,2)
    rms=np.sqrt(np.mean(samples**2,axis=(1,2)))
    window=np.hanning(hop)[None,:,None]
    power=np.empty((len(samples),hop//2+1),dtype=np.float32)
    for i in range(0,len(samples),128):
        spec=np.abs(np.fft.rfft(samples[i:i+128]*window,axis=1))**2
        power[i:i+128]=spec.mean(axis=2)/(hop*hop)
    freqs=np.fft.rfftfreq(hop,1/48000)
    def norm(values):
        peak=max(float(values.max()),1e-4)
        return np.where(values<1e-5,0,values/peak).clip(0,1)
    features={"level":norm(rms)}
    for name,lo,hi in [("bass",35,220),("mid",220,2500),("air",2500,16000)]:
        features[name]=norm(np.sqrt(power[:,(freqs>=lo)&(freqs<hi)].sum(axis=1)))
    # Positive spectral flux with a local threshold and a short refractory window.
    mag=np.sqrt(power)
    flux=np.maximum(0,np.diff(mag,axis=0,prepend=np.zeros_like(mag[:1]))).sum(axis=1)
    pulse=np.zeros_like(flux)
    last=-fps
    for i,v in enumerate(flux):
        window=flux[max(0,i-fps//3):i+fps//3+1]
        attack=(i==0 or rms[i-1]<1e-4) and rms[i]>=.002
        peak=v>max(.002,np.median(window)*2) and v==max(flux[max(0,i-1):i+2])
        if (attack or peak) and i-last>=round(.12*fps):
            pulse[i]=1
            last=i
    features["onset"]=pulse
    return features


def analyze(path,start,n,fps):
    need(1<=n<=4096 and fps in (24,25,30) and start>=0,"声音分析区间无效")
    cmd=motion.FF+["-ss",str(start),"-protocol_whitelist","file,pipe","-i",str(path),
        "-map","0:a:0","-vn","-ac","2","-ar","48000","-t",str(n/fps),"-f","f32le","pipe:1"]
    raw=sp.check_output(cmd)
    need(len(raw)==n*(48000//fps)*8,"音频采样不足，不补零、不移动入点")
    pcm=np.frombuffer(raw,dtype="<f4")
    need(np.isfinite(pcm).all(),"声音样本非有限值")
    return sound_features(pcm,fps)


def track(images,roi):
    """Track first-frame corners using LK in both directions and robust similarity fitting."""
    x,y,w,h=roi
    need(all(type(v) is int for v in roi) and min(x,y)>=0 and min(w,h)>=12,"跟踪框需要源像素整数坐标")
    center=np.array([x+w/2,y+h/2,1.])
    opts=dict(winSize=(21,21),maxLevel=3)
    for i,image in enumerate(images):
        gray=cv.cvtColor(np.asarray(image),cv.COLOR_RGB2GRAY)
        height,width=gray.shape
        if not i:
            need(x+w<=width and y+h<=height,"跟踪框超出源画面")
            mask=np.zeros_like(gray)
            mask[y:y+h,x:x+w]=255
            points=cv.goodFeaturesToTrack(gray,120,.012,4,mask=mask)
            need(points is not None and len(points)>=6,"跟踪框纹理不足，请重选")
            origin=points.copy()
            minimum=max(5,round(len(points)*.2))
            yield center[0],center[1],1.
        else:
            msg=f"第 {i} 帧跟踪丢失，请缩短区间或重选框"
            after,status,err=cv.calcOpticalFlowPyrLK(prev,gray,points,None,**opts)
            back,rev,_=cv.calcOpticalFlowPyrLK(gray,prev,after,None,**opts)
            good=((status*rev).ravel()!=0)&(np.linalg.norm(back-points,axis=2).ravel()<1.5)&(err.ravel()<30)
            need(good.sum()>=minimum,msg)
            m,inliers=cv.estimateAffinePartial2D(origin[good],after[good],method=cv.RANSAC,ransacReprojThreshold=2.5)
            need(m is not None and inliers.sum()>=max(minimum,.55*good.sum()),msg)
            keep=inliers.ravel().astype(bool)
            origin=origin[good][keep]
            points=after[good][keep]
            cx,cy=m@center
            scale=float(np.hypot(*m[:,0]))
            need(0<=cx<width and 0<=cy<height and .25<=scale<=4,msg)
            yield cx,cy,scale
        prev=gray


def follow(layer,assets,canvas,n,roi):
    """Measure the actual decoded clock, not an authored motion path."""
    w,h,fps=canvas
    width,height=assets[layer["src"]]["dims"]
    zoom=min(w/width,h/height)
    with ExitStack() as stack:
        read=motion.source(layer,assets,fps,n,stack)
        xy=np.array(list(track((read(i) for i in range(n)),roi)))
    return dict(dx=(xy[:,0]-xy[0,0])*zoom,dy=(xy[:,1]-xy[0,1])*zoom,extent=xy[:,2])


def signature(seg,canvas,assets,audio,offset):
    scene=seg["scene"]
    inputs=scene["inputs"]
    source={}
    if "roi" in inputs:
        layer=seg["layers"][0]
        need(layer.get("fit")=="contain" and layer.get("name") not in scene["nodes"] and
             set(layer)<={"kind","name","fit","src","start","time_map"} and layer["kind"]=="media",
             "跟踪底片必须是整段等比原图")
        source["picture"]=[layer,assets[layer["src"]]["sha256"],inputs["roi"]]
    if inputs.get("sound"):
        need(audio and not seg.get("sound"),"声音驱动必须对应原分析整轨")
        source["audio"]=[assets[audio["src"]]["sha256"],audio.get("start",0),offset]
    need(source,"缺少控制轨来源")
    expected=(["dx","dy","extent"] if "roi" in inputs else [])+(
        ["level","bass","mid","air","onset"] if inputs.get("sound") else [])
    need(inputs["channels"]==expected,"来源与控制轨不匹配")
    return key([canvas,seg["frames"],source,{k:scene["controls"][k] for k in inputs["channels"]}])


def bake(seg,canvas,assets,audio=None,offset=0,roi=None,sound=False):
    scene=seg["scene"]
    n=seg["frames"]
    need(1<=n<=4096 and "inputs" not in scene,"请为新场景选择有效分析窗口")
    inputs={}
    channels={}
    if roi is not None:
        inputs["roi"]=roi
        channels.update(follow(seg["layers"][0],assets,canvas,n,roi))
    if sound:
        need(audio,"没有可分析的已确认整轨")
        inputs["sound"]=True
        channels.update(analyze(assets[audio["src"]]["path"],audio.get("start",0)+offset/canvas[2],n,canvas[2]))
    controls=scene.setdefault("controls",{})
    need(controls.keys().isdisjoint(channels),"不能覆盖已有控制轨")
    controls.update({k:[[i,round(float(v),6)] for i,v in enumerate(values)] for k,values in channels.items()})
    scene["inputs"]=dict(inputs,channels=list(channels))
    scene["inputs"]["signature"]=signature(seg,canvas,assets,audio,offset)
