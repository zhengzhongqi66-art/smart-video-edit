"""Measure picture space on the compositor's source clock. No labels, tracking or AI."""
from pathlib import Path
from contextlib import closing
from editclock import overlaps
import subprocess as sp

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

from pipeline import local, need
from motion import FF, IMAGES, atmosphere


def intersection(first, second):
    x,y,w,h = first
    a,b,c,d = second
    l,t = max(x,a),max(y,b)
    return [l,t,max(0,min(x+w,a+c)-l),max(0,min(y+h,b+d)-t)]


def samples(path, start, fps, at, dims):
    """Same seek, reset and fps rounding as motion.frames. Pipe only selected small frames."""
    w,h = dims
    scale = min(1,480/max(w,h))
    width,height = max(1,round(w*scale)),max(1,round(h*scale))
    a,b = at
    if path.suffix.lower() in IMAGES:
        with Image.open(path) as f:
            im = ImageOps.exif_transpose(f).convert("RGB")
            need(im.size==tuple(dims),"图像朝向或尺寸与清单不符")
            return [a], np.asarray(im.resize((width,height),Image.Resampling.LANCZOS))[None]
    indices = sorted({a+round((b-a-1)*i/12) for i in range(13)})
    select = "+".join(f"eq(n,{i})" for i in indices)
    vf = (f"setpts=PTS-STARTPTS,fps={fps:.10f}:round=near,select='{select}',"
          f"scale={width}:{height}:flags=area")
    cmd = FF+["-threads","3","-ss",str(start),"-protocol_whitelist","file,pipe","-i",str(path),
              "-map","0:v:0","-an","-sn","-filter_threads","2","-vf",vf,"-vsync","0",
              "-frames:v",str(len(indices)),"-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    raw = sp.run(cmd,stdout=sp.PIPE,check=True).stdout
    need(len(raw)==len(indices)*height*width*3,"排版采样缺帧，不能用静帧代替")
    return indices,np.frombuffer(raw,np.uint8).reshape(len(indices),height,width,3)


def luminance(rgb):
    v = rgb.astype(np.float32)/255
    linear = np.where(v<=.04045,v/12.92,((v+.055)/1.055)**2.4)
    return linear @ np.array([.2126,.7152,.0722],np.float32)


class Field:
    """Canvas-aligned proxy. Use the worst sampled interval, not average legibility."""
    def __init__(self, rgb, rect):
        self.rect = rect
        gray = np.stack([cv.cvtColor(img,cv.COLOR_RGB2GRAY) for img in rgb]).astype(np.float32)/255
        self.light = luminance(rgb)
        detail = np.stack([abs(g-cv.GaussianBlur(g,(0,0),1.3)) for g in gray])
        surround = np.stack([abs(g-cv.GaussianBlur(g,(0,0),8)) for g in gray])
        self.edges = (detail>.045).astype(np.float32)
        self.changes = (np.abs(np.diff(rgb.astype(np.float32),axis=0)).mean(axis=3)/255
                        if len(rgb)>1 else np.zeros_like(gray))
        self.motion = float(self.changes.mean(axis=(1,2)).max())
        self.cuts = int((self.changes.mean(axis=(1,2))>.24).sum())
        self.moving_share = float((self.changes>.075).mean(axis=(1,2)).max())
        mass = (detail*2+surround).max(axis=0)+self.changes.max(axis=0)*.6+.003
        h,w = mass.shape
        self.centre = [float((np.arange(w)+.5)@mass.sum(axis=0)/mass.sum()/w),
                       float((np.arange(h)+.5)@mass.sum(axis=1)/mass.sum()/h)]
        self.cache = {}

    def read(self, rect):
        if tuple(rect) not in self.cache:
            x,y,w,h = self.rect
            a,b,c,d = rect
            need(intersection(rect,self.rect)==list(rect),"文字采样越出有效画面")
            _,rows,cols = self.light.shape
            u,v = (a-x)*cols/w,(b-y)*rows/h
            area = np.s_[:,int(v):int(np.ceil(v+d*rows/h)),int(u):int(np.ceil(u+c*cols/w))]
            # Per-frame tails prevent a brief white flash from disappearing in a dark average.
            lo,hi = np.quantile(self.light[area],[.02,.98],axis=(1,2))
            ink = (float(lo.min())+.05)/.05
            paper = 1.05/(float(hi.max())+.05)
            self.cache[tuple(rect)] = dict(color="#000000" if ink>=paper else "#ffffff",
                luma=[round(float(lo.min()),5),round(float(hi.max()),5)],
                contrast=round(max(ink,paper),3),
                texture=round(float(self.edges[area].mean(axis=(1,2)).max()),4),
                movement=round(float(self.changes[area].mean(axis=(1,2)).max()),4))
        return self.cache[tuple(rect)]


def probe(project, seg, item, at, overlay):
    w,h,fps = project["canvas"]
    base = seg["layers"][0]
    asset = project["assets"][base["src"]]
    path = local(Path.cwd(),asset["path"])
    start = base.get("start",0)
    indices,rgb = samples(path,start,fps,at,item["dims"])
    x,y,p,q = base.get("box",[0,0,w,h])
    iw,ih = item["dims"]
    scale = min(p/iw,q/ih)
    active = [round(x+(p-iw*scale)/2),round(y+(q-ih*scale)/2),round(iw*scale),round(ih*scale)]
    picture = Picture(rgb,active)
    metrics = dict(sample_frames=indices,source_start_s=start,active_picture=active,
                   centre=[round(c,4) for c in picture.centre],
                   peak_delta=round(picture.motion,4),large_changes=picture.cuts,
                   moving_share=round(picture.moving_share,4))
    if overlay:
        return picture,metrics
    # Exterior title cells sit on atmosphere, never score letterboxing as picture space.
    bg = atmosphere(round(480*w/max(w,h)),round(480*h/max(w,h)),seg["bg"],project["accent"])
    return Picture(np.asarray(bg)[None],[0,0,w,h]),metrics


class Picture(Field):
    """Distance to a strong contour over the entire window, in output pixels."""
    def __init__(self,rgb,rect):
        super().__init__(rgb,rect)
        _,h,w = self.light.shape
        # Include chromatic boundaries: equal luminance does not imply an empty area.
        contours = np.zeros((h,w),np.uint8)
        for frame in rgb:
            for channel in cv.split(frame):
                contours |= cv.Canny(cv.GaussianBlur(channel,(3,3),.75),65,135)
        distances = cv.distanceTransform(255-contours,cv.DIST_L2,5)
        self.distances = np.minimum(distances,w+h)*min(rect[2]/w,rect[3]/h)

    def read(self,rect):
        signal = super().read(rect)
        if "clearance_px" not in signal:
            x,y,w,h = self.rect
            a,b,c,d = rect
            rows,cols = self.distances.shape
            left,top = (a-x)*cols/w,(b-y)*rows/h
            patch = self.distances[int(top):int(np.ceil(top+d*rows/h)),int(left):int(np.ceil(left+c*cols/w))]
            signal["clearance_px"] = int(min(max(w,h),patch.min()))
        return signal


def fields(seg, windows, asset, canvas):
    """Decode once per shot, using motion.frames' exact seek and fps filter, never its letterbox."""
    width,height,fps = canvas
    path = asset["path"]
    iw,ih = asset["dims"]
    z = min(width/iw,height/ih)
    rect = [round((width-iw*z)/2),round((height-ih*z)/2),round(iw*z),round(ih*z)]
    scale = min(1,360/max(iw,ih))
    w,h = max(1,round(iw*scale)),max(1,round(ih*scale))
    if path.suffix.lower() in IMAGES:
        with Image.open(path) as raw:
            rgb = np.asarray(ImageOps.exif_transpose(raw).convert("RGB").resize((w,h),Image.Resampling.LANCZOS))
        for a,_ in windows:yield [a],Picture(rgb[None],rect)
        return
    indices = [sorted(set(np.linspace(a,b-1,min(17,b-a),dtype=int).tolist())) for a,b in windows]
    # A short expression regardless of timeline length: decode downsized frames, keep only probes.
    vf = f"setpts=PTS-STARTPTS,fps={fps:.10f}:round=near,scale={w}:{h}:flags=area"
    last = indices[-1][-1]
    cmd = FF+["-threads","3","-ss",str(seg["layers"][0].get("start",0)),
              "-protocol_whitelist","file,pipe","-i",str(path),"-map","0:v:0","-an","-sn",
              "-filter_threads","2","-vf",vf,"-frames:v",str(last+1),"-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    with sp.Popen(cmd,stdout=sp.PIPE,bufsize=4<<20) as process:
        cursor = -1
        try:
            for ids in indices:
                probes = []
                for frame in ids:
                    while cursor<frame:
                        raw = process.stdout.read(w*h*3)
                        need(len(raw)==w*h*3,"画面采样不足，不沿用前帧")
                        cursor += 1
                    probes.append(np.frombuffer(raw,np.uint8).reshape(h,w,3))
                yield ids,Picture(np.stack(probes),rect)
            need(not process.wait(),"画面采样失败")
        finally:
            if process.poll() is None:process.kill()


def observations(project,assets,lines):
    """Yield all intersecting picture fields for a cue before selecting its ONE geometry."""
    offset = 0
    pending = []
    for seg in project["segments"]:
        end = offset+seg["frames"]
        group = [c for c in lines if overlaps(c["at"],[offset,end]) and not c.get("rest")]
        if group:
            windows = [[max(0,c["at"][0]-offset),min(seg["frames"],c["at"][1]-offset)] for c in group]
            stream = fields(seg,windows,assets[seg["layers"][0]["src"]],project["canvas"])
            with closing(stream):
                for c,(ids,space) in zip(group,stream,strict=True):
                    pending.append((seg["id"],[f+offset for f in ids],space))
                    if c["at"][1]<=end:
                        yield c,pending
                        pending = []
        offset = end
    need(not pending,"文字越出镜头时钟")
