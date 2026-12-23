"""Declarative frame compositor. No per-product callbacks, expression evaluation or plug-in loading."""
from functools import lru_cache
import math
import unicodedata
import subprocess as sp
from contextlib import ExitStack, closing

from PIL import Image, ImageDraw, ImageFilter, ImageOps
import numpy as np
from components import canvas as c
from components.bridge import CURVES, easing, map_to_source, crop_boxes

KINDS = {
    "column": "直排文字 · 分组留白、逐字错位与按帧换色",
    "gather": "轮廓聚字 · 通用标题",
    "trail": "浅 S 引导线 · 通用路径揭示",
    "printtone": "暖调与暗角 · 可选底片调色",
    "scoreflow": "跟奏谱带 · 旋律事件驱动",
    "lightfield": "场内光效 · 关键帧光源、电弧、流光与折射波",
    "shot": "参数镜头 · 文字、运镜、转场、光效、交互与数据",
    "panel": "情境演示 · 对话、文件、录屏证据底板和章节进度",
    "media": "图像 / 视频 · 推拉、位移、景深背景与源时间跟焦",
    "vector": "SVG 路径 · 矢量填充、动态描边",
    "particles": "粒子发射器 · 漂浮、喷流、爆发",
    "chart": "数据快照 · 横条、折线与精确读数",
    "reveal": "逐字错峰揭示", "type": "输入光标", "metric": "数字滚入与单位",
    "focus": "四角聚焦与呼吸框", "chapter": "章节索引与分隔线", "seam": "双轨滑幕对照",
    "end": "片尾落版与收束线", "ruler": "时间刻度", "sweep": "斜切转场", "orbit": "轨道与粒子",
}
VIDEO={".mp4",".m4v",".mov",".mkv",".webm",".avi"}
IMAGES={".jpg",".jpeg",".webp",".png",".bmp"}
FF=["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-n"]
@lru_cache(len(CURVES))
def ease_table(curve="smooth"):
    return easing(1001,curve)
from contextvars import ContextVar
_BASIC = ContextVar("basic",default=False)
def ease(t,curve="smooth"):
    if _BASIC.get():return c.sat(t)
    return ease_table(curve)[round(c.sat(t)*1000)]
def tint(col, pct):
    return tuple(round(v*pct) for v in Image.new("RGB",(1,1),col).getpixel((0,0)))

