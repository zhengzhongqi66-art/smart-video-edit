"""Translate one project clock to source windows, external subtitles and review positions."""
import copy
from pathlib import Path
from fractions import Fraction
from pipeline import ident,need,read,key,save,digest
from components.bridge import map_to_source

def overlaps(a,b):
    return max(a[0],b[0])<min(a[1],b[1])

def hits(a,b):
    x,y,w,h=a; u,v,p,q=b
    return overlaps([x,x+w],[u,u+p]) and overlaps([y,y+h],[v,v+q])

def frame_span(pair,n):
    a,b=pair
    need(type(a)==type(b)==int and 0<=a<b<=n,"时间范围必须是段内非空整数帧区间")
    return a,b

def layout(seg,canvas,clean):
    """Do not change protected content. Prefer another approved cell to smaller lettering."""
    w,h,fps=canvas
    n=seg["frames"]
    for cue in seg.get("captions",[]):
        frame_span(cue["at"],n)
        need(isinstance(cue.get("text"),str) and cue["text"].strip() and "\n\n" not in cue["text"],"字幕为空或有空行")
    for item in seg.get("avoid",[]):
        x,y,p,q=item["box"]
        need(0<=x<x+p<=w and 0<=y<y+q<=h,"避让区越界")
        frame_span(item.get("at",[0,n]),n)
    if clean:
        seg.pop("scene",None)
        need(all(l["kind"]=="media" and not l.get("decor") for l in seg["layers"]),"净版不能包含包装层")
    placed=[]
    for layer in seg["layers"]:
        if layer.get("enabled",True) is False:continue
        if layer["kind"]=="media" and not layer.get("decor"):
            placed.append(layer);continue
        window=layer.get("at",[0,n])
        strength=layer.get("intensity",1)
        need(type(strength) in (float,int) and 0<=strength<=1,"动画强度超出范围")
        if strength==0:continue
        candidates=[layer.get("box",[0,0,w,h])]+layer.get("alternatives",[])
        avoid=[item["box"] for item in seg.get("avoid",[]) if overlaps(window,item.get("at",[0,n]))]
        for box in candidates:
            x,y,p,q=box
            dx,dy=layer.get("enter",[0,0]);ex,ey=layer.get("exit",[0,0])
            margin={"seam":15,"chapter":18,"ruler":12,"end":3,"orbit":8}.get(layer["kind"],0)
            hull=[x+min(dx,ex,0)-margin,y+min(dy,ey,0)-margin,
                  p+max(dx,ex,0)-min(dx,ex,0)+2*margin,q+max(dy,ey,0)-min(dy,ey,0)+2*margin]
            if not (0<=x<x+p<=w and 0<=y<y+q<=h):continue
            if layer["kind"]=="focus":
                # A focus reticle is hollow. Only the four corner strokes can cover a control.
                d=round(min(p,q)*.22)+6
                occupied=[[a-d,b-d,2*d,2*d] for a in (x,x+p) for b in (y,y+q)]
                if layer.get("pulse"):occupied.extend([[x-8,y-8,p+16,16],[x-8,y+q-8,p+16,16],
                                                    [x-8,y-8,16,q+16],[x+p-8,y-8,16,q+16]])
            elif layer["kind"]=="sweep":occupied=[[0,0,w,h]]
            else:occupied=[hull]
            if any(hits(region,zone) for zone in avoid for region in occupied):continue
            if layer["kind"]=="column":
                from components.vertical import measure
                width,height,_=measure(layer)
                if width>p or height>q:continue
            if layer["kind"] in ("reveal","type","metric","end","chapter") and "text" in layer:
                from motion import copy_layout
                if copy_layout(layer,p,q) is None:continue
            if box!=candidates[0]:layer["box"]=box
            placed.append(layer);break
        else:raise ValueError(f"{seg['id']} 的 {layer['kind']} 不能避开保护区或字号太小；换位置、分行或缩文案")
    need(placed,"隐藏全部图层后没有可见内容")
    seg["layers"]=placed

def check_locks(folder,project,assets):
    if not project.get("parent"):return
    base=folder/"versions"/ident(project["parent"])
    need((base/"result.json").is_file(),"父版本未完成")
    prev=read(base/"project.json"); old=read(base/"sources.lock.json")
    now={s["id"]:s for s in project["segments"]}
    cursor=0; offsets={}
    for s in project["segments"]:
        offsets[s["id"]]=cursor;cursor+=s["frames"]
    origin=0
    for s in prev["segments"]:
        sid=s["id"];locks=set(s.get("locks",[]))
        if s.get("protect"):locks.update(["duration","picture"])
        if "layer_policy" in s:locks.update(["duration","picture","audio"])
        if any(t.get("locked") for t in s.get("sound",[])):locks.add("audio")
        if prev.get("audio") and prev["audio"].get("locked"):locks.add("audio")
        if locks:
            need(sid in now and set(s.get("locks",[]))<=set(now[sid].get("locks",[])),sid+" 不允许删除或隐式解锁")
            t=now[sid]
            need(prev["canvas"]==project["canvas"] and s["frames"]==t["frames"],sid+" 锁定段时长或画幅被改变")
            need(not s.get("protect") or t.get("protect"),sid+" 不能取消保护")
            if "layer_policy" in s:
                need(t.get("layer_policy")==s["layer_policy"] and origin==offsets[sid]
                     and s.get("markers")==t.get("markers"),sid+" 不能更换本次叠加范围或移动源时钟")
            sources=[]
            if "picture" in locks:
                need(all(s.get(k)==t.get(k) for k in ("layers","clean_layers","bg","avoid","scene")) and
                     prev["accent"]==project["accent"],sid+" 画面已锁")
                sources+=s["layers"]+s.get("clean_layers",[])
            if "audio" in locks:
                need(s.get("sound")==t.get("sound") and prev.get("audio")==project.get("audio"),sid+" 原声不可换、变速或叠加")
                sources+=s.get("sound",[])
                if prev.get("audio"):
                    need(origin==offsets[sid],sid+" 锁定的整轨原声不能错位")
                    sources.append(prev["audio"])
            for layer in sources:
                if "src" in layer:
                    ref=layer["src"]
                    need(ref in assets and old[ref]==assets[ref]["sha256"],sid+" 锁定源文件已改变")
        origin+=s["frames"]

