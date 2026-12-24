"""New local Jianying drafts only. Explicit offline installation."""
import jy_home
import json
import math
import re
import shutil
import subprocess as sp
import time
import uuid
from pathlib import Path

from pipeline import digest, need, read, save
from unified_fx import cached, split


def uid():
    return str(uuid.uuid4()).upper()


def position(w,h,x,y):
    return dict(x=2*x/w-1,y=1-2*y/h)


def cover(w,h,dims,crop):
    sw,sh = dims
    x,y,cw,ch = crop or (0,0,sw,sh)
    need(0<=x<x+cw<=sw and 0<=y<y+ch<=sh,"裁切越界")
    ratio = max(w/cw,h/ch)
    z = ratio/min(w/sw,h/sh)
    return dict(scale=dict(x=z,y=z),transform=position(w,h,w/2+(sw/2-x-cw/2)*ratio,
                                                       h/2+(sh/2-y-ch/2)*ratio))


def destination(root,name):
    need(re.fullmatch(r"[\w一-龥 ·-]{1,80}",name) and name.strip(" .")==name and
         not re.fullmatch(r"CON|AUX|PRN|NUL|COM\d|LPT\d",name,re.I),"不安全的草稿名称")
    path = root/name
    need(root.resolve()==root and path.resolve()==path and not path.exists(),"草稿已存在或路径重定向")
    return path


def clip(mid,a,b,level,us):
    need(b>a>=0,"无效片段")
    return dict(id=uid(),material_id=mid,source_timerange=None,
        target_timerange=dict(start=us(a),duration=us(b)-us(a)),speed=1.,volume=0.,
        last_nonzero_volume=1.,extra_material_refs=[],render_index=level,track_render_index=0,
        track_attribute=0,visible=True,reverse=False,enable_adjust=True,enable_lut=True,
        common_keyframes=[],keyframe_refs=[],uniform_scale=dict(on=True,value=1.),
        clip=dict(alpha=1.,flip=dict(horizontal=False,vertical=False),rotation=0.,
                  scale=dict(x=1.,y=1.),transform=dict(x=0.,y=0.)))


