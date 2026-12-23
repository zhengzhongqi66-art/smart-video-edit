"""Version-bound changes. Validate a working copy in memory before touching the draft."""
from copy import deepcopy
import os
import re
from pathlib import Path
from uuid import uuid4

import pipeline as p
from pipeline import need, read, digest, ident


def _pairs(values):
    seen=set()
    for pair in values:
        name,eq,value=pair.partition("=")
        need(eq and name and value and name not in seen,"必须给出不重复的 名称=值")
        seen.add(name)
        yield name,value


def _extend(seg,delta,project):
    old=seg["frames"]
    n=old+delta
    need(n>0 and delta!=0,"时长调整不能为空或删完整段")
    need(not seg.get("protect") and not seg.get("locks") and not any(c.get("locked") for c in seg.get("sound",[])),
         "保护段或锁定轨不能调整时长")
    need(not project.get("conform"),"同源匹配时钟不能手动拉长，请重新对位")
    need(not project.get("audio"),"整轨与下游镜头会错位，先明确句间切点并转分轨")
    need(not any(k in seg for k in ("source_lock","end_lock")),"源时间已锁定")
    # Never slide dialogue, a meaningful caption, a sound effect, or a recorded click to fill time.
    for layer in seg["layers"]+seg.get("clean_layers",[])+seg.get("avoid",[]):
        if "at" not in layer:continue
        a,b=layer["at"]
        if b==old and (a==0 or layer.get("kind") not in ("media","sweep","seam")):
            layer["at"]=[a,n]
        need(a<layer["at"][1]<=n,"会截断已有图层或操作窗口")
    for cue in seg.get("sound",[]):
        if "sample_at" in cue:
            need(cue["sample_at"][1]<=n*(48000//project["canvas"][2]),"会剪掉现有声音采样")
            continue
        a,b=cue.get("at",[0,old])
        if b==old and cue["track"] in ("original","music") and delta>0:
            if "at" in cue:cue["at"]=[a,n]
        else:
            need(b<=n,"会截断声音，请先确认允许的切口")
            if "at" not in cue:cue["at"]=[a,b]
    # A requested duration change is not permission to crop an action or truncate captions.
    need(all(c["at"][1]<=n for c in seg.get("captions",[])),"会截断外置字幕")
    seg["frames"]=n


def _copy_check(project,seg,layer,text):
    # A text-only revision cannot import a claim from a different shot or product.
    assembly=project.get("initial_assembly",{})
    product=assembly.get("product")
    if project["type"]!="commerce" and not product:return
    from storyboard import amounts,check_copy
    old=amounts(layer["text"])
    if old:
        need(old==amounts(text),"修改或删除既有价量前请明确确认并重新绑定对应镜头")
    if not amounts(text):return
    matches=[d for d in assembly.get("decisions",[]) if d.get("id")==seg["id"]]
    need(product and product.get("id") and len(matches)==1,"价量缺本品镜头依据，需重新绑定")
    shot=matches[0]
    src=shot.get("src")
    need(any(l.get("src")==src and l["kind"]=="media" for l in seg["layers"])
         and project["assets"][src].get("product")==product["id"],"价量镜头与当前商品不匹配")
    check_copy(dict(text=text,claims=shot.get("claims",[])),product,seg["id"])


def _displayed_box(origin,receipt,before,sid,name):
    # The original layout may have moved the title to a secondary cell. Work from what
    # was actually displayed, not the template's first choice or a newly edited label.
    file=origin/"timeline.json"
    need(file.resolve()==file and digest(file)==receipt.get("sidecars",{}).get("timeline.json"),
         "缺少可核实的成片位置")
    sections=[s for s in read(file)["sections"] if s["id"]==sid]
    need(sections and receipt.get("variant")!="clean","本次预览不包含该包装层")
    labels=[l for l in sections[0]["labels"] if l.get("name")==name]
    if labels:
        need(len(labels)==1 and labels[0].get("box"),"成片位置不唯一")
        return labels[0]["box"]
    # A focus frame has no text label. Reapply the same avoidance rules to its parent.
    from editclock import layout
    seg=deepcopy(next(s for s in before["segments"] if s["id"]==sid))
    layout(seg,before["canvas"],False)
    boxes=[l["box"] for l in seg["layers"] if l["kind"]=="focus" and l.get("name")==name]
    need(len(boxes)==1,"找不到实际可见的位置")
    return boxes[0]


def _music(before,project,locks):
    """Carry only an explicitly approved continuous bed on its original sample clock."""
    import soundguard
    from soundtrack import RATE
    music=soundguard.coverage(before)["tracks"].get("music")
    if not music:return []
    design=before.get("audio_design",{})
    step=RATE//project["canvas"][2]
    shift=0
    effects=[]
    for prior,seg in zip(before["segments"],project["segments"]):
        for old,cue in zip(prior.get("sound",[]),seg.get("sound",[])):
            if cue["track"]!="music":continue
            def samples(c,n):
                return c["sample_at"] if "sample_at" in c else [u*step for u in c.get("at",[0,n])]
            a,b=samples(old,prior["frames"])
            x,y=samples(cue,seg["frames"])
            if not shift and (a,b)==(x,y):continue
            src=cue["src"]
            need(not music["gaps"] and not music["jumps"] and design.get("mode")=="bed"
                 and design.get("src")==src and locks[src]==design.get("approved_source_sha256"),
                 "配乐不是已确认的完整连续音源，不能按画面时长自动顺移")
            need(not cue.get("locked") and "audio" not in seg.get("locks",[]),seg["id"]+" 原音轨已锁，不能顺移配乐")
            start=round(old.get("start",0)*RATE)
            shifted=start+shift+x-a
            if shifted!=start:cue["start"]=shifted/RATE
            effects.append(dict(segment=seg["id"],src=src,before_samples=[start,start+b-a],
                                after_samples=[shifted,shifted+y-x]))
        shift+=(seg["frames"]-prior["frames"])*step
    now=soundguard.coverage(project)["tracks"]["music"]
    need(not now["jumps"] and not now["gaps"],"配乐调整会产生空档或跳点，请先确认剪点")
    return effects


def _check_bounds(project,rows,mix,assets):
    # Recheck the actual enlarged/shifted windows, including restricted subranges.
    from storyboard import source_gate
    from editclock import project_timeline
    from soundtrack import RATE
    def check(ref,a,b):
        if b>a:source_gate(project["assets"][ref],None,[a,b])
    timeline,_=project_timeline(rows,project["canvas"],assets)
    for section in timeline["sections"]:
        for src in section["sources"]:check(src["id"],*src["source_s"])
    if mix:
        for c in mix["spec"]["clips"]:
            check(c["src"],c["source_sample"]/RATE,(c["source_sample"]+c["end"]-c["begin"])/RATE)


def _working_key(folder):
    hashes={}
    for name in ("project.json","sources.lock.json"):
        file=folder/name
        need(file.resolve()==file,"工作稿重定向")
        hashes[name]=digest(file) if file.exists() else None
    return hashes


def _check_prior(folder,report):
    expected=report.get("working_key")
    if expected is None:return  # the relink and sound-design workflows have their own guards
    need(_working_key(folder)==expected,"预检后工作稿已变化，不覆盖")
    if not report.get("changes") or not expected["project.json"]:return  # explicit restore
    draft=read(folder/"project.json")
    if not draft.get("parent"):return
    parent=folder/"versions"/ident(draft["parent"])
    if (parent/"project.json").is_file() and draft==dict(read(parent/"project.json"),parent=parent.name) and \
       digest(parent/"sources.lock.json")==expected["sources.lock.json"]:
        return  # an explicitly restored project is not a pending edit
    for file in (folder/"versions").glob("*/result.json"):
        if file.resolve()!=file or not (file.parent/"movie.mp4").is_file():continue
        try:
            receipt=read(file)
            if (receipt["version"]==file.parent.name and
                all(receipt["sidecars"].get(k)==v for k,v in expected.items()) and
                digest(file.parent/"movie.mp4")==receipt["sha256"]):
                return
        except (OSError,ValueError,KeyError,TypeError):continue
    raise ValueError("工作稿有未出片的修订；先保留该稿出片，或明确无参数恢复指定父版后再改")


def _draft(folder,parent,edits,moves,deltas):
    working_key=_working_key(folder)
    origin=folder/"versions"/ident(parent)
    need(origin.resolve()==origin and (origin/"result.json").is_file(),"不是已完成版本")
    receipt=read(origin/"result.json")
    need(receipt["version"]==parent and digest(origin/"movie.mp4")==receipt["sha256"],"父版成片不一致")
    for name in ("project.json","sources.lock.json"):
        file=origin/name
        need(file.resolve()==file and digest(file)==receipt.get("sidecars",{}).get(name),
             "父版快照缺摘要或内容已改变")
    before=read(origin/"project.json")
    project=deepcopy(before)
    locks=read(origin/"sources.lock.json")
    project["parent"]=parent
    segments=project["segments"]
    by_id={s["id"]:s for s in segments}
    changes=[]
    def layer(name):
        found=[(s,l) for s in segments for l in s["layers"] if l.get("name")==name]
        need(len(found)==1 and found[0][1].get("enabled",True) and found[0][1].get("intensity",1)!=0,"请使用全片唯一且可见的图层名")
        return found[0]
    for name,text in _pairs(edits):
        s,l=layer(name)
        need("text" in l and text.strip() and text.isprintable(),"请给出有效的单行图层文案")
        _copy_check(project,s,l,text)
        l["text"]=text
        changes.append(dict(segment=s["id"],layer=name,track="text"))
    for name,value in _pairs(moves):
        s,l=layer(name)
        need(l["kind"] in {"reveal","type","chapter","metric","end","focus","gather","trail","scoreflow","column"} and "box" in l,
             "仅移动明确命名的包装层，不移动素材")
        need(re.fullmatch(r"[+-]?\d{1,5},[+-]?\d{1,5}",value),"位移应为 dx,dy 整像素")
        dx,dy=map(int,value.split(","))
        x,y,w,h=_displayed_box(origin,receipt,before,s["id"],name)
        l["box"]=[x+dx,y+dy,w,h]
        l.pop("alternatives",None)  # do not silently undo a requested placement
        changes.append(dict(segment=s["id"],layer=name,track="position",pixels=[dx,dy]))
    for sid,value in _pairs(deltas):
        need(sid in by_id and re.fullmatch(r"[+-]\d{1,6}",value),"请输入 段ID=+帧数 或 段ID=-帧数")
        _extend(by_id[sid],int(value),project)
        changes.append(dict(segment=sid,track="duration",delta=int(value)))
    changed_length=any(c["track"]=="duration" for c in changes)
    music_edits=_music(before,project,locks) if changed_length else []
    rows,mix,assets,total=p.plan(folder,project,snapshot_locks=locks)
    if changed_length:
        _check_bounds(project,rows,mix,assets)
        if project["type"]=="commerce" or project.get("audio_design"):
            from soundguard import require
            require(project)
    if "story_plan" in project:
        from planning import check_snapshot, bind_windows
        check_snapshot(project)
        story=project["story_plan"]
        story["windows"]=bind_windows(project,rows,assets,story["record"])
    for s in segments:
        if s.get("clean_layers"):
            clean=dict(s,layers=s["clean_layers"],markers=[])
            clean.pop("scene",None)
            p.validate(clean,project["canvas"],assets)
    old_offsets={};start=0
    for s in before["segments"]:
        old_offsets[s["id"]]=start
        start+=s["frames"]
    impact=[dict(id=r["seg"]["id"],start=r["offset"],duration=r["seg"]["frames"],
                 shifted=r["offset"]-old_offsets[r["seg"]["id"]],cached=r["hit"],source_key=r["key"]) for r in rows]
    report=dict(parent=parent,changes=changes,frames=total,delta_frames=total-start,
                fps=project["canvas"][2],timeline=impact,working_key=working_key,
                music_edits=music_edits,audio_key=mix["key"] if mix else None,
                audio="absent" if not mix else "reuse" if mix["hit"] else "recompose")
    return project,locks,report


def _install(folder,project,locks,report):
    # Retain exact bytes, not just canonicalised JSON. Roll back a failed second replace.
    backup=folder/"history"/p.clock()
    need(backup.resolve()==backup,"历史目录重定向")
    names={"project.json":project,"sources.lock.json":locks}
    previous={}
    for name in names:
        dest=folder/name
        need(dest.resolve()==dest,"工作稿重定向")
        previous[name]=dest.read_bytes() if dest.exists() else None
    _check_prior(folder,report)
    backup.mkdir(parents=True,exist_ok=False)
    for name,data in previous.items():
        if data is not None:(backup/name).write_bytes(data)
    p.save(backup/"revision.json",report)
    staged={}
    changed=[]
    try:
        for name,body in names.items():
            tmp=folder/("."+uuid4().hex+".draft")
            staged[name]=tmp
            p.save(tmp,body)
            need(read(tmp)==body,"工作稿暂存核对失败")
        for name,tmp in staged.items():
            dest=folder/name
            need((dest.read_bytes() if dest.exists() else None)==previous[name],"工作稿已有新修改，停止覆盖")
            os.replace(tmp,dest)
            changed.append(name)
        for name,body in names.items():need(read(folder/name)==body,"新工作稿回读失败")
    except BaseException:
        for name in reversed(changed):
            if previous[name] is None:(folder/name).unlink(missing_ok=True)
            else:(folder/name).write_bytes(previous[name])
        raise
    finally:
        for tmp in staged.values():tmp.unlink(missing_ok=True)
    return backup


def revise(folder,parent,edits,*,moves=(),deltas=(),inspect=False):
    folder=Path(folder).resolve()
    project,locks,report=_draft(folder,parent,edits,moves,deltas)
    if not inspect:
        report["backup"]=_install(folder,project,locks,report).as_posix()
    return dict(report,applied=not inspect)