def frames(path, start, rate, count, dims, *, interpolate=False):
    """Read only local frames. FFmpeg uses timestamps, including for VFR."""
    w,h=dims
    filters=f"setpts=PTS-STARTPTS,fps={rate:.10f}:round=near"
    if interpolate:
        # Restrict temporal neighbours before MCI. Flush its lookahead with the
        # last in-range frame, never with frames from the following shot.
        filters=(f"trim=duration={count/rate:.10f},setpts=PTS-STARTPTS,tpad=stop=2:stop_mode=clone,"
                 f"minterpolate=fps={rate:.10f}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff")
    cmd=FF+["-threads","3","-ss",str(start),"-protocol_whitelist","file,pipe","-i",str(path),
        "-map","0:v:0","-an","-sn","-filter_threads","2","-vf",filters,
        "-frames:v",str(count),"-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    with sp.Popen(cmd,stdout=sp.PIPE,bufsize=8<<20) as p:
        try:
            for i in range(count):
                raw=p.stdout.read(w*h*3)
                if len(raw)!=w*h*3:
                    raise ValueError(f"源片不足，停止而不冻结尾帧：{path.name}，第 {i+1}/{count} 帧")
                yield Image.frombytes("RGB",(w,h),raw)
            if p.wait():raise RuntimeError("解码失败")
        finally:
            if p.poll() is None:p.kill()

def source(layer, assets, fps, n, stack, *, interpolate=False):
    asset=assets[layer["src"]]
    path=asset["path"]
    start=layer.get("start",0)
    speed=layer.get("speed",1)
    if path.suffix.lower() in IMAGES:
        with Image.open(path) as f: still=ImageOps.exif_transpose(f).convert("RGB")
        movie=None
    elif "still" in layer:
        with closing(frames(path,layer["still"],fps,1,asset["dims"])) as it:still=next(it)
        movie=None
    elif "time_map" in layer:
        from components.drivers import indices, remapped
        table=indices(layer,n)
        stream=stack.enter_context(closing(frames(path,start,fps,table[-1]+1,asset["dims"])))
        movie=remapped(stream,table)
    else:
        movie=stack.enter_context(closing(frames(path,start,fps/speed,n,asset["dims"],interpolate=interpolate)))
    # Agentcut keys are on the source clock; a trimmed clip never inherits a prior ROI.
    boxes=None
    if "path" in layer:
        clip=[(start,start+n/fps*speed,0,speed)]
        times=[map_to_source(clip,i/fps) for i in range(n)]
        # Explicit basic-preview mode: hold the last confirmed key. Never request a new model/service.
        boxes=([next((row[1:] for row in reversed(layer["path"]) if row[0]<=t),layer["path"][0][1:]) for t in times]
               if _BASIC.get() else crop_boxes(layer["path"],times))
    def read(i):
        m=next(movie) if movie is not None else still
        crop=boxes[i] if boxes is not None else layer.get("crop")
        if crop:
            x,y,w,h=crop
            if min(x,y)<0 or min(w,h)<1 or x+w>m.width+.001 or y+h>m.height+.001:
                raise ValueError(f"聚焦范围超出素材 {layer['src']}")
            m=m.crop(c.rr([x,y,x+w,y+h]))
        return m
    return read

@lru_cache(6)
def atmosphere(w,h,bg,accent):
    y,x=np.mgrid[:180,:320]
    light=np.exp(-(((x/320-.83)**2)*5+((y/180-.19)**2)*4))[:,:,None]
    base=np.array(tint(bg,1))+light*np.array(tint(accent,.085))
    a=c.re(Image.fromarray(np.clip(base,0,255).astype("uint8")),w,h)
    grain=np.random.default_rng(42).integers(-2,3,(h,w,1),dtype=np.int16)
    return Image.fromarray(np.clip(np.asarray(a)+grain,0,255).astype("uint8"))

def media(im,m,r,L,t,u,v,accent):
    x,y,w,h=r
    dx,dy=L.get("enter",[0,0])
    ex,ey=L.get("exit",[0,0])
    x+=dx*(1-u)+ex*v
    y+=dy*(1-u)+ey*v
    z=1+(L.get("zoom",1)-1)*ease(t)
    if L.get("fit")=="contain":
        ratio=min(w/m.width,h/m.height)
        pw,ph=m.width*ratio,m.height*ratio
        m=c.re(m,pw,ph);x+=(w-pw)/2;y+=(h-ph)/2;w,h=m.size
    else:
        anchor=L.get("anchor",[.5,.5])
        if L.get("blur"):
            m=c.fit(m,240,round(240*h/w),*anchor).filter(ImageFilter.GaussianBlur(10))
            m=m.point(lambda p:round(p*L.get("brightness",.24)))
        m=c.fit(m,w*z,h*z,*anchor)
        if z!=1:
            l,b=round((m.width-w)*anchor[0]),round((m.height-h)*anchor[1])
            m=m.crop((l,b,l+w,b+h))
    if L["kind"]=="seam":
        split=round(w*(.04+.92*ease((t-.1)/.8)))
        im.paste(m.crop((0,0,split,h)),c.rr((x,y)))
        c.line(im,x+split,y,x+split,y+h,accent,4)
        c.circ(im,x+split,y+h*.5,14,accent)
    else:
        c.place(im,m,x,y,L.get("radius",0),u*(1-v) if L.get("fade") else 1)

def _wrap_lines(text, font, rows, prefer_pause):
    """Balance by font advances; never add, remove or change the approved copy."""
    if rows == 1:
        return (text,)
    widths = [0]
    for char in text:
        widths.append(widths[-1]+font.getlength(char))
    cuts = []
    for k in range(1,len(text)):
        left,right=text[k-1:k+1]
        if right in "，。、；：！？）》】”’.,:;!?)]%" or left in "（《【“‘([":
            continue
        if left.isascii() and right.isascii() and not (left.isspace() or right.isspace()):
            continue  # Do not split a currency amount, code identifier, or Latin word.
        if (right.isdigit() and left in "￥¥") or unicodedata.combining(right):
            continue
        cuts.append(k)
    if len(cuts)<rows-1:
        return ()
    parts=[]
    start=0
    for i in range(1,rows):
        options=[k for k in cuts[:len(cuts)-(rows-i-1)] if k>start and text[start:k].strip()]
        if not options:
            return ()
        def penalty(k):
            bonus=font.size*3 if prefer_pause and text[k-1] in "，。；：！？、 " else 0
            return abs(widths[k]-widths[-1]*i/rows)-bonus
        end=min(options,key=penalty)
        parts.append(text[start:end])
        start=end
    return (*parts,text[start:]) if text[start:].strip() else ()


@lru_cache(256)
def _fit_copy(text,size,weight,minimum,width,height,face=None):
    """Use the same padded glyph metrics as canvas.glyph. No raster for rejected sizes."""
    if width<1 or height<1:
        return None
    f=c.font(size,weight,face)
    # Keep the original one-line design whenever it passes its readability floor.
    for rows,pauses in ((1,False),(2,True),(2,False),(3,True),(3,False)):
        if rows>len(text):break
        lines=_wrap_lines(text,f,rows,pauses)
        if not lines:
            continue
        boxes=[f.getbbox(line) for line in lines]
        gap=round(minimum*.08) if rows>1 else 0
        available=height-(rows-1)*gap if rows>1 else .9*height
        scale=min(1,width/max(r-l+4 for l,t,r,b in boxes),
                  available/sum(b-t+4 for l,t,r,b in boxes))
        # Give back one pixel if independent line rounding overshoots by a pixel.
        if sum(round((b-t+4)*scale) for l,t,r,b in boxes)+(rows-1)*gap>height:
            scale=min(scale,(available-1)/sum(b-t+4 for l,t,r,b in boxes))
        if scale*size>=minimum and sum(max(1,round((b-t+4)*scale)) for l,t,r,b in boxes)+(rows-1)*gap<=height:
            return lines,size,weight,scale,gap
    return None


def copy_layout(layer,w,h):
    """Shared preflight and drawing contract. Line breaks are visual, not new timeline labels."""
    text=layer["text"]
    chapter=layer["kind"]=="chapter"
    badge=min(h,w//5)
    size=round(badge*.58) if chapter else layer.get("size",int(h*.78))
    weight=690 if chapter else layer.get("weight",820)
    if not (isinstance(text,str) and text.strip() and text.isprintable() and len(text)<=100
            and type(size) in (int,float) and 1<=size<=1024):
        raise ValueError("文案须为 1–100 个可见字符，字号须在 1–1024 之间")
    minimum=layer.get("min_size",min(size,24))
    align=layer.get("align",0)
    if not (type(minimum) in (int,float) and 1<=minimum<=1024
            and type(align) in (int,float) and 0<=align<=1):
        raise ValueError("最小字号或文字对齐位置超限")
    face=None
    if "font" in layer:
        from components.typefaces import preflight,weight_for
        face=preflight(layer)
        weight=weight_for(layer)
    return _fit_copy(text,size,weight,minimum,w-badge-30 if chapter else w-10,h,face)


def words(im,L,r,i,n,col,accent):
    x,y,w,h=r
    kind=L["kind"]
    spec=copy_layout(L,w,h)
    if spec is None:
        raise ValueError("文案无法在指定字号和避让范围内显示")
    lines,size,weight,k,gap=spec
    ax=L.get("align",0)
    dur=min(n-1,L.get("rise",0 if kind=="chapter" else 17))
    curve=L.get("curve","smooth")
    progress=ease(i/dur,curve) if dur>0 else 1
    if kind=="chapter":
        a=min(h,w//5)
        c.box(im,x,y,a,a,a//2,accent)
        c.text(im,str(L.get("number","01")),x+a/2,y+a/2,round(a*.51),"#101411",850,.5,1,0,a*.8)
        c.line(im,x,y+h+15,x+w*progress,y+h+15,accent,2)
        x+=a+24
        w-=a+24
        if len(lines)==1:h=a
        ax=0
    glyphs=[]
    for line in lines:
        m=c.glyph(line,size,weight,col,L.get("font"))
        glyphs.append(c.re(m,m.width*k,m.height*k))
    height=sum(m.height for m in glyphs)+gap*(len(lines)-1)
    top=round(y+(h-height)/2)
    # Keep the lift within its approved cell. The chapter divider and end underline
    # have their own safety margins in editclock.layout.
    lift=15 if kind=="chapter" else .24*h
    dy=min(round((1-progress)*lift),y+h-top-height)
    total=len(L["text"])
    tick=i/max(1,dur-1)
    typed=round(total*(ease(tick,curve) if "curve" in L else c.sat(tick))) if dur>0 else total
    offset=0
    for line,m in zip(lines,glyphs):
        left=round(x+(w-m.width)*ax)
        if kind=="type":
            left=min(left,x+w-m.width-10)
            count=min(len(line),max(0,typed-offset))
            ink=0
            if count:
                # Stable baseline: do not re-center a different prefix glyph every frame.
                ink=m.width if count==len(line) else min(m.width,round(c.font(size,weight,L.get("font")).getlength(line[:count])*k))
                p=m.crop((0,0,ink,m.height))
                im.paste(p,(left,top),p)
            if (offset<typed<=offset+len(line) or offset==typed==0) and (i<dur or (i-dur)//9%2==0):
                c.line(im,left+ink+4,top,left+ink+4,top+m.height-1,accent,min(6,max(2,round(size*k/25))))
        elif kind in {"reveal","metric"} and dur>0 and i<dur:
            # Stagger across the whole paragraph, not from scratch on each line.
            f=c.font(size,weight,L.get("font"))
            cuts=[0]+[min(m.width,round(f.getlength(line[:j])*k)) for j in range(1,len(line))]+[m.width]
            for j,(a,b) in enumerate(zip(cuts,cuts[1:])):
                p=ease((i/dur-.46*(offset+j)/max(1,total-1))/.54,curve)
                d=round(m.height*(1-p))
                if d>=m.height or b<=a:continue
                strip=m.crop((a,0,b,m.height-d))
                im.paste(strip,(left+a,top+d),c.alpha(strip.getchannel(3),p))
        else:
            im.paste(m,(left,top+dy),c.alpha(m.getchannel(3),progress))
        offset+=len(line)
        top+=m.height+gap
    if kind=="end":
        mid=x+w*.5
        c.line(im,mid-w*.37*progress,y+h,mid+w*.37*progress,y+h,accent,4)

def paint(im,L,i,n,A,read):
    W,H=im.size
    kind=L["kind"]
    r=L.get("box",[0,0,W,H])
    x,y,w,h=r
    t=i/max(1,n-1)
    rise=L.get("rise",0)
    fall=L.get("fall",0)
    u=ease(i/rise,L.get("curve","smooth")) if rise else 1
    v=ease((i-n+1+fall)/fall,L.get("curve","smooth")) if fall else 0
    col=L.get("color","#f6f7f3")
    if col=="accent":col=A
    if kind=="column":
        from components.vertical import paint as paint_column
        paint_column(im,L,i,A,u*(1-v))
    elif kind=="reveal" and "motif" in L:
        from components.arrangement import paint as title_cell
        title_cell(im,L,i)
    elif kind=="chart":
        from components.charts import raster
        im.paste(raster(L,i,n,w,h,A),(x,y))
    elif kind=="shot":
        from components.shotpaint import paint_shot
        paint_shot(im,L,i,n,A,read)
    elif kind in ("gather","scoreflow","trail","printtone"):
        from components.flowfx import composite
        composite(im,L,i,n,u*(1-v))
    elif kind=="lightfield":
        from components.lightfield import composite
        composite(im,L,i,n,A,u*(1-v))
    elif read is not None:
        media(im,read(i),r,L,t,u,v,A)
    elif kind in {"reveal","type","end","metric","chapter"}:
        words(im,L,r,i,n,col,A)
    elif kind=="vector":
        from components.vector import raster
        art=raster(L,w,h,A,u)
        im.paste(art,(x,y),art.getchannel("A"))
    elif kind=="particles":
        from components.optics import particles
        art=particles(L,w,h,i/L.get("_fps",30),A)
        im.paste(art,(x,y),art.getchannel("A"))
    elif kind=="panel":
        # Graphics only: progress and modelled interactions are not recorded mouse events.
        skin=L.get("skin","sheet")
        if skin=="track":
            steps=L["steps"]
            before=L["index"]-1
            gap=12
            cell=(w-gap*(steps-1))/steps
            for j in range(steps):
                start=x+(cell+gap)*j
                c.box(im,start,y,cell,h,h/2,"#33434a")
                pct=1 if j<before else t if j==before else 0
                if pct>.015:c.box(im,start,y,cell*pct,h,h/2,A)
        else:
            dy=round((1-u)*22)
            y+=dy
            c.box(im,x,y+9,w,h,38,"#081118")
            c.box(im,x,y,w,h,38,col,L.get("edge","#384751"),2)
            if skin=="chat":
                cx=x+w-92;cy=y+h-83
                c.circ(im,cx,cy,42,A)
                c.line(im,cx,cy+17,cx,cy-17,"#132129",6)
                c.line(im,cx-17,cy,cx,cy-17,"#132129",6)
                c.line(im,cx,cy-17,cx+17,cy,"#132129",6)
            elif skin in ("file","code","proof"):
                for j in range(3):c.circ(im,x+54+29*j,y+56,8,["#ff907c","#ffcc70","#70dbb7"][j])
                c.line(im,x+2,y+110,x+w-2,y+110,L.get("edge","#384751"),2)
                if skin=="file":
                    l=x+52;top=y+168
                    c.box(im,l,top,116,142,15,A)
                    c.line(im,l+58,top,l+58,top+72,col,9)
                    for j in range(6):
                        dx=13 if j%2 else -13
                        c.line(im,l+58,top+j*13,l+58+dx,top+j*13,col,8)
                    c.box(im,l+46,top+73,24,32,6,col)
            elif skin=="rail":
                c.circ(im,x+43,y+h/2,9,A)
            elif skin!="sheet":raise ValueError("未知演示版式")
    elif kind=="focus":
        d=(1-u)*min(w,h)*.21
        for px,py,sx,sy in [(x,y,1,1),(x+w,y,-1,1),(x,y+h,1,-1),(x+w,y+h,-1,-1)]:
            a,b=px-sx*d,py-sy*d
            length=min(w,h)*.21
            c.line(im,a,b,a+sx*length,b,A,5);c.line(im,a,b,a,b+sy*length,A,5)
        if L.get("pulse"):
            z=.5+.5*math.sin(t*math.tau*3)
            c.box(im,x-5*z,y-5*z,w+10*z,h+10*z,6,None,A,2)
    elif kind=="ruler":
        for j in range(51):
            a=x+w*j/50
            c.line(im,a,y+h,a,y+(0 if j%5==0 else h*.6),A if j<=t*50 else "#68736e",2)
        c.circ(im,x+w*t,y-5,5,A)
    elif kind=="sweep":
        d=ImageDraw.Draw(im)
        k=(W*2+H*.48)*ease(t)-W-H*.24
        for offs,thick,color in [(0,W*.98,A),(-.064*W,.03*W,col)]:
            a=k+offs;b=a+thick
            d.polygon([(a+H*.24,0),(b+H*.24,0),(b,H),(a,H)],color)
    elif kind=="orbit":
        for j in range(3):
            rad=.5-j*.061
            a=2*math.pi*(t*.42+j/3)
            c.box(im,x+w*(.5-rad),y+h*(.5-rad),2*w*rad,2*h*rad,min(w,h)*rad,None,tint(A,.29),2)
            c.circ(im,x+w*(.5+rad*math.cos(a)),y+h*(.5+rad*math.sin(a)),7-j,A)
    else:raise ValueError(kind)

def _plain(frame, entry, i, accent):
    a,b,L,read=entry
    if not a<=i<b:return
    if "visual_phase" in L or "mv_phase" in L:
        # One global phrase envelope, even when a cut bisects its attack or release.
        phase=L.get("visual_phase",L.get("mv_phase"))
        k=phase["offset"]+i-a
        attack,fall=phase["attack"],phase["release"]
        on=ease(k/attack) if attack else 1
        off=ease((phase["duration"]-1-k)/fall) if fall else 1
        if min(on,off)<=0:return
        x,y,w,h=L["box"]
        before=frame.crop((x,y,x+w,y+h))
        patch=before.copy()
        if "finish" in L:
            from components import ink_paint
            ink_paint.apply(patch,L)
        else:paint(patch,dict(L,box=[0,0,w,h],rise=0,fall=0),0,1,accent,None)
        if phase["mode"]=="unfold" and on<1:
            from components.ink_paint import travel
            patch=travel(before,patch,on,L["kind"]=="column")
        elif phase["mode"]=="wipe" and on<1:
            if L["kind"]=="column":patch=patch.crop((0,0,w,round(on*h)))
            else:patch=patch.crop((0,0,round(on*w),h))
        elif on*off<1:patch=Image.blend(before,patch,on*off)
        frame.paste(patch,(x,y))
        return
    opacity=L.get("intensity",1)
    before=frame.copy() if opacity<1 else None
    paint(frame,L,i-a,b-a,accent,read)
    if before is not None:frame.paste(Image.blend(before,frame,opacity))


def compose(canvas,seg,assets,accent, *, interpolate=()):
    w,h,fps=canvas
    n=seg["frames"]
    back=atmosphere(w,h,seg.get("bg","#0d1011"),accent)
    with ExitStack() as stack:
        layers=[]
        for index,L in enumerate(seg["layers"]):
            if L["kind"]=="particles":L=dict(L,_fps=fps)
            a,b=L.get("at",[0,n])
            read=source(L,assets,fps,b-a,stack,interpolate=index in interpolate) if "src" in L else None
            layers.append((a,b,L,read))
        renderer=None
        if "scene" in seg:
            from components.scene_paint import Renderer
            renderer=Renderer(seg,canvas,layers,accent)
        for i in range(n):
            frame=back.copy()
            if renderer is None:
                for entry in layers:_plain(frame,entry,i,accent)
            else:
                renderer.draw(frame,i,_plain)
            yield frame
