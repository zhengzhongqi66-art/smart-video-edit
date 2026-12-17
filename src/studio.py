"""Folder-to-project entry for Codex. No user-authored Python, UI or semantic guesses."""
import argparse
import json
import math
import os
from pathlib import Path
from copy import deepcopy

from pipeline import ROOT,TYPES,need,ident,read,local,save,plan,bind,clock
from storyboard import compile_story
from direction import apply, LOOKS

RESERVED={"参考","参考片","对标","对标片","references","reference","ref","草稿","待确认","未授权"}
def blocked(record):
    return any(part.casefold() in RESERVED for part in Path(record["path"]).parts)

def pack(data,root,brief):
    """A deterministic proposal from measurements; semantic instructions take precedence."""
    need(not any(k in brief for k in ("reference","reference_path","target_reference","reference_sha256")),
         "检测到指定对标，不允许按画幅排序代替。请用 match 同源定位或 storyboard 按证据改编")
    kind=brief["type"]
    need(kind in TYPES and brief["title"].strip(),"缺少内容类型或标题")
    width,height,fps=brief.get("canvas",read(ROOT/"templates"/(kind+".json"))["canvas"])
    need(fps in (24,25,30),"时间轴帧率不受支持")
    p=brief.get("product")
    if kind=="commerce":need(p and p.get("id"),"新电商项目需要当前商品 ID，不能沿用旧品")
    need(data["schema"]=="source-inventory/v1","仅接受素材扫描清单")
    need(brief.get("audio","original") in ("none","original"),"错误的原声策略")
    assets=data["assets"];lookup={}
    for ref,m in assets.items():
        for name in [ref,m["path"],*m.get("aliases",[])]:
            lookup[str(name).replace("\\","/")]=ref
    def resolve(value):
        value=str(value).replace("\\","/")
        need(value in lookup,f"未能在当前输入目录定位素材 {value}")
        return lookup[value]
    allowed=brief.get("approved",[])
    need(allowed=="sources" or isinstance(allowed,list),"选用范围必须明确")
    approved=set(assets) if allowed=="sources" else {resolve(i) for i in allowed}
    rejected=[];confirmed={};ranked=[]
    for ref,m in assets.items():
        if m["kind"]=="srt" and m.get("status")=="timecodes_only":continue
        if ref not in approved or not m["usable"] or blocked(m) or m.get("status") in ("failed","partial"):
            rejected.append(dict(id=ref,reason="未纳入可剪范围、仅供参考或不完整"));continue
        path=local(root,m["path"])
        need(path.is_relative_to(root),"素材不在指定输入目录")
        if m["kind"]=="srt":continue
        confirmed[ref]=dict(path=path.as_posix(),sha256=m["sha256"],role="source",confirmed=True)
        if p:confirmed[ref]["product"]=p["id"]
        if m["kind"] not in ("video","image"):continue
        w,h=m["dims"]
        fit=min((w/h)/(width/height),(width/height)/(w/h))
        sharp=min(1,w*h/(width*height))
        # Technical priority is not evidence that the content is correct.
        ranked.append((round(.65*fit+.25*sharp+.1*int(m["kind"]=="video"),6),ref))
    ranked.sort(key=lambda pair:(-pair[0],pair[1]))
    need(ranked,"该目录没有确认可用的画面素材；参考和待确认项不能直接加入剪辑")
    explicit=brief.get("shots")
    need(explicit is not None or kind!="tutorial",
         "录屏不等于教程：用 explain 操作讲解，或由 Codex 按实际操作明确步骤顺序")
    if explicit is None:
        sequence=[dict(src=ref) for _,ref in ranked]
    else:
        need(isinstance(explicit,list) and explicit,"镜头清单不可为空")
        sequence=deepcopy(explicit)
    board=dict(mode="cut",type=kind,title=brief["title"],canvas=[width,height,fps],assets=confirmed,body=[])
    if p:board["product"]=p
    items={};cursor=0
    # Explicit montage policy only affects unlocked, silent sources. Never truncate speech automatically.
    for i,item in enumerate(sequence):
        ref=resolve(item["src"])
        need(ref in confirmed and assets[ref]["kind"] in ("image","video"),"选镜未获准、仅供参考或非画面")
        m=assets[ref]; item["dims"]=m["dims"]
        tag=ident(item.get("id",f"s{i+1:02d}"))
        need(tag not in items,"段 ID 重复")
        voice=bool(m.get("audio")) and brief.get("audio","original")=="original"
        if "range" in item:
            source_range=item["range"]
        else:
            if m["kind"]=="video":
                max_len=min(m["duration"],m["audio"]) if voice else m["duration"]
                length=math.floor(max_len*fps+.00001)
                if brief.get("montage_s") and not voice and not item.get("protect"):
                    length=min(length,round(brief["montage_s"]*fps))
            else:length=round(fps*brief.get("still_s",3))
            need(length>0,"选用素材不足一帧")
            source_range=[0,length/fps]
        shot=dict(id=tag,src=ref,range=source_range,label=item.get("heading") or item.get("label") or
                  (brief["title"] if i==0 else f"镜头 {i+1}"),
                  reason=item.get("reason","按明确的任务顺序" if explicit else "按画幅适配与有效分辨率排序，人物和动作待核"),
                  evidence=item.get("evidence","metadata"))
        for field in ("markers","pauses","avoid","protect","claims","line","action","srt_offset","captions"):
            if field in item:shot[field]=item[field]
        if item.get("srt"):
            captions=resolve(item["srt"])
            need(captions in approved and assets[captions]["kind"]=="srt" and not blocked(assets[captions])
                 and assets[captions].get("status")=="timecodes_only" and not assets[captions].get("invalid_cues"),"字幕未核可")
            from pipeline import digest
            need(digest(local(root,assets[captions]["path"]))==assets[captions]["sha256"],"字幕内容已改变")
            shot["srt"]=assets[captions]["path"]
        for cue in item.get("sound",[]):
            shot.setdefault("sound",[]).append({**cue,"src":resolve(cue["src"])})
        if voice and "sound" not in item:
            shot["sound"]=[dict(src=ref,track="original",locked=True)]
        if "music" in brief and not any(c["track"]=="original" for c in shot.get("sound",[])):
            need(not shot.get("pauses"),"跳剪后请在保留片段上明确音乐落点")
            shot.setdefault("sound",[]).append(dict(track="music",src=resolve(brief["music"]),
                                         start=cursor/fps,gain_db=brief.get("music_db",-14)))
        if "music" in brief and any(c["track"]=="original" for c in shot.get("sound",[])):
            rejected.append(dict(id=tag,reason="原声展示不附加配乐"))
        cursor+=round((source_range[1]-source_range[0])*fps)
        items[tag]=item
        board["body"].append(shot)
    compiled=compile_story(board,base=root)
    project=compiled["project"]
    expanded={}
    for seg in project["segments"]:
        sid=seg["id"]
        parent=sid if sid in items else sid.rsplit("_",1)[0]
        need(parent in items,"源镜头未定位")
        expanded[sid]=items[parent]
    project=apply(project,brief,expanded)
    if "kit" in brief:
        import library
        project=library.apply(project,brief["kit"],expanded)
    if any(s.get("layer_policy") for s in expanded.values()):
        from components.layer_policy import install
        install(project,expanded)
    if "shot_map" in brief:
        project["shot_map"]=ident(brief["shot_map"])
    project["source_selection"]=dict(ranked=[dict(id=r,technical_score=k) for k,r in ranked],
        excluded=rejected,technical_only=not explicit,scope="本机参数与抽样；语义只引用明确证据")
    return project

