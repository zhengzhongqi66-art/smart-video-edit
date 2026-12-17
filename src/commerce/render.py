"""米色晨光 / M0 — 只读批准的视觉资产，包装和净版复用同一帧源。"""
from pathlib import Path
import re,argparse,csv,json,sys,time,hashlib,subprocess as sp,datetime as dt
import numpy as np,cv2
from PIL import ImageColor,Image,ImageDraw,ImageFont
from functools import lru_cache

root=Path(__file__).resolve().parent
sys.path[:0] = [str(root.parent), str(root.parents[1])]
from components.bridge import easing,map_to_program
if (root.parent/'meter.py').is_file():
    from meter import event
else:
    def event(**kwargs):pass
cv2.setNumThreads(3)
W,H,F=1080,1920,25
cli=argparse.ArgumentParser()
cli.add_argument('--preset',type=Path,default=Path('preset.json'))
cli.add_argument('--library',type=Path,help='override the same approved asset catalog')
cli.add_argument('--only',choices=['A','B'],help='render only a new opening pair')
cli.add_argument('--reuse',help='prior run folder for validated body reuse')
args=cli.parse_args()
preset=(root/args.preset).resolve()
cfg=json.loads(preset.read_text('utf-8-sig'))
lib=(preset.parent/(args.library or cfg['library'])).resolve()
style=cfg['style']
slug=cfg['slug']
if not re.fullmatch('[a-zA-Z0-9_-]{1,48}',slug) or cfg['schema']!=1:raise ValueError('invalid preset or output slug')
if cfg['camera'] != {'fps':F,'width':W,'height':H}:raise ValueError('this recipe requires 1080x1920 at 25 fps')
now=time.monotonic
start=now()
run=dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
out=root/('proof-'+run)
out.mkdir()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads((lib/p).read_text('utf-8-sig'))
def log(**kw):
    with (out/'events.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(dict(run=run,elapsed_s=round(now()-start,4),**kw),ensure_ascii=False)+'\n')
def dump(p,x):(out/p).write_text(json.dumps(x,ensure_ascii=False,indent=2),'utf8')
log(stage='start',codex_tokens=None,cost=None,model_backend=None)
def guard(ok,msg):
    if not ok:raise ValueError(msg)
approved={i['asset_id']:i for i in csv.DictReader((lib/'source_assets.csv').read_text('utf-8-sig').splitlines()) if i['can_enter_video']=='yes' and i['status']=='approved_visual_reference' and i['authorization']=='用户确认'}
facts={i['source'] for i in read('product_truth.json')['facts'] if i['approved'] is True}
offer=read('sales_offer.json') if (lib/'sales_offer.json').is_file() else {}
pictures={}
inputs={}
for code in sorted(set(cfg['assets'].values())):
    r=approved[code]
    src=(lib.parent.parent/r['source_file']).resolve()
    guard(r['source_file'] in facts and src.is_relative_to((lib.parent/'资产'/'用户确认').resolve()) and src.suffix.lower() in ('.png','.jpg','.jpeg'),'asset gate')
    pictures[code]=np.asarray(Image.open(src).convert('RGB'))
    inputs[code]={'sha256':sha(src),'role':'visual only'}
def probe(path):
    return json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,width,height,nb_frames,duration,avg_frame_rate','-of','json',str(path)]))['streams']
ff=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n']
S=easing(241)
def ease(u):return S[min(240,max(0,round(240*u)))]
ink,gold,paper=[ImageColor.getrgb(style[k]) for k in ('ink','accent','paper')]
font_dir=preset.parent/style['font_dir']

@lru_cache(None)
def font(px,weight=600,serif=False):
    f=ImageFont.truetype(str(font_dir/style['title_font' if serif else 'label_font']),px)
    f.set_variation_by_axes([weight]);return f
@lru_cache(None)
def shade():
    y=np.arange(560)/560
    return Image.fromarray(np.uint8(218*(1-y**1.45)**2)[:,None]).resize((W,560))
@lru_cache(None)
def plate(title,tag):
    im=Image.new('RGBA',(W,315));d=ImageDraw.Draw(im)
    for j in range(3):
        x=72+10*j;y=27-4*j
        d.ellipse((x,y,x+6,y+18),fill=gold)
    d.text((125,36),tag,font=font(32,500),fill=gold,anchor='lm')
    d.line((int(158+font(32,500).getlength(tag)),36,985,36),fill=(*gold,180),width=2)
    d.ellipse((980,31,990,41),fill=gold)
    px=min(116,int(940/max(font(100,710,True).getlength(title)/100,1)))
    guard(px>=55 and font(32,500).getlength(tag)<760,'too much copy: shorten title or tag')
    d.text((64,152),title,font=font(px,710,True),fill=paper,anchor='lm')
    return im
def paint(fr,title,tag,t,remain):
    alpha=min(ease(t/(F*style["appear_s"])),ease(remain/(F*style["leave_s"])))
    if not title or alpha<=0:return fr
    im=Image.fromarray(fr[:560])
    im.paste(ink,(0,0,W,560),shade())
    card=plate(title,tag)
    im.paste(card,(0,round(80+style["lift_px"]*(1-alpha))),card)
    dst=fr.copy()
    dst[:560]=cv2.addWeighted(fr[:560],1-alpha,np.asarray(im),alpha,0)
    return dst
def zoom(code,k,u):
    im=pictures[code];h,w=im.shape[:2]
    cw=min(w,h*W/H)/k
    ch=cw*H/W
    matrix=np.array([[cw/W,0,(w-cw)*u],[0,ch/H,(h-ch)*.5]],np.float64)
    return cv2.warpAffine(im,matrix,(W,H),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REFLECT)
def encode(path):
    return sp.Popen(ff+['-f','rawvideo','-s','1080x1920','-pix_fmt','rgb24','-r','25','-i','pipe:0','-an','-c:v','libx264','-threads','5','-preset','veryfast','-crf','16','-g','50','-bf','0','-pix_fmt','yuv420p','-vf','scale=out_color_matrix=bt709','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart',str(path)],stdin=sp.PIPE)
def check(p,n):
    v,=probe(p)
    guard((v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames']))==(W,H,'25/1',n) and abs(float(v['duration'])-n/F)<.001,'output format')
    return dict(frames=n,size=p.stat().st_size,sha256=sha(p))
parts={}
def render(label,shots):
    ticks=now()
    count=sum(row[1] for row in shots)
    paths=[out/f'{label}-{p}.mp4' for p in ['clean','design']]
    targets=[encode(p) for p in paths]
    cursor=0
    for code,n,title,tag,a,b,u,v,offset in shots:
        # Stills are held in virtual source windows. Map the shot anchor to segment time.
        spans=[(a,a+n/F,cursor/F,1)]
        cue=map_to_program(spans,a+offset)
        anchor=round(cue*F) if cue is not None and title else None
        guard(map_to_program(spans,a+n/F) is None,'end exclusive')
        log(stage='cue',part=label,asset=code,source_start=a,source_end=a+n/F,overlay_local_frame=anchor,frames=n)
        for f in range(n):
            p=f/(n-1);q=.45*p+.55*ease(p)
            frame=zoom(code,b[0]+(b[1]-b[0])*q,u+(v-u)*q)
            targets[0].stdin.write(frame.tobytes())
            targets[1].stdin.write((paint(frame,title,tag,cursor+f-anchor,n-f-2) if anchor is not None else frame).tobytes())
        cursor+=n
    for h in targets:
        h.stdin.close()
        guard(h.wait()==0,'encoder')
    for p in paths:parts[p.name]=check(p,count)
    event(stage='video',segment=label,elapsed_s=round(now()-ticks,4),frames=count*2,reused=False)
    if label=='A' or args.only:event(stage='preview')
    log(stage='dual_encode',part=label,sec=round(now()-ticks,3),source_frames=count,encoded_frames=count*2)
    print(label,count,'dual',round(now()-ticks,2),flush=True)
def parse(rows):
    shots=[]
    for r in rows:
        title=r['title'].replace('{product}',cfg['product'])
        tag=r['tag'].replace('{product}',cfg['product'])
        guard(not re.search(r'[0-9¥￥%折赠券抢]',title+tag),'this template does not accept offers')
        n=r['frames']
        guard(isinstance(n,int) and 2<=n<=F*60,'invalid frame count')
        guard(len(r['zoom'])==len(r['pan'])==2 and all(1<=z<=4 for z in r['zoom']) and all(0<=u<=1 for u in r['pan']),'invalid zoom/pan')
        shots.append((cfg['assets'][r['asset']],n,title,tag,0,r['zoom'],*r['pan'],r.get('anchor_s',.2)))
        if title:plate(title,tag)
    guard(shots,'empty playlist')
    return shots
heads={key:parse(cfg['head_'+key]) for key in ('A','B')}
C=parse(cfg['body'])
body=sum(q[1] for q in C)
signature=hashlib.sha256(json.dumps([C,style,inputs,sha(Path(__file__)),sha(root.parents[1]/'components'/'bridge.py'),sha(root.parents[1]/'components'/'numeric.cjs'),sha(font_dir/style['title_font']),sha(font_dir/style['label_font'])],sort_keys=True).encode()).hexdigest()
dump('plan.json',dict(product=cfg['product'],inputs=inputs,offer_approved=offer.get('approved') is True,offer_overlay=None,audio='no audio stream',fps=F,heads=heads,body=C,body_key=signature,review='still motion only; human review required',motion='Motionsmith smootherstep',mapping='cut-as-code source_to_program',bridge_sha256=sha(root.parents[1]/'components'/'bridge.py'),motion_sha256=sha(root.parents[1]/'components'/'numeric.cjs')))
tail_root=out
if args.reuse:
    guard(not args.only and re.fullmatch('proof-[0-9-]+',args.reuse),'expected proof folder name')
    tail_root=(root/args.reuse).resolve()
    guard(tail_root.parent==root,'invalid reuse folder')
    guard(json.loads((tail_root/'plan.json').read_text('utf8'))['body_key']==signature,'stale body')
    old=json.loads((tail_root/'files.json').read_text('utf8'))
    for v in ['clean','design']:
        key=f'body-{v}.mp4'
        guard(check(tail_root/key,body)==old['parts'][key],'changed body file')
        parts[key]=old['parts'][key]
    log(stage='reuse',origin=tail_root.name,frames=2*body)
    event(stage='video',segment='body',frames=2*body,reused=True)
deliver={}
def merge(label):
    for variant in ['clean','design']:
        tick=now()
        head=f'{label}-{variant}.mp4';tail=f'body-{variant}.mp4'
        guard(sha(tail_root/tail)==parts[tail]['sha256'],'shared file changed')
        dest=out/f'{slug}-{label}-{variant}.mp4'
        track=dest.with_suffix('.txt')
        rel=tail if out==tail_root else '../'+tail_root.name+'/'+tail
        track.write_text(f"file '{head}'\nfile '{rel}'\n",'ascii')
        sp.run(ff+['-f','concat','-safe','0','-i',str(track),'-c','copy','-movflags','+faststart',str(dest)],check=True)
        intro=sum(i[1] for i in heads[label])
        data=check(dest,intro+body)
        deliver[dest.name]=data
        event(stage='mux',segment=label+'-'+variant,elapsed_s=round(now()-tick,4),frames=intro+body,reused=True)
        log(stage='mux',name=dest.name,sec=now()-tick,reused_segment=tail if label=='B' or args.reuse else None,muxed_frames=intro+body,encoded_frames=0,**data)
for label in ([args.only] if args.only else ['A','B']):
    render(label,heads[label])
    if not args.only:
        if label=='A' and not args.reuse:render('body',C)
        merge(label)
dump('files.json',dict(parts=parts,deliveries=deliver))
log(stage='success',encoded_frames=sum(i['frames'] for k,i in parts.items() if not (args.reuse and k.startswith('body-'))),output_mp4_bytes=sum(p.stat().st_size for p in out.glob('*.mp4')),tokens=None,cost=None)
print(out.name,round(now()-start,3))
