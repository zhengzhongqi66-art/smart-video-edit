"""M0: local focus preset over a constant-rate screen recording.
No cursor synthesis or network calls. Run with -B -X utf8 from any directory.
"""
from pathlib import Path
import sys, time, datetime, subprocess, json, math, hashlib, argparse
from fractions import Fraction
from functools import lru_cache
import numpy as np
import cv2 as cv
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
HERE=Path(__file__).resolve().parent
M0=HERE.parents[1]
BASE=M0.parent
sys.path.insert(0,str(M0))
from components.bridge import map_to_source, map_to_program, crop_boxes
cv.setNumThreads(3)
# Existing atelier.py glyph/layout helpers isolated from the old project imports.
F='#f1f5ef';D='#151918'; L='#38403c'
def sat(x): return min(1.,max(0.,x))
def rr(b):return tuple(round(e) for e in b)
@lru_cache(32)
def font(size,b):
 f=ImageFont.truetype('C:/Windows/Fonts/NotoSansSC-VF.ttf',round(size))
 f.set_variation_by_axes([b])
 return f
@lru_cache(540)
def glyph(s,size,b,col):
 f=font(size,b)
 l,t,r,d=f.getbbox(s)
 m=Image.new('RGBA',(max(1,r-l+4),max(1,d-t+4)))
 ImageDraw.Draw(m).text((2-l,2-t),s,font=f,fill=col)
 return m
def alpha(m,q):return m.point(lambda x:int(x*sat(q))) if q<1 else m
def text(im,s,x,y,size,col=F,b=720,ax=0,o=1,lift=0,limit=None):
 if not s or o<=.001:return
 m=glyph(s,size,b,col)
 if limit and m.width>limit:
  m=m.resize((int(limit),round(m.height*limit/m.width)),Image.Resampling.LANCZOS)
 im.paste(m,rr((x-m.width*ax,y-m.height/2+(1-o)*lift)),alpha(m.getchannel(3),o))
def box(im,x,y,w,h,r=22,c=D,edge=None,stroke=2):
 ImageDraw.Draw(im).rounded_rectangle(rr((x,y,x+w,y+h)),radius=round(r),fill=c,outline=edge,width=stroke)
def line(im,x1,y1,x2,y2,col=L,w=2):
 ImageDraw.Draw(im).line(rr((x1,y1,x2,y2)),fill=col,width=w)

from meter import event
S='#b0bdb7'; K='#0c100f'; M='#81928d'
FPS=30

def local(s):
    if s.startswith(('/', chr(92)*2)) or '://' in s:raise ValueError('Local files required')
    return (HERE/s).resolve()