def text_material(mid,text,style,subtitle,canvas,calibrated):
    x,y,w,h = style["box"]
    size = style["size"]
    cx,cy = x+w/2,y+h/2
    if calibrated and subtitle and size==61:
        size = 9.90
    elif calibrated and not subtitle and size==47:
        # Two measured layout classes: wider and shorter specification labels.
        wide = len(text)>=10
        size,cx,cy = (7.62,539,1772.5) if wide else (7.67,538.5,1772.5)
    else:
        size = round(size*9.9/61*1920/canvas[1],3)
    color = style.get("color","#ffffff")
    need(re.fullmatch("#[A-Fa-f0-9]{6}",color),"文字颜色需要 RGB")
    rgb = [n/255 for n in bytes.fromhex(color[1:])]
    ink = dict(fill=dict(alpha=1.,content=dict(render_type="solid",solid=dict(alpha=1.,color=rgb))),
               size=size,bold=style.get("weight",700)>=600,italic=False,underline=False,
               strokes=[dict(content=dict(solid=dict(alpha=1.,color=[.137,.055,.031])),width=.066)],
               range=[0,len(text.encode("utf-16-le"))//2])
    material = dict(id=mid,type="subtitle" if subtitle else "text",
                    content=json.dumps(dict(text=text,styles=[ink]),ensure_ascii=False),
                    typesetting=0,alignment=1,letter_spacing=0.,line_spacing=.02,line_feed=1,
                    line_max_width=min(1.,w/canvas[0]+.06),force_apply_line_max_width=False,
                    check_flag=15,global_alpha=1.)
    return material,position(*canvas[:2],cx,cy)


class Draft:
    def __init__(self,manifest):
        self.canvas = manifest["canvas"]
        self.frames = manifest["frames"]
        self.tracks = []
        self.entries = {}
        self.materials = {k:[] for k in ("videos","audios","texts","speeds","canvases",
            "material_animations","audio_fades","effects","transitions","stickers","masks")}
        self.ts = time.time_ns()//1000

    def us(self,frame):
        return round(frame*1000000/self.canvas[2])

    def track(self,kind,name):
        tr = dict(id=uid(),type=kind,name=name,is_default_name=False,attribute=0,flag=0,segments=[])
        self.tracks.append(tr)
        return tr["segments"]

    def register(self,asset,audio):
        sha = asset["sha256"]
        k = ("music" if audio else "video",sha)
        if k in self.entries:
            return self.entries[k]["id"]
        path = Path(asset["path"])
        need(path.is_file() and digest(path)==sha,"输出时发现素材发生变化")
        seconds = asset["audio_seconds" if audio else "seconds"]
        need(seconds and math.isfinite(seconds),"素材时长未知，暂不支持静帧或无声源抽音")
        duration = round(seconds*1e6)
        mid = uid()
        w,h = (0,0) if audio else asset["dims"]
        item = dict(id=mid,local_material_id=mid,path=path.as_posix(),duration=duration,
                    category_id="",category_name="local")
        if audio:
            self.materials["audios"].append(dict(**item,music_id=mid,type="extract_music",
                name=path.name,app_id=0,check_flag=3,copyright_limit_type="none",effect_id="",
                formula_id="",source_platform=0,wave_points=[]))
        else:
            crop = {v+"_"+u+"_"+a:int(u=="right" if a=="x" else v=="lower")
                    for u in ("left","right") for v in ("upper","lower") for a in "xy"}
            self.materials["videos"].append(dict(**item,material_id=mid,material_name=path.name,
                type="video",height=h,width=w,has_audio=bool(asset["audio_seconds"]),media_path="",
                crop=crop,crop_ratio="free",crop_scale=1.,check_flag=63487))
        self.entries[k] = dict(id=mid,create_time=self.ts//1000000,import_time=self.ts//1000000,
            import_time_ms=self.ts,duration=duration,enter_from=0,extra_info=path.name,
            file_Path=path.as_posix(),metetype=k[0],width=w,height=h,item_source=1,
            material_color_tag="",md5="",roughcut_time_range=dict(start=-1,duration=-1),
            sub_time_range=dict(start=-1,duration=-1),type=0)
        return mid

    def media(self,tr,asset,a,b,offset,level=0,speed=1.,audio=False):
        mid = self.register(asset,audio)
        s = clip(mid,a,b,level,self.us)
        sid = uid()
        self.materials["speeds"].append(dict(id=sid,mode=0,speed=speed,type="speed",curve_speed=None))
        duration = round(s["target_timerange"]["duration"]*speed)
        limit = round(asset["audio_seconds" if audio else "seconds"]*1e6)
        need(offset>=0 and 0<duration and offset+duration<=limit+1,"素材区间不足："+asset["path"])
        s.update(speed=speed,extra_material_refs=[sid],source_timerange=dict(start=offset,duration=duration))
        if audio:
            del s["clip"],s["uniform_scale"]
            s["volume"] = 1.
        tr.append(s)
        return s

    def files(self,path):
        tracks = [t for t in self.tracks if t["segments"]]
        for track in tracks:
            end = 0
            for s in track["segments"]:
                t = s["target_timerange"]
                need(t["start"]>=end and t["duration"]>0,"同轨重叠")
                end = t["start"]+t["duration"]
                need(end<=self.us(self.frames),"片段超出工程")
        w,h,fps = self.canvas
        g = math.gcd(w,h)
        platform = dict(app_id=3704,app_source="lv",app_version="5.9.0",os="windows")
        doc = dict(id=uid(),version=360000,new_version="110.0.0",fps=float(fps),
            duration=self.us(self.frames),canvas_config=dict(width=w,height=h,ratio=f"{w//g}:{h//g}"),
            platform=platform,last_modified_platform=platform,config=dict(maintrack_adsorb=True,
            material_save_mode=0),name="",tracks=tracks,materials=self.materials,
            render_index_track_mode_on=False,free_render_index_mode_on=False,relationships=[],
            keyframes={k:[] for k in ("adjusts","audios","effects","filters","handwrites","stickers","texts","videos")})
        rows = list(self.entries.values())
        meta = dict(draft_id=doc["id"],draft_name=path.name,draft_fold_path=path.as_posix(),
            draft_root_path=path.parent.as_posix(),draft_cover="draft_cover.jpg",draft_is_invisible=False,
            tm_duration=doc["duration"],tm_draft_create=self.ts,tm_draft_modified=self.ts,tm_draft_removed=0,
            draft_materials_size=sum(Path(x["file_Path"]).stat().st_size for x in rows),
            draft_materials=[dict(type=i,value=rows if i==0 else []) for i in (0,1,2,3,6,7,8)])
        store = dict(draft_materials=[],draft_virtual_store=[
            dict(type=0,value=[dict(creation_time=0,display_name="",filter_type=0,id="",import_time=0,
              import_time_us=0,material_color_tag="",sort_sub_type=0,sort_type=0,subdraft_filter_type=0)]),
            dict(type=1,value=[dict(child_id=x["id"],parent_id="") for x in rows]),dict(type=2,value=[])])
        return dict(content=doc,meta_info=meta,virtual_store=store)


def audit(out, manifest, base, staged_only=False):
    """Read back a pinned export. The desktop client may rewrite metadata."""
    from pipeline import local
    info = manifest["draft"]
    staged = out/"staged"
    path = staged if staged_only else Path(info["path"])
    installed = path.parent!=out
    need((not installed or path.parent==jy_home.library()) and path.resolve()==path and base.resolve()==base,
         "草稿或版本路径不符")
    def file(folder,name):
        f = folder/name
        need(f.resolve()==f and f.is_file(),"文件缺失或重定向："+name)
        return f
    result = read(file(base,"result.json"))
    need(result["sha256"]==manifest["sha256"]==digest(file(base,"movie.mp4")) and
         result["frames"]==manifest["frames"] and result["canvas"]==manifest["canvas"],
         "成片和导出清单不一致")
    for name in ("project.json","sources.lock.json"):
        need(digest(file(base,name))==result["sidecars"][name],"版本快照已变化")
    project = read(base/"project.json")
    locks = read(base/"sources.lock.json")
    hashes = info.get("staged_sha256")
    for name in ("draft_content.json","draft_virtual_store.json","draft_cover.jpg","draft_meta_info.json"):
        original = digest(file(staged,name))
        if hashes is not None:
            need(original==hashes.get(name),"留存包与导出回执不符："+name)
        if not staged_only and name!="draft_meta_info.json":
            need(original==digest(file(path,name)),"草稿已编辑或格式有变，需重新核对："+name)
    if hashes is not None:
        need(digest(file(out,"mapping.json"))==hashes.get("mapping.json"),"映射表与导出回执不符")
    doc = read(path/"draft_content.json")
    meta = read(file(path,"draft_meta_info.json"))
    store = read(path/"draft_virtual_store.json")
    rows = next((v["value"] for v in meta["draft_materials"] if v["type"]==0),[])
    children = next((v["value"] for v in store["draft_virtual_store"] if v["type"]==1),[])
    materials = {x["id"]:x for kind in ("videos","audios") for x in doc["materials"][kind]}
    ids = set(materials)
    refs = {s["material_id"] for t in doc["tracks"] if t["type"]!="text" for s in t["segments"]}
    need(ids==refs=={m["id"] for m in rows}=={c["child_id"] for c in children}
         and len(ids)==len(rows)==len(children)==info["media"],"素材库、轨道或虚拟目录不一致")
    for m in rows:
        need(Path(m["file_Path"])==Path(materials[m["id"]]["path"]),"素材登记路径不一致")
    verified = {}
    def check(mid,asset):
        p = local(base,materials[mid]["path"])
        need(p==local(base,asset["path"]),"引用路径与清单不符")
        if p not in verified:
            verified[p]=digest(p)
        need(verified[p]==asset["sha256"],"草稿引用的素材已改变："+p.name)
    fps = manifest["canvas"][2]
    us = lambda f: round(f*1000000/fps)
    length = us(manifest["frames"])
    need(doc["duration"]==length and doc["fps"]==fps and meta["tm_duration"]==length,
         "草稿时钟不符")
    tracks = doc["tracks"]
    counts = [[t["name"],len(t["segments"])] for t in tracks]
    need(counts==[list(pair) for pair in info["tracks"]],"轨道清单不一致")
    for t in tracks:
        end = 0
        for s in t["segments"]:
            clock = s["target_timerange"]
            need(clock["start"]>=end and clock["duration"]>0 and
                 (t["type"]!="video" or clock["start"]==end),"轨道重叠或画面缺口")
            end = clock["start"]+clock["duration"]
            if t["type"]=="video" and t["name"]=="透明包装":
                check(s["material_id"],manifest["overlay"])
        need(end<=length and (t["type"]!="video" or end==length),"画面未铺满或轨道越界")
    mapping = read(file(out,"mapping.json"))
    video = tracks[0]["segments"]
    need(len(mapping)==len(video)==len(project["segments"]),"原片映射缺失")
    start = 0
    for row,s,scene in zip(mapping,video,project["segments"]):
        layer = scene["layers"][0]
        ref = layer["src"]
        end = start+scene["frames"]
        asset = manifest["assets"][ref]
        need(row["shot"]==scene["id"] and row["segment"]==s["id"]
             and row["material"]==s["material_id"] and row["sha256"]==locks[ref]==asset["sha256"]
             and row["source_us"]==s["source_timerange"] and row["frames"]==[start,end]
             and row["source_us"]["start"]==round(layer.get("start",0)*1e6)
             and s["target_timerange"]==dict(start=us(start),duration=us(end)-us(start)),
             "源片、帧区间与剪映片段不一致")
        check(s["material_id"],asset)
        start=end
    audio = {s["id"]:(t["name"],s) for t in tracks if t["type"]=="audio" for s in t["segments"]}
    need(len(audio)==len(manifest["audio"]) and set(audio)=={a["segment"] for a in manifest["audio"]},
         "声音映射缺失")
    for a in manifest["audio"]:
        kind,s = audio[a["segment"]]
        x,y = a["start"],a["start"]+a["frames"]
        need(kind==a["kind"] and s["material_id"]==a["material"] and
             s["target_timerange"]==dict(start=us(x),duration=us(y)-us(x)) and
             s["source_timerange"]["start"]==round(a["offset_s"]*1e6),"分轨时间或素材不一致")
        check(a["material"],a["asset"])
    return dict(technical="pass",client_tested=False,frames=manifest["frames"],media=len(ids),
                home_indexed=jy_home.indexed(path,meta) if installed else None,
                scope="staged" if staged_only else "destination",recorded_hashes=hashes is not None,
                tracks=counts,metadata_changed=None if staged_only else digest(file(staged,"draft_meta_info.json"))!=
                digest(path/"draft_meta_info.json"))


def export(project,manifest,out,root,name,install,calibrated):
    from unified import register
    target = jy_home.library() if install else out
    need(target.is_dir(),"未找到本机默认草稿目录")
    path = destination(target,name)
    texts,effects = split(project,calibrated)
    draft = Draft(manifest)
    video = draft.track("video","原片")
    mapping = []
    pos = 0
    for scene in project["segments"]:
        layer = scene["layers"][0]
        asset = manifest["assets"][layer["src"]]
        end = pos+scene["frames"]
        s = draft.media(video,asset,pos,end,round(layer.get("start",0)*1e6),speed=layer.get("speed",1))
        s["clip"].update(cover(*draft.canvas[:2],asset["dims"],layer.get("crop")))
        mapping.append(dict(shot=scene["id"],segment=s["id"],material=s["material_id"],
                            sha256=asset["sha256"],frames=[pos,end],source_us=s["source_timerange"]))
        pos = end
    need(pos==draft.frames,"版本时钟不符")
    for i,rows in enumerate(texts):
        tr = draft.track("text",["字幕","规格"][i])
        for a,b,text,style in rows:
            s = clip(uid(),a,b,14000+i,draft.us)
            mat,xy = text_material(s["material_id"],text,style,i==0,draft.canvas,calibrated)
            draft.materials["texts"].append(mat)
            s["clip"]["transform"] = xy
            tr.append(s)
    sounds = {}
    for row in manifest["audio"]:
        kind = row["kind"]
        if kind not in sounds:
            sounds[kind] = draft.track("audio",kind)
        s = draft.media(sounds[kind],row["asset"],row["start"],row["start"]+row["frames"],
                        round(row["offset_s"]*1e6),len(sounds)-1,audio=True)
        row.update(segment=s["id"],material=s["material_id"])
    fx = cached(root/"fx",project,effects)
    if fx:
        art = register(root,fx[0])
        manifest["overlay"] = art
        tr = draft.track("video","透明包装")
        draft.tracks.insert(1,draft.tracks.pop())
        breaks = project.get("overlay_cuts",[])
        need(all(type(f)==int and 0<f<pos for f in breaks),"包装切点越界")
        cuts = sorted({0,pos,*breaks}|{f for a,b,*_ in texts[1] for f in (a,b)})
        for a,b in zip(cuts,cuts[1:]):
            draft.media(tr,art,a,b,draft.us(a),1)
    files = draft.files(path)
    indexed = {e["id"] for e in files["meta_info"]["draft_materials"][0]["value"]}
    children = files["virtual_store"]["draft_virtual_store"][1]["value"]
    refs = {s["material_id"] for t in files["content"]["tracks"] if t["type"]!="text"
            for s in t["segments"]}
    need(refs==indexed=={e["child_id"] for e in children} and len(indexed)==len(children),
         "素材库索引和时间线不一致")
    staged = out/"staged"
    staged.mkdir()
    for k,obj in files.items():
        f = staged/("draft_"+k+".json")
        save(f,obj)
        need(read(f)==obj,"草稿回读失败")
    sp.run(["ffmpeg","-v","error","-n","-nostdin","-protocol_whitelist","file,pipe",
            "-i",manifest["mp4"],"-frames:v","1",
            "-vf","scale=480:-2",str(staged/"draft_cover.jpg")],check=True)
    save(out/"mapping.json",mapping)
    hashes = {"mapping.json":digest(out/"mapping.json")}
    info = dict(path=str(path),fx_hit=fx[1] if fx else None,media=len(draft.entries),
                staged_sha256=hashes,client_tested=False,home_indexed=None,
                tracks=[(t["name"],len(t["segments"])) for t in files["content"]["tracks"]])
    if not install:
        publish(path,staged,hashes)
        return info
    with jy_home.locked(target):
        before,_ = jy_home.snapshot(target)
        meta = files["meta_info"]
        after = jy_home.append(target,before,meta)
        backup = out/jy_home.BACKUP
        with backup.open("xb") as f:
            f.write(before)
        need(backup.read_bytes()==before,"首页索引备份失败")
        info.update(backup=str(backup),backup_sha256=digest(backup),home_indexed=False)
        need(jy_home.library()==target,"草稿目录已改变")
        publish(path,staged,hashes)
        save(out/"manifest.json",dict(manifest,draft=info))
        jy_home.replace(target,before,after)
        need(jy_home.indexed(path,meta),"首页收录未确认")
        info["home_indexed"]=True
    return info


def publish(path,staged,hashes):
    path.mkdir()
    for src in staged.iterdir():
        dst = path/src.name
        with src.open("rb") as inp,dst.open("xb") as output:
            shutil.copyfileobj(inp,output)
        hashes[src.name]=digest(src)
        need(hashes[src.name]==digest(dst),"输出文件不一致")
