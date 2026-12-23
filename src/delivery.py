"""Revalidate the named artifact before making a human-confirmed private delivery."""
import argparse
import copy
import hashlib
import json
import re
import shutil
import subprocess as sp
import wave
import soundtrack
from pipeline import check,local,ident,clock,read,save,digest,need,ROOT,media_info,validate,master_clock
from syncmix import stem_folder,listen
from editclock import layout,project_timeline
from motion import FF

def _audio_sha(path):
    return sp.check_output(FF+["-protocol_whitelist","file,pipe","-i",str(path),"-map","0:a:0",
                              "-c","copy","-f","hash","-hash","sha256","-"]).decode().strip()

def _video_hashes(path):
    # Concat may move H.264 parameter sets from MP4 extradata into key packets.
    # Normalize to Annex B before comparing packets, not just outer file hashes.
    data=sp.check_output(FF+["-xerror","-protocol_whitelist","file,pipe","-i",str(path),
        "-map","0:v:0","-c:v","copy","-bsf:v","h264_mp4toannexb",
        "-f","framehash","-hash","sha256","-"]).decode("ascii")
    hashes=[line.rsplit(",",1)[-1].strip() for line in data.splitlines() if line and not line.startswith("#")]
    need(hashes and all(re.fullmatch("[0-9a-f]{64}",v) for v in hashes),"视频包摘要无法核实")
    return hashes

def _snapshot(project,result,assets):
    """Rebuild only the saved clock, never using the mutable draft or current engine cache ID."""
    rows=[];cursor=0;seen=set()
    need(result["variant"] in ("clean","design"),"未知成片类型")
    for seg in copy.deepcopy(project["segments"]):
        sid=ident(seg["id"])
        need(sid not in seen,"项目段 ID 重复")
        seen.add(sid)
        if result["only"] is None or sid==result["only"]:
            layers=seg["layers"]
            for marker in seg.get("markers",[]):
                i=marker["layer"]
                need(type(i)==int and 0<=i<len(layers) and layers[i].get("enabled",True),"锚点引用错误")
                marker["layer"]=sum(l.get("enabled",True) and l.get("intensity",1)!=0 for l in layers[:i])
            layout(seg,project["canvas"],False)
            if "inputs" in seg.get("scene",{}):
                from components.drivers import signature
                need(signature(seg,project["canvas"],assets,project.get("audio"),cursor)==seg["scene"]["inputs"]["signature"],
                     "控制轨和版本素材时钟不一致")
            if result["variant"]=="clean":
                if "layer_policy" in seg:
                    validate(seg,project["canvas"],assets)
                    seg.pop("layer_policy")
                seg["layers"]=seg.get("clean_layers",[l for l in seg["layers"] if l["kind"]=="media" and not l.get("decor")])
                seg.pop("markers",None)
                layout(seg,project["canvas"],True)
            validate(seg,project["canvas"],assets)
            rows.append(dict(seg=seg,offset=cursor))
        cursor+=seg["frames"]
    need(rows,"项目快照中找不到指定段")
    timeline,srt=project_timeline(rows,project["canvas"],assets)
    return rows,timeline,srt

def _cache(folder,name,suffix):
    need(re.fullmatch("[0-9a-f]{64}",name),"无效缓存键")
    asset=folder/"cache"/(name+suffix)
    need(asset.resolve().parent==(folder/"cache").resolve() and
         asset.is_file() and digest(asset)==read(asset.with_suffix(".json"))["sha256"],"缓存未核实，不能交付")
    return asset

def _verify_master(cue,assets,result):
    # Legacy snapshots predate master_encoder. Never relabel a cache after an upgrade.
    encoder=result.get("master_encoder")
    if encoder is None:
        encoder=sp.check_output(["ffmpeg","-version"]).splitlines()[0].decode()
    _,expected=master_clock(cue,assets[cue["src"]],result["global_offset"],
                            result["frames"],result["canvas"][2],encoder)
    need(result["audio_cache"]==expected,
         "整轨来源、入点或编码器与快照不一致；旧版本若已更换 FFmpeg 请重出预览")