def configure(path):
    global CFG,REC,VOICE,AUDIO_START,OUT,G,STEPS,SUB,STARTS,LENGTHS,N,SHOTS,PUSH
    global OX,OY,IW,IH,SRC_FPS
    CFG=json.loads(local(path).read_text('utf-8-sig'))
    assert CFG['format']=='tutorial.focus.v1'
    REC=local(CFG['recording']);VOICE=local(CFG['voice']);OUT=local(CFG['output'])
    if OUT in (REC,VOICE) or OUT.parent!=HERE or OUT.suffix.lower()!='.mp4':raise ValueError('Invalid output')
    if not REC.is_file() or not VOICE.is_file():raise FileNotFoundError('Missing input')
    AUDIO_START=float(CFG['voice_start_s']);G=CFG['accent']
    v=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
        'stream=width,height,avg_frame_rate,r_frame_rate,duration','-of','json',str(REC)]))['streams'][0]
    sw,sh=v['width'],v['height'];SRC_FPS=float(Fraction(v['avg_frame_rate']))
    assert SRC_FPS>0 and abs(SRC_FPS-float(Fraction(v['r_frame_rate'])))<.01,'Use CFR recording'
    assert 1<=len(CFG['steps'])<=4
    N=0;STARTS=[];LENGTHS=[];SHOTS=[];PUSH=[];SUB=[];STEPS=[]
    left,right,top,bottom=sw,0,sh,0
    for j,step in enumerate(CFG['steps']):
        SUB.append((step['title'],step.get('line1',''),step.get('line2','')))
        STEPS.append(step['name']);STARTS.append(N)
        assert step['clips']
        for shot in step['clips']:
            a,b,n=shot['in_s'],shot['out_s'],shot['frames']
            x,y,w,h=shot['roi_xywh']
            assert 0<=a<b<=float(v['duration'])+.000001 and type(n)==int and n>0
            assert 0<=x<x+w<=sw and 0<=y<y+h<=sh
            push=shot.get('push_px',18)
            assert 0<=push<=max(sw,sh)
            left=min(left,x-push-6);right=max(right,x+w+push+6)
            top=min(top,y-push-6);bottom=max(bottom,y+h+push+6)
            SHOTS.append((a,b-a,n,j,(x,y,w,h)));PUSH.append(push);N+=n
        LENGTHS.append(N-STARTS[-1])
        for g in step.get('guides',[]):
            x0,y0,x1,y1=g['xyxy']
            assert 0<=x0<x1<=sw and 0<=y0<y1<=sh
            assert 0<=g['start_s']<g['end_s']<=LENGTHS[-1]/FPS+.000001
    OX=max(0,int(left//2)*2);OY=max(0,int(top//2)*2)
    IW=min(sw,math.ceil(right/2)*2)-OX;IH=min(sh,math.ceil(bottom/2)*2)-OY
    wav=sf.info(VOICE)
    assert wav.samplerate==48000 and wav.channels in (1,2) and 0<=AUDIO_START<=wav.duration-N/FPS+1e-6
    plate.cache_clear()
FF=['ffmpeg','-nostdin','-v','error','-hide_banner','-y']
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def smooth(t):
    q=sat(t)
    return q*q*q*(10+q*(6*q-15))
def draw(im,s,x,y,sz,c=F,w=650,a=0,lim=None):
    text(im,s,x,y,sz,c,w,a,limit=lim)
@lru_cache(5)
def plate(step):
    im=Image.new('RGB',(1920,1080),K)
    d=ImageDraw.Draw(im)
    for k in [0,16,32]:
        d.polygon([(72+k,92),(84+k,61),(94+k,61),(82+k,92)],G)
    draw(im,CFG['brand'],144,77,34,F,750,0,1390)
    draw(im,CFG['badge'],1848,77,30,S,540,1,129)
    d.ellipse((1694,70,1707,83),fill=G)
    line(im,72,128,1848,128,L)
    # Subtle engineering grid, fully behind the original recording.
    box(im,598,171,1250,837,28,'#17201f','#31403c',2)
    for y in range(199,985,24):
        for x in range(625,1833,24):
            d.ellipse((x,y,x+2,y+2),fill='#364640')
    for x,sx in [(628,1),(1818,-1)]:
        for y,sy in [(201,1),(978,-1)]:
            line(im,x,y,x+sx*20,y,M,2);line(im,x,y,x,y+sy*20,M,2)
    draw(im,'0'+str(step+1),70,260,124,G,820)
    draw(im,f'/ {len(STEPS):02}',246,282,40,M,540)
    title,detail,tag=SUB[step]
    draw(im,title,72,415,83,F,825,0,479)
    draw(im,detail,74,511,34,S,540,0,475)
    draw(im,tag,74,568,34,S,540,0,475)
    for j,key in enumerate(STEPS):
        y=701+j*79
        active=j==step
        if active:box(im,72,y-33,458,66,11,'#25331e')
        col=G if active else S if j<step else M
        if j<step:
            d.line([(105,y),(112,y+7),(126,y-8)],fill=col,width=4)
        else:draw(im,f'{j+1:02}',115,y,25,col,740,.5)
        draw(im,key,163,y,31,col,760 if active else 520,0,303)
        if active:
            d.polygon([(490,y-8),(501,y),(490,y+8)],G)
    return im
def compose(rgb,b,n,step):
    x,y,w,h=b
    im=plate(step).copy()
    scale=min(1180/w,772/h)
    W,H=round(w*scale),round(h*scale)
    left,top=1223-W//2,589-H//2
    # Fractional-pixel framing; one geometric resample per shot, no UI recreation.
    mat=np.array([[1/scale,0,x-OX],[0,1/scale,y-OY]],np.float64)
    frame=cv.warpAffine(rgb,mat,(W,H),flags=cv.WARP_INVERSE_MAP|cv.INTER_LINEAR)
    box(im,left-5,top-5,W+10,H+10,5,'#0c1210','#506059',2)
    im.paste(Image.fromarray(frame),(left,top))
    t=(n-STARTS[step])/FPS
    for g in CFG['steps'][step].get('guides',[]):
        x0,y0,x1,y1=g['xyxy'];start,stop=g['start_s'],g['end_s']
        f=smooth((t-start)/.22)*smooth((stop-t)/.23)
        if f<.01:continue
        assert x<=x0<x1<=x+w and y<=y0<y1<=y+h, 'Guide outside crop'
        d=ImageDraw.Draw(im)
        for X,xsign in [(x0,1),(x1,-1)]:
            for Y,ysign in [(y0,1),(y1,-1)]:
                u=round(left+(X-x)*scale-5*xsign)
                v=round(top+(Y-y)*scale-5*ysign)
                d.line([(u+round(18*f)*xsign,v),(u,v),(u,v+round(13*f)*ysign)],fill=G,width=4)
    sta=STARTS[step];total=LENGTHS[step]
    line(im,72,1043,1848,1043,L,3)
    slot=1776/len(STEPS)
    for j in range(step+1):
        delta=1 if j!=step else (n-sta+1)/total
        line(im,72+j*slot,1043,72+j*slot+round((slot-9)*delta),1043,G,4)
    return im
def frames(indexes):
    lo,hi=min(indexes),max(indexes)
    assert lo>=0
    cmd=FF+['-threads','3','-ss',f'{lo/SRC_FPS:.8f}','-i',str(REC),'-an','-filter_threads','2','-vf',f'crop={IW}:{IH}:{OX}:{OY}','-frames:v',str(hi-lo+1),'-pix_fmt','rgb24','-f','rawvideo','-']
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE,bufsize=1<<23)
    cur=lo-1
    try:
        for frame_id in indexes:
            while cur<frame_id:
                raw=p.stdout.read(IW*IH*3)
                if len(raw)!=IW*IH*3:raise ValueError('Short decode')
                rgb=np.frombuffer(raw,np.uint8).reshape(IH,IW,3);cur+=1
            yield rgb
    finally:
        p.stdout.close()
        if p.wait():raise RuntimeError('ffmpeg source')
def plan():
    mapping=[];cursor=0
    for s,d,n,step,ref in SHOTS:
        mapping.append((s,round(s+d,7),cursor/FPS,d*FPS/n));cursor+=n
    spans=[];f=0
    for idx,(s,d,n,step,(x,y,w,h)) in enumerate(SHOTS):
        times=[map_to_source(mapping,q/FPS+1e-7) for q in range(f,f+n)]
        assert max(abs(map_to_program([mapping[idx]],t)-(f+i)/FPS) for i,t in enumerate(times))<.00001
        # Use a separate source-clock path after each hard cut.
        keys=[]
        for k in range(17):
            m=smooth(k/16)
            pad=min(PUSH[idx]*(1-m)+3,x-OX,y-OY,OX+IW-x-w,OY+IH-y-h)
            keys.append((s+min(d,.95)*k/16,x-pad,y-pad,w+2*pad,h+2*pad))
        boxes=crop_boxes(keys,times)
        assert len(boxes)==n and all(x>=OX and y>=OY and x+w<=OX+IW and y+h<=OY+IH for x,y,w,h in boxes)
        indices=[min(math.ceil((s+d)*SRC_FPS-1e-7)-1,round(t*SRC_FPS)) for t in times]
        spans.append(dict(start=f,count=n,source_from=s,source_to=s+d,step=step+1,
              speed=d*FPS/n,keys=keys,source_frames=indices,boxes=boxes))
        f+=n
    return spans
def main():
    if not __debug__:raise RuntimeError('Run without -O')
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',default='tutorial.json')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    t0=time.perf_counter()
    uid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    log=dict(run_id=uid,state='started',fps=FPS,planned_frames=None,rendered_frames=0,
          source_coverage='recording regions from plan, no click telemetry or visual review',
          tokens=None,cost=None,unknown_reason='no task usage receipt',stage_seconds={},cpu_tree_seconds=None,gpu=None)
    record=HERE/('usage-'+uid+'.json')
    def save():
        log['wall_seconds']=round(time.perf_counter()-t0,4)
        record.write_text(json.dumps(log,ensure_ascii=False,indent=2),'utf8')
    save()
    tmp=HERE/f'pending-{uid}.mp4'
    try:
        configure(args.config)
        log.update(planned_frames=N,config_sha256=sha(local(args.config)))
        dst=OUT
        spans=plan()
        log['bridge']={'map_to_source':N,'crop_boxes':len(spans),'bridge_sha256':sha(M0/'components/bridge.py'),'numeric_sha256':sha(M0/'components/numeric.cjs')}
        log['stage_seconds']['map_and_focus']=time.perf_counter()-t0
        log['source_sha256']=sha(REC);log['audio_sha256']=sha(VOICE)
        log['audio_start']=AUDIO_START;log['source_frames_read']=sum(max(a['source_frames'])-min(a['source_frames'])+1 for a in spans)
        log['source_seconds_planned']=sum(x[1] for x in SHOTS)
        event(stage='planning',segment='tutorial',elapsed_s=time.perf_counter()-t0,frames=0,reused=False)
        if args.check:
            log['state']='validated'
            print('Validated',len(spans),'source windows',N,'frames');return
        timeline=HERE/('timeline.json' if local(args.config)==HERE/'tutorial.json' else local(args.config).stem+'.timeline.json')
        timeline.write_text(json.dumps({'fps':FPS,'voice_start':AUDIO_START,'clips':spans},ensure_ascii=False),'utf8')
        save()
        start=time.perf_counter()
        cmd=FF+['-f','rawvideo','-s','1920x1080','-r',str(FPS),'-pix_fmt','rgb24','-i','-','-ss',str(AUDIO_START),'-t',str(N/FPS),'-i',str(VOICE),'-map','0:v','-map','1:a','-map_metadata','-1','-vf','scale=out_color_matrix=bt709','-c:v','libx264','-pix_fmt','yuv420p','-threads','5','-preset','veryfast','-crf','15','-g','60','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','aac','-ar','48000','-b:a','192k','-movflags','+faststart',str(tmp)]
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,bufsize=1<<23)
        try:
            for shot in spans:
                shot_time=time.perf_counter()
                for i,rgb in enumerate(frames(shot['source_frames'])):
                    image=compose(rgb,shot['boxes'][i],shot['start']+i,shot['step']-1)
                    p.stdin.write(image.tobytes())
                    log['rendered_frames']+=1
                event(stage='video',segment='s'+str(shot['start']),elapsed_s=time.perf_counter()-shot_time,frames=shot['count'],reused=False)
                print('Rendered',log['rendered_frames'],flush=True);save()
        finally:
            p.stdin.close(); rc=p.wait()
        assert rc==0 and log['rendered_frames']==N
        log['stage_seconds']['decode_draw_mux']=time.perf_counter()-start
        log['preview_ready_seconds']=time.perf_counter()-t0
        start=time.perf_counter()
        vid,aud=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name,width,height,avg_frame_rate,nb_frames,start_time,duration,sample_rate','-of','json',str(tmp)]))['streams']
        assert (vid['codec_name'],vid['width'],vid['height'],vid['avg_frame_rate'],int(vid['nb_frames']))==('h264',1920,1080,'30/1',N)
        assert aud['codec_name']=='aac' and aud['sample_rate']=='48000'
        assert all(float(s['start_time'])==0 and abs(float(s['duration'])-N/FPS)<.003 for s in (vid,aud))
        ref,rate=sf.read(VOICE,start=round(AUDIO_START*48000),frames=N*1600,dtype='float32')
        out=np.frombuffer(subprocess.check_output(FF+['-i',str(tmp),'-vn','-ac','1','-f','f32le','-']),np.float32)
        if ref.ndim==2:ref=ref.mean(axis=1)
        corr=float(np.corrcoef(ref,out[:len(ref)])[0,1])
        assert rate==48000 and corr>.98
        log.update(video=vid,audio=aud,voice_corr=corr,output_bytes=tmp.stat().st_size,output_sha256=sha(tmp))
        log['stage_seconds']['technical_validation']=time.perf_counter()-start
        tmp.replace(dst);log['state']='completed'
        event(stage='validation',segment='tutorial',elapsed_s=time.perf_counter()-start,frames=0,reused=False)
        event(stage='preview')
        print(dst,vid,corr)
    except BaseException as e:
        log.update(state='failed',error_type=type(e).__name__);raise
    finally:
        save();print('wall',log['wall_seconds'])
if __name__=='__main__':main()