def _subtitle_time(frame,fps):
    n=round(Fraction(frame*1000,fps))
    return f"{n//3600000:02d}:{n//60000%60:02d}:{n//1000%60:02d},{n%1000:03d}"

def project_timeline(rows,canvas,assets):
    fps=canvas[2]; origin=rows[0]["offset"]
    cues=[];sections=[];marks=[];last_end=0
    for row in rows:
        s=row["seg"];offset=row["offset"]-origin;n=s["frames"]
        section=dict(id=s["id"],label=s.get("label",s["id"]),offset=offset,global_frame=row["offset"],
                     frames=n,sources=[],captions=[],markers=[],labels=[])
        for i,L in enumerate(s["layers"]):
            a,b=L.get("at",[0,n])
            if L.get("text"):
                section["labels"].append(dict(at=[a,b],text=L["text"],name=L.get("name"),layer=i,box=L.get("box")))
            if "src" not in L:continue
            asset=assets[L["src"]]
            start=L.get("still",L.get("start",0))
            speed=L.get("speed",1)
            fixed="still" in L or asset["duration"] is None
            section["sources"].append(dict(id=L["src"],sha256=asset["sha256"],at=[a,b],layer=i,
                source_s=[start,start if fixed else round(start+(b-a)/fps*speed,9)],speed=0 if fixed else speed,
                time_base=asset.get("time_base"),rotation=asset.get("rotation",0)))
            if "time_map" in L:
                from components.drivers import indices
                table=indices(L,b-a)
                section["sources"][-1].update(speed=None,source_frames=table,
                    source_s=[start,round(start+(table[-1]+1)/fps,9)])
        for m in s.get("markers",[]):
            if "frame" not in m:continue
            mark=dict(label=m["label"],frame=m["frame"],local_frame=offset+m["frame"],global_frame=row["offset"]+m["frame"])
            section["markers"].append(mark);marks.append(mark)
        for cue in sorted(s.get("captions",[]),key=lambda c:c["at"]):
            a,b=frame_span(cue["at"],n)
            need(offset+a>=last_end,"外置字幕交叠，请先校正时间")
            last_end=offset+b
            section["captions"].append(cue)
            cues.append(f"{len(cues)+1}\n{_subtitle_time(a+offset,fps)} --> {_subtitle_time(b+offset,fps)}\n{cue['text']}\n")
        sections.append(section)
    return dict(global_offset=origin,frames=sum(s["frames"] for s in sections),fps=fps,
                sections=sections,markers=marks),"\n".join(cues)

def write_timeline(target,rows,canvas,assets):
    data,srt=project_timeline(rows,canvas,assets)
    save(target/"timeline.json",data)
    hashes={"timeline.json":digest(target/"timeline.json")}
    if srt:
        (target/"captions.srt").write_text(srt,encoding="utf-8-sig",newline="\n")
        hashes["captions.srt"]=digest(target/"captions.srt")
    for name in ("project.json","sources.lock.json"):
        hashes[name]=digest(target/name)
    return hashes

def locate(timeline,frame):
    fps=timeline["fps"];origin=timeline["global_offset"]
    need(0<=frame<timeline["frames"],"帧超出成片")
    s=next(i for i in timeline["sections"] if i["offset"]<=frame<i["offset"]+i["frames"])
    k=frame-s["offset"];source=[]
    for item in s["sources"]:
        a,b=item["at"]
        if not a<=k<b:continue
        x,y=item["source_s"]
        if "source_frames" in item:
            index=item["source_frames"][k-a]
            source.append(dict(asset=item["id"],source_s=round(x+index/fps,9),
                               grid_frame=index,layer=item["layer"]))
            continue
        pos=map_to_source([(x,y,0,item["speed"])],(k-a)/fps) if item["speed"] else x
        source.append(dict(asset=item["id"],source_s=pos,layer=item["layer"]))
    return dict(segment=s["id"],segment_frame=k,frame=frame,global_frame=origin+frame,
                global_s=round((origin+frame)/fps,6),sources=source)