def _verify_stems(folder,result,plan,assets):
    # A different take's movie, AAC cache and stem bundle may agree with each other.
    # Check against the named version's immutable plan, not just the outer manifest.
    stems=result["stems"]
    path=stem_folder(folder,stems)
    audio=read(path/"audio.json")
    spec=soundtrack.prepare(plan,assets,result["canvas"][2])
    need(stems["key"]==result["audio_cache"] and audio["format"]=="PCM_32" and
         all(audio[k]==spec[k] for k in ("rate","channels","samples","clips","duck_db")),
         "混音来源、轨道或采样时钟与版本计划不一致")
    locks=[c for c in spec["clips"] if c["locked"]]
    checks=audio["locked"]
    need(len(locks)==len(checks),"锁原声记录缺失或多余")
    for cue,record in zip(locks,checks):
        need(record["exact"] is True and record["source_pcm_sha256"]==record["mix_pcm_sha256"] and
             all(cue[k]==record[k] for k in ("src","source_sample","begin","end")),
             "锁原声对照与项目采样区间不一致")
    for name in (*soundtrack.TRACKS,"mix"):
        filename=name+".wav"
        track=audio["tracks"][name]
        need(track["file"]==filename and track["sha256"]==stems["sha"][filename],
             f"分轨 {filename} 与录制时的轨道摘要不一致")
        try:
            with wave.open(str(path/filename),"rb") as wav:
                need(wav.getparams()[:4]==(2,4,spec["rate"],spec["samples"]),
                     f"分轨 {filename} 格式或样点长度不一致")
                if name not in ("mix","original"):
                    continue
                for record in checks:
                    wav.setpos(record["begin"])
                    h=hashlib.sha256()
                    for pos in range(record["begin"],record["end"],spec["rate"]):
                        count=min(record["end"]-pos,spec["rate"])
                        chunk=wav.readframes(count)
                        need(len(chunk)==count*8,f"分轨 {filename} 锁原声样点不足")
                        h.update(chunk)
                    need(h.hexdigest()==record["source_pcm_sha256"],
                         f"分轨 {filename} 在样点 {record['begin']} 起与锁原声不一致")
        except (wave.Error,EOFError) as error:
            raise ValueError(f"分轨 {filename} WAV 不可读取") from error

def verify(folder,version):
    base=folder/"versions"/ident(version)
    need(base.resolve().parent==(folder/"versions").resolve(),"非法版本目录")
    r=read(base/"result.json")
    need(r["version"]==version and r.get("technical")=="decoded","版本未完成技术校验，旧版请重开复核")
    movie=base/"movie.mp4"
    need(movie.is_file() and digest(movie)==r["sha256"],"成片已更改或丢失")
    expected={"timeline.json","sources.lock.json","project.json"}
    if (base/"captions.srt").exists():expected.add("captions.srt")
    need(set(r["sidecars"])==expected,"版本附属文件缺失")
    for name in expected:
        need(digest(base/name)==r["sidecars"][name],f"{name} 已更改")
    p=read(base/"project.json");locks=read(base/"sources.lock.json")
    if "visual_engine" in p:
        from components.visual_clock import check as check_visual
        check_visual(p)
    if "mv" in p or "mv_key" in p or p.get("format")=="mv-director/v1":
        from components.mv import check as check_mv
        check_mv(p)
    timeline=read(base/"timeline.json")
    need(all(doc.get("project_id",folder.name)==folder.name for doc in (p,r,timeline)),
         "项目 ID 不符")
    need(set(locks)==set(p["assets"]),"项目素材 ID 与指纹清单不符")
    assets={}
    for ref,item in p["assets"].items():
        path=local(folder,item["path"])
        need(digest(path)==locks[ref] and item.get("confirmed") is True and item["role"]=="source",
             f"{ref} 素材变化或未确认")
        assets[ref]=dict(sha256=locks[ref],**media_info(path))
    need(p["canvas"]==r["canvas"] and timeline["fps"]==p["canvas"][2],"输出时钟与版本不符")
    plan,expected_clock,srt=_snapshot(p,r,assets)
    wanted=[row["seg"] for row in plan]
    need(timeline["global_offset"]==r["global_offset"]==expected_clock["global_offset"] and
         timeline["frames"]==r["frames"]==expected_clock["frames"],"总时长或项目时钟原点不符")
    need(timeline["markers"]==expected_clock["markers"],"全片事件标记与项目不一致")
    rows=timeline["sections"]
    has_sound=bool(p.get("audio") or any(s.get("sound") for s in wanted))
    need(len(rows)==len(wanted)==len(r["segments"])>0,"缺段")
    check(movie,p["canvas"],r["frames"],has_sound)
    sp.run(FF+["-xerror","-protocol_whitelist","file,pipe","-i",str(movie),"-f","null","-"],check=True)
    need(bool(r["audio_cache"])==has_sound and
         not (p.get("audio") and any(s.get("sound") for s in p["segments"])),"整轨、分轨或无音轨声明冲突")
    if p.get("audio"):
        _verify_master(p["audio"],assets,r)
    if has_sound:
        original=_cache(folder,r["audio_cache"],".m4a")
        need(_audio_sha(original)==_audio_sha(movie),"音频内容与版本混音不一致")
    need(bool(r["stems"])==any(s.get("sound") for s in wanted),"四轨或原声声明不符")
    if r["stems"]:
        _verify_stems(folder,r,plan,assets)
    packets=[];cache={};captions=0
    for item,sec,segment,expected_sec in zip(wanted,rows,r["segments"],expected_clock["sections"]):
        need(all(sec[k]==expected_sec[k]==segment[k] for k in ("id","label","offset","frames")) and
             sec["global_frame"]==expected_sec["global_frame"],"章节漂移")
        need(sec["sources"]==expected_sec["sources"],"素材 ID、位置或指纹与项目快照不一致")
        need(sec["markers"]==expected_sec["markers"] and segment.get("markers",[])==item.get("markers",[]),
             "段内事件标记与项目快照不一致")
        need(sec["captions"]==expected_sec["captions"],"字幕漂移：与项目快照不一致")
        captions+=len(sec["captions"])
        # Older sidecars omitted the optional label box.
        labels=expected_sec["labels"]
        if "visual_engine" in p:
            keys=("name","font","kind","at","box","weight","visual_phase","finish")
            planned=[tuple(l.get(k) for k in keys) for l in item["layers"] if "visual_phase" in l]
            actual=[tuple(l.get(k) for k in keys) for l in segment.get("typography",[]) if "visual_phase" in l]
            need(planned==actual,"排字的字体、位置或动效时钟与渲染回执不一致")
        if "mv" in p:
            wanted_fonts=[(l["name"],l["font"],l["at"],l["box"],l["weight"])
                          for l in item["layers"] if "mv_phase" in l]
            measured=[(l["name"],l["font"],l["at"],l["box"],l["weight"])
                      for l in segment.get("typography",[])]
            need(wanted_fonts==measured,"MV 词组的字体、时窗或位置与渲染回执不一致")
        if "visual_engine" in p or "mv" in p:
            def finish(rows):
                return [(l["name"],l["size"],l["color"],l["finish"]) for l in rows if "finish" in l]
            need(finish(item["layers"])==finish(segment.get("typography",[])),"字面、边缘或强调色与渲染回执不一致")
        if all("box" not in label for label in sec["labels"]):
            labels=[{k:v for k,v in label.items() if k!="box"} for label in labels]
        need(sec["labels"]==labels,"时间轴包装标签与项目快照不一致")
        name=segment["source"]
        if name not in cache:
            cache[name]=_video_hashes(_cache(folder,name,".mp4"))
        need(len(cache[name])==item["frames"],"缓存段视频包数量不符")
        packets.extend(cache[name])
    need(_video_hashes(movie)==packets,"画面内容或顺序与版本缓存不一致")
    need(bool(srt)==("captions.srt" in expected),"字幕存在性不匹配")
    if srt:need((base/"captions.srt").read_text("utf-8-sig")==srt,"外置字幕漂移")
    pos=r["frames"];fps=timeline["fps"]
    continuity=None
    if p.get("conform") or p.get("type")=="commerce" or p.get("audio_design"):
        from soundguard import inspect
        continuity=inspect(p)
    return dict(version=version,continuity=continuity,sha256=r["sha256"],frames=pos,seconds=pos/fps,segments=len(rows),
                captions=captions,sound=has_sound,technical="pass",audio_warnings=r.get("audio_warnings",[]),
                human_review="separate",movie=movie.as_posix())

