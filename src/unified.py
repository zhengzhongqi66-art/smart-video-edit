"""Verified MP4 snapshot -> local content library and optional editable draft."""
import argparse
import json
import subprocess as sp
import wave
from pathlib import Path

import cv2
import numpy as np

from pipeline import ROOT, clock, digest, get_assets, ident, key, local, media_info, need, read, save


def home():
    root = ROOT/".local"/"unified"
    need(root.resolve()==root, "统一库不能重定向")
    return root


def register(root, path, sha=None, info=None):
    sha = sha or digest(path)
    directory = root/"objects"/sha[:2]
    need(directory.resolve()==directory, "素材库重定向")
    directory.mkdir(exist_ok=True, parents=True)
    record = directory/(sha+".json")
    need(record.resolve()==record,"素材记录不能重定向")
    if not info and record.is_file():
        try:
            hit = read(record)
            checksum = hit.pop("checksum",None) if isinstance(hit,dict) else None
            if (checksum==key(hit) and hit.get("sha256")==sha
                    and hit.get("bytes")==path.stat().st_size):
                return dict(**hit,path=path.as_posix())
        except ValueError:
            pass
    info = info or media_info(path)
    obj = dict(sha256=sha, bytes=path.stat().st_size, dims=info.get("dims"),
               seconds=info.get("duration"), audio_seconds=info.get("audio"))
    # No project paths or permissions in global content records.
    save(record,dict(**obj,checksum=key(obj)))
    return dict(**obj,path=path.as_posix())


def lookup(path):
    """Find exact matches, not inferred copies or transferable permissions."""
    sha = digest(path)
    root = home()
    record = root/"objects"/sha[:2]/(sha+".json")
    uses = []
    for f in (root/"exports").glob("*/*/*/manifest.json"):
        if f.resolve()!=f:
            continue
        m = read(f)
        refs = [k for k,v in m["assets"].items() if v["sha256"]==sha]
        for t in m["audio"]:
            if any(t.get(k,{}).get("sha256")==sha for k in ("source","asset")):
                refs.append(t["label"])
        if m.get("overlay",{}).get("sha256")==sha:
            refs.append("overlay")
        if refs:
            uses.append(dict(project=m["project"],version=m["version"],refs=refs,manifest=str(f)))
    libraries = []
    for f in (root/"libraries").glob("*/*.json"):
        if f.resolve()==f:
            for row in read(f)["assets"]:
                if row["sha256"]==sha:
                    libraries.append(dict(index=str(f),ref=row["ref"],mix=row["mix"]))
    return dict(sha256=sha,registered=record.is_file(),uses=uses,libraries=libraries)


def scan(library, directory, bgm=None):
    """Analyse before editing. A library hit never authorizes a cut."""
    import inventory
    root = home()
    target = root/"libraries"/ident(library)
    need(target.resolve()==target,"素材库路径重定向")
    batch = inventory.scan(directory,cached=True)
    directory = directory.resolve()
    music = register(root,local(Path.cwd(),bgm)) if bgm else None
    rows = []
    for ref,item in batch["assets"].items():
        if item["kind"] not in ("audio","video") or item["issues"]:
            continue
        path = local(directory,item["path"])
        need(path.is_relative_to(directory) and digest(path)==item["sha256"],"扫描后来源已变化")
        asset = register(root,path,item["sha256"])
        state = "unknown" if asset["audio_seconds"] else "silent"
        evidence = None
        if music and asset["audio_seconds"]:
            if music["sha256"]==asset["sha256"]:
                state = "music"
            else:
                evidence = identify(root,asset,music)
                if evidence["state"]=="candidate":
                    state = "bgm_candidate"
        rows.append(dict(**asset,ref=ref,aliases=item["aliases"],mix=state,
                         evidence=evidence,confirmed=False))
    target.mkdir(parents=True,exist_ok=True)
    index = target/(clock()+".json")
    save(index,dict(root=str(directory),assets=rows,bgm=music,ignored=batch["ignored"]))
    return dict(index=str(index),assets=len(rows),duplicates=batch["duplicate_files"],
                excluded=len(batch["assets"])-len(rows),
                candidates=sum(x["mix"]=="bgm_candidate" for x in rows))


def signal(path):
    raw = sp.check_output(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe",
        "-i",str(path),"-vn","-t","900","-ac","1","-ar","8000","-f","f32le","pipe:"])
    return np.frombuffer(raw,dtype="<f4")