def intake(folder,root,brief,inventory=None):
    from inventory import scan
    from pipeline import digest
    need(not folder.exists(),"项目已存在，请通过版本修订，不覆盖")
    from inventory import _root
    root=_root(root).resolve()
    need(root.name.casefold() not in RESERVED and not root.is_relative_to(folder) and
         not folder.resolve().is_relative_to(root),"只接受独立的可剪素材目录，不把参考目录或项目输出混入")
    data=inventory if inventory is not None else scan(root)
    project=pack(data,root,brief)
    # Publish the new working copy only after a complete bind and preflight.
    folder.parent.mkdir(exist_ok=True,parents=True)
    staged=folder.parent/(".intake-"+clock())
    staged.mkdir()
    save(staged/"inventory.json",data)
    save(staged/"brief.json",brief)
    save(staged/"project.json",project)
    (staged/"创作单.md").write_bytes((ROOT/"templates/创作单.md").read_bytes())
    bind(staged,project)
    rows,audio,assets,n=plan(staged,project)
    need(not folder.exists(),"项目 ID 已被占用")
    staged.rename(folder)
    return dict(id=folder.name,title=project["title"],frames=n,seconds=n/project["canvas"][2],
        segments=[r["seg"]["id"] for r in rows],sound=bool(audio),
        selection=project["source_selection"],inventory=(folder/"inventory.json").as_posix())

def cli(argv):
    from director import project_folder
    from inventory import scan
    parser=argparse.ArgumentParser(prog="director.cmd studio")
    parser.add_argument("id",type=ident)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--scan",action="store_true")
    parser.add_argument("--brief")
    parser.add_argument("--inventory")
    parser.add_argument("--type",choices=TYPES)
    parser.add_argument("--title")
    parser.add_argument("--product")
    parser.add_argument("--look",choices=LOOKS)
    parser.add_argument("--mute",action="store_true")
    parser.add_argument("--approved-sources",action="store_true")
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--pitch")
    a=parser.parse_args(argv)
    folder=project_folder(a.id)
    if a.scan:
        need(not a.preview and not a.only,"清点不渲染")
        data=scan(a.folder)
        work=ROOT/".local"/"inventories"
        work.mkdir(parents=True,exist_ok=True)
        index=work/(a.id+"-"+clock()+".json")
        save(index,data)
        print(json.dumps(dict(index=index.as_posix(),counts=data.get("counts"),candidates=[
            {k:m.get(k) for k in ("id","kind","path","duration","audio","dims","status","usable")}
            for m in data["assets"].values()]),ensure_ascii=False))
        return
    if a.brief:
        brief=read(local(Path.cwd(),a.brief))
        need(not any([a.type,a.title,a.product,a.look,a.mute]),"使用创作计划时勿同时传入另一个创作方案")
    else:
        need(a.type and a.title,"需要明确类型与标题")
        brief={"type":a.type,"title":a.title}
        if a.product:brief["product"]={"id":a.product,"facts":{}}
        if a.look:brief["look"]=a.look
        if a.mute:brief["audio"]="none"
    if a.approved_sources:brief["approved"]="sources"
    need(not a.only or a.preview,"仅渲染指定段需 --preview")
    if a.pitch or brief.get("type")=="tutorial":
        from planning import load
        load(a.id,a.pitch,brief["type"])
    measured=read(local(Path.cwd(),a.inventory)) if a.inventory else None
    info=intake(folder,a.folder,brief,measured)
    info["excluded_count"]=len(info["selection"].pop("excluded"))
    print(json.dumps(info,ensure_ascii=False),flush=True)
    if a.preview:
        import subprocess as sp,sys
        args=[sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"render",a.id]
        if a.only:args+=["--only",ident(a.only)]
        if a.pitch:args+=["--pitch",a.pitch]
        return sp.call(args,cwd=ROOT)