def export(folder,version,with_stems=False):
    from review import require_approved
    audit=verify(folder,version)
    base=folder/"versions"/ident(version)
    result=read(base/"result.json")
    need(not result["only"] and result["motion_mode"]=="full","单段或降级预览不能当成全片定版")
    project=read(base/"project.json")
    need(not project.get("shot_demo") and not any(l.get("demo") for s in project["segments"]
         for l in s["layers"] if l["kind"]=="shot"),"镜头库示例不能作为正式成片交付")
    if project["type"]=="tutorial" or project.get("story_plan"):
        from planning import check_snapshot
        check_snapshot(project)
    if project.get("conform") or project["type"]=="commerce" or project.get("audio_design"):
        from soundguard import require
        require(project)
    require_approved(folder,version)
    files={n:base/n for n in ("movie.mp4","result.json",*result["sidecars"])}
    if with_stems:
        need(result["stems"],"该版只有整轨或无声，不具备可交付分轨")
        src=stem_folder(folder,result["stems"])
        for f in result["stems"]["sha"]:files["tracks/"+f]=src/f
    parent=folder/"exports"
    need(parent.resolve().parent==folder.resolve(),"交付目录重定向")
    out=parent/(version+"-"+clock())
    work=parent/(".assembling-"+clock())
    work.mkdir(parents=True)
    hashes={}
    for name,path in files.items():
        target=work/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
        hashes[name]=digest(target)
        need(hashes[name]==digest(path),f"交付复制错误：{name}")
    need(hashes["movie.mp4"]==audit["sha256"],"复制期间成片有变")
    save(work/"delivery.json",dict(version=version,sha256=hashes,approved=True,self_contained=False,
        project_base="../..",note="项目引用素材，工程路径以原项目目录为准；不打包原素材或使用统计。"))
    work.rename(out)
    return dict(version=version,files=list(hashes),folder=out.as_posix(),approved=True)

def cli(argv):
    from director import project_folder
    parser=argparse.ArgumentParser(prog="director.cmd delivery")
    parser.add_argument("action",choices=["verify","export","listen"])
    parser.add_argument("project",type=ident);parser.add_argument("version",type=ident)
    parser.add_argument("--stems",action="store_true")
    parser.add_argument("--omit",nargs="+",choices=["voice","original","music","sfx"])
    a=parser.parse_args(argv);folder=project_folder(a.project)
    if a.action=="verify":report=verify(folder,a.version)
    elif a.action=="export":report=export(folder,a.version,a.stems)
    else:
        need(a.omit,"请选择要去掉的试听轨")
        verify(folder,a.version)
        report=dict(audition=listen(folder,a.version,a.omit),omitted=a.omit)
    print(json.dumps(report,ensure_ascii=False))