def match(audio, music, rate=8000):
    """Require a stable, non-ambiguous alignment over multiple separated windows."""
    size = 2*rate
    hits = []
    if min(len(audio),len(music)) >= size:
        for i in np.linspace(0,len(audio)-size,min(12,len(audio)//size),dtype=int):
            chunk = audio[i:i+size]
            if chunk.std() < 1e-4:
                continue
            score = cv2.matchTemplate(music[:,None],chunk[:,None],cv2.TM_CCOEFF_NORMED).ravel()
            j = int(score.argmax())
            best = float(score[j])
            score[max(0,j-rate//8):j+rate//8+1] = -1
            if best >= .13 and best-float(score.max()) >= .035:
                hits.append((j-int(i),best))
    groups = [[x for x in hits if abs(x[0]-pivot)<=rate*.003] for pivot,_ in hits]
    group = max(groups,key=len,default=[])
    return dict(state="candidate" if len(group)>=3 else "unknown", windows=len(group),
                reference_offset_s=float(np.median([x[0] for x in group])/rate) if len(group)>=3 else None)


def identify(root, source, music):
    cache = root/"matches"
    need(cache.resolve()==cache,"匹配缓存不能重定向")
    cache.mkdir(exist_ok=True, parents=True)
    token = key(["bgm-8k-v1",cv2.__version__,np.__version__,source["sha256"],music["sha256"]])
    path = cache/(token+".json")
    need(path.resolve()==path,"匹配记录不能重定向")
    if path.exists():
        try:
            hit = read(path)
            if isinstance(hit,dict) and hit.get("checksum")==key([token,hit.get("evidence")]):
                return hit["evidence"]
        except ValueError:
            pass
    evidence = dict(source=source["sha256"],music=music["sha256"],
                    **match(signal(source["path"]), signal(music["path"])))
    save(path,dict(evidence=evidence,checksum=key([token,evidence])))
    return evidence


def pcm(path):
    with wave.open(str(path),"rb") as w:
        need(w.getparams()[:3]==(2,2,48000), "分轨复核要求双声道 48kHz PCM16 WAV")
        return np.frombuffer(w.readframes(w.getnframes()),"<i2").reshape(-1,2)


def audio_plan(folder, project, assets, frames, parts, root, stems=None):
    master = project.get("audio")
    fps = project["canvas"][2]
    if stems:
        import soundtrack
        from syncmix import stem_folder
        need(parts is None and not master,"不能把两套音频叠加")
        directory = stem_folder(folder,stems)
        report = read(directory/"audio.json")
        return [dict(kind=k, label=k, start=0, frames=frames, offset_s=0,
                     mix="music" if k=="music" else "unknown",
                     asset=register(root,directory/(k+".wav")))
                for k in soundtrack.TRACKS if report["tracks"][k]["peak_dbfs"] is not None]
    need(not any(s.get("sound") for s in project["segments"]), "缺少已验证分轨")
    if not master:
        need(parts is None, "无声版不能附加分轨")
        return []
    asset = assets[master["src"]]
    start = master.get("start",0)
    if parts is None:
        state = master.get("mix","unknown")
        need(state in ("mixed","unknown","dry_confirmed","residual","music"),"未知混合状态")
        return [dict(kind="整轨", start=0,frames=frames,asset=asset,
                     offset_s=start, mix=state, label="整轨")]
    need(isinstance(parts,list) and parts and start==0, "分轨清单为空或母带起点非零")
    sample = lambda f: round(f*48000/fps)
    master_pcm = pcm(asset["path"])
    need(len(master_pcm)==sample(frames),"母带时长与版本不一致")
    summed = np.zeros(master_pcm.shape,np.int32)
    tracks = []
    last = {}
    for part in sorted(parts,key=lambda p:p["start"]):
        a,n,kind = part["start"],part["frames"],part["kind"]
        need(type(a)==type(n)==int and 0<=a<a+n<=frames and a>=last.get(kind,0),
             "分轨越界或同轨重叠")
        last[kind] = a+n
        path = local(folder,part["path"])
        source = local(folder,part["source"])
        need(digest(source)==part["sha"] and part.get("allowed_in_final",True) is True
             and part.get("confirmed",True) is True and part.get("role","source")=="source"
             and not part.get("packaging_issue") and part.get("use")!="analysis_only",
             "分轨来源指纹或授权不符")
        offset = part.get("source_start")
        origin = register(root,source,part["sha"])
        need(origin["audio_seconds"] and (offset is None or
             (type(offset)==int and 0<=offset<round(origin["audio_seconds"]*48000))),
             "分轨来源没有声音或入点越界")
        data = pcm(path)
        need(len(data)==sample(a+n)-sample(a), "分轨时长不符")
        summed[sample(a):sample(a+n)] += data
        audio = register(root,path)
        need(part.get("sha256",audio["sha256"])==audio["sha256"], "分轨文件已改变")
        state = part.get("mix","music" if kind=="音乐" else "unknown")
        need(state in ("music","mixed","unknown","dry_confirmed","residual"),"未知混合状态")
        tracks.append(dict(kind=kind,label=part["label"],start=a,frames=n,asset=audio,
                           source=origin,mix=state,source_start=offset,offset_s=0))
    need(np.array_equal(summed,master_pcm), "分轨重组与母带不一致，禁止生成错误音轨")
    return tracks


def build(folder, version, parts=None, bgm=None, draft=False, name=None, install=False, calibrated=False):
    import delivery
    need(draft or not (install or calibrated or name is not None),
         "草稿名称、标定和写入仅适用于显式 --draft")
    base = folder/"versions"/ident(version)
    root = home()
    check = delivery.verify(folder,version)
    need(check["technical"]=="pass" and not (check["continuity"] or {}).get("blocked"),"交付检查未通过")
    result = read(base/"result.json")
    need(not result.get("only") and result["variant"]=="design","仅接受完整设计版")
    project = read(base/"project.json")
    locks = read(base/"sources.lock.json")
    assets = {ref:register(root,a["path"],a["sha256"],a)
              for ref,a in get_assets(folder,project,snapshot_locks=locks).items()}
    rows = read(local(folder,parts)) if parts else project.get("audio_parts")
    tracks = audio_plan(folder,project,assets,check["frames"],rows,root,result.get("stems"))
    matches = []
    if bgm:
        music = register(root,local(folder,bgm))
        for track in tracks or [dict(asset=a) for a in assets.values() if a["audio_seconds"]]:
            if track.get("mix")=="music":
                continue
            source = track.get("source",track["asset"])
            evidence = identify(root,source,music)
            matches.append(evidence)
            track["source_bgm"] = evidence["state"]
            if evidence["state"]=="candidate":
                need(track.get("mix")!="dry_confirmed","干声声明与同源配乐证据冲突，请人工核对")
    out = root/"exports"/folder.name/version/clock()
    need(out.resolve()==out,"导出目录重定向")
    out.mkdir(parents=True)
    manifest = dict(schema=1,project=folder.name,version=version,canvas=project["canvas"],
                    timeline=str(base/"timeline.json"), sidecars=result["sidecars"],
                    snapshot=str(base),mp4=check["movie"],sha256=check["sha256"],assets=assets,
                    audio=tracks,matches=matches,frames=check["frames"])
    if draft:
        import jy_export
        manifest["draft"] = jy_export.export(project,manifest,out,root,name or folder.name+"-"+version,
                                             install,calibrated)
    save(out/"manifest.json",manifest)
    return dict(batch=out.name,manifest=str(out/"manifest.json"), movie=check["movie"], assets=len(assets),
                matches=len(matches), candidates=sum(m["state"]=="candidate" for m in matches),
                draft=manifest.get("draft"))


def edit_tracks(folder, version):
    """Read a pinned record, not a mutable working project or a latest pointer."""
    from components.sequence_guard import Span, Track
    directory = folder/"versions"/ident(version)
    need(directory.resolve()==directory, "版本目录不能重定向")
    result = read(directory/"result.json")
    rate = 48000
    for name in ("project.json","sources.lock.json"):
        file = directory/name
        need(file.resolve()==file and digest(file)==result["sidecars"].get(name),
             "版本快照与渲染回执不一致")
    project = read(directory/"project.json")
    locked = read(directory/"sources.lock.json")
    fps = project["canvas"][2]
    need(result["version"]==version and not result.get("only") and
         result["canvas"]==project["canvas"] and rate%fps==0, "版本不完整或时基不支持")
    step = int(rate/fps)
    rows = []
    for scene in project["segments"]:
        n = scene["frames"]
        layers = [l for l in scene["layers"] if l["kind"]=="media"]
        need(len(layers)==1 and not scene.get("scene"), "只比较单底片时间线")
        base = layers[0]
        need(base.get("speed",1)==1 and "time_map" not in base and "still" not in base
             and base.get("at",[0,n])==[0,n], "只支持完整原速片段")
        sha = locked[base["src"]]
        a = round(base.get("start",0)*rate)
        rows.append(Span(sha,a,a+n*step,scene.get("shot_role","video"),
                         scene.get("shot_family",sha+":"+str(a))))
    tracks = {"video":Track(rows)}
    need(tracks["video"].length==result["frames"]*step, "版本长度不符")
    for kind in ("口播","现场","音乐"):
        audio = []
        parts = [r for r in project.get("audio_parts",[]) if r["kind"]==kind]
        if any(r.get("source_start") is None for r in parts):
            continue
        for part in sorted(parts,key=lambda r:r["start"]):
            a = part["source_start"]
            sha = part["sha"]
            audio.append(Span(sha,a,a+part["frames"]*step,kind,sha))
        if audio:
            tracks[kind] = Track(audio)
    return tracks


def compare_versions(left, right):
    """Audio tracks concatenate their active regions. No inference from a master mix."""
    output = {}
    for name in left.keys() | right.keys():
        if name not in left or name not in right:
            output[name] = None
            continue
        row = left[name].compare(right[name])
        row["longest_s"] = row.pop("longest")/48000
        if name!="video":
            row.pop("same_position")
        output[name] = row
    return output


def cli(args):
    from director import project_folder
    if args and args[0] in ("--audit","--rollback-index"):
        import jy_export
        need(len(args)==4 or (args[0]=="--audit" and len(args)==5 and args[4]=="--staged"),
             "请指定项目 ID、版号和导出批次；--staged 仅查留存包")
        folder=project_folder(args[1])
        version,batch=map(ident,args[2:4])
        out=home()/"exports"/folder.name/version/batch
        need(out.resolve()==out and (out/"manifest.json").resolve()==out/"manifest.json",
             "导出记录不能重定向")
        manifest=read(out/"manifest.json")
        need(manifest["project"]==folder.name and manifest["version"]==version and
             manifest.get("draft"),"不是指定版本的草稿记录")
        if args[0]=="--rollback-index":
            import jy_home
            need("backup_sha256" in manifest["draft"],"该批次未备份首页索引")
            print(json.dumps(jy_home.rollback(out,manifest["draft"]),ensure_ascii=False))
            return
        try:
            report=jy_export.audit(out,manifest,folder/"versions"/version,staged_only=len(args)==5)
        except (KeyError,IndexError,TypeError,AttributeError) as error:
            raise ValueError("草稿结构与导出清单不一致，未修改任何文件") from error
        print(json.dumps(report,ensure_ascii=False))
        return
    if args and args[0]=="--compare":
        need(len(args)==5,"请提供两组项目 ID 与确切版本")
        edits = [edit_tracks(project_folder(args[i]),args[i+1]) for i in (1,3)]
        print(json.dumps(compare_versions(*edits),ensure_ascii=False))
        return
    if args and args[0]=="--scan":
        p = argparse.ArgumentParser(description="只读分析明确指定的素材目录")
        p.add_argument("library")
        p.add_argument("directory",type=Path)
        p.add_argument("--bgm")
        print(json.dumps(scan(**vars(p.parse_args(args[1:]))),ensure_ascii=False))
        return
    if args and args[0]=="--lookup":
        need(len(args)==2,"请提供单个待查文件")
        print(json.dumps(lookup(local(Path.cwd(),args[1])),ensure_ascii=False))
        return
    p = argparse.ArgumentParser(description="复用指定版本 MP4；只有 --draft 才输出剪映草稿",
                                allow_abbrev=False)
    p.add_argument("id")
    p.add_argument("version")
    for opt in ("parts","bgm","name"):
        p.add_argument("--"+opt)
    for opt in ("draft","install","calibrated"):
        p.add_argument("--"+opt,action="store_true")
    a = vars(p.parse_args(args))
    folder = project_folder(a.pop("id"))
    print(json.dumps(build(folder,**a),ensure_ascii=False))
