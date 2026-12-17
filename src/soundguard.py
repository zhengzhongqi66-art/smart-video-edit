"""Continuity is a track-level property, not a correlation score or a peak test."""
import argparse
import copy
import json
import math
from pathlib import Path

import pipeline as p
from soundtrack import RATE


def coverage(project):
    """Measure half-open holes and source jumps on the actual delivery sample clock."""
    step=RATE//project["canvas"][2]
    streams={k:[] for k in ("music","original","voice","sfx")}
    end=0
    for s in project["segments"]:
        n=s["frames"]
        for c in s.get("sound",[]):
            left,right=c["sample_at"] if "sample_at" in c else [u*step for u in c.get("at",[0,n])]
            rec=(end+left,end+right,c["src"],round(c.get("start",0)*RATE),c.get("gain_db",0))
            streams[c["track"]].append(rec)
        end+=n*step
    if project.get("audio"):
        a=project["audio"]
        streams["original"]=[(0,end,a["src"],round(a.get("start",0)*RATE),0)]
    def measure(rows):
        cursor=0;holes=[];jumps=[];previous=None
        for a,b,src,start,gain in sorted(rows):
            if cursor<a:holes.append([cursor/RATE,a/RATE])
            if previous and (previous[0]!=src or previous[1]!=start or previous[2]!=gain):
                jumps.append(a/RATE)
            previous=(src,start+b-a,gain)
            cursor=max(cursor,b)
        if cursor<end:holes.append([cursor/RATE,end/RATE])
        return dict(gaps=holes,jumps=jumps)
    present={k:measure(v) for k,v in streams.items() if v}
    all_cues=measure([row for rows in streams.values() for row in rows])
    return dict(tracks=present,uncovered=all_cues["gaps"],seconds=end/RATE)


def inspect(project):
    stats=coverage(project)
    tracks=stats["tracks"]
    conf=project.get("conform",{})
    timing=conf.get("timing",{})
    reasons=[]
    music=tracks.get("music")
    direct=tracks.get("original")
    design=project.get("audio_design",{})
    expected=conf.get("expects_audio",bool(timing.get("sound") or timing.get("gaps") or tracks))
    risk=bool(conf and expected or project["type"]=="commerce" and direct or design)
    if risk:
        if design:
            src=design.get("src")
            source=project.get("assets",{}).get(src,{})
            if (not source.get("sha256") or source["sha256"]!=design.get("approved_source_sha256")
                or design.get("mode") not in ("master","bed")
                or (design["mode"]=="master" and (project.get("audio") or {}).get("src")!=src)
                or (design["mode"]=="bed" and (not music or any(c["src"]!=src for s in project["segments"]
                   for c in s.get("sound",[]) if c["track"]=="music")))):
                reasons.append("音源与已确认的配乐或混音不符")
        if stats["uncovered"]:reasons.append("整条声音存在无素材覆盖的区间")
        if conf and timing.get("gaps"):reasons.append("对标声音仍有未匹配区间，不能用背景音乐掩盖")
        if not project.get("audio"):
            if music and (music["jumps"] or music["gaps"]):
                reasons.append("配乐源、入点、增益或覆盖范围不连续")
            if music and direct:
                reasons.append("原声会压掉配乐，不能把混合原声当作已确认干声")
            if design.get("mode")=="bed" and (not music or not tracks.get("voice") or design.get("dry_confirmed") is not True):
                reasons.append("独立配乐需要已确认的干声轨和连续音乐轨")
            if direct and not music and (direct["jumps"] or direct["gaps"]):
                reasons.append("多段原声存在换源或跳切；不能假定各段的背景音乐相同")
        if conf and expected and not (direct or tracks.get("voice")):
            reasons.append("缺少原声或人声，不用音乐代替")
    return dict(**stats,blocked=bool(reasons),reasons=reasons,
                mode=design.get("mode","master" if project.get("audio") else "segments"),
                scope="仅验证轨道与源时间连续性；不识别歌曲、说话人或实际听感")


def require(project):
    report=inspect(project)
    p.need(not report["blocked"],"声音连续性未通过："+"；".join(report["reasons"])+"。仅保留计划，未出片。")
    return report


def design(folder,project,locks,path,mode,*,start=0.,gain=-18.,dry=False):
    """Build a copy from an explicitly approved independent stem or complete mix."""
    from inventory import REFERENCE, UNAPPROVED
    q=copy.deepcopy(project)
    p.need(mode in ("master","bed") and math.isfinite(start) and start>=0,"声音模式或入点不正确")
    p.need(not (q.get("audio") or {}).get("locked") and not any(
        "audio" in s.get("locks",[]) or any(c.get("locked") for c in s.get("sound",[]))
        for s in q["segments"]),"不能替换锁定原声或在上面再加音乐")
    path=Path(path)
    resolved=p.local(Path.cwd(),str(path))
    p.need(path.absolute()==resolved and resolved.suffix.lower() in p.AUDIO
           and not any(REFERENCE.search(k) or k.casefold() in UNAPPROVED for k in resolved.parts),
           "只允许独立的本地音频，排除对标、参考、待确认目录与重定向")
    sha=p.digest(resolved)
    p.need(sha!=q.get("conform",{}).get("reference_sha256"),"对标不能当作补音素材")
    duration=sum(s["frames"] for s in q["segments"])/q["canvas"][2]
    limit=p.media_info(resolved)["audio"]
    p.need(limit and round(limit*RATE)>=round(start*RATE)+round(duration*RATE),
           "声音不够覆盖全片，不循环、不补静音")
    ref="aud"+sha[:16]
    p.need(ref not in q["assets"] or locks.get(ref)==sha,"声音 ID 冲突")
    q["assets"][ref]=dict(path=resolved.as_posix(),role="source",confirmed=True,sha256=sha)
    bound={**locks,ref:sha}
    q["audio_design"]=dict(mode=mode,src=ref,dry_confirmed=bool(dry),approved_source_sha256=sha)
    if mode=="master":
        for s in q["segments"]:s.pop("sound",None)
        q["audio"]=dict(src=ref,start=start,locked=True)
        if "conform" in q:
            conf=q["conform"]; t=conf["timing"]
            conf["prior_audio_match"]={k:t.get(k) for k in ("gaps","sound","av_offsets","note")}
            conf["prior_audio_reviews"]=conf.get("review",[])
            conf["review"]=[r for r in conf.get("review",[]) if r.get("id")]
            conf["review"].append(dict(issue="改用独立完整混音，需人工听审与画面对位"))
            t.update(gaps=[],av_offsets=[],note="全片独立混音，旧对位信息仅供溯源",
                     sound=[dict(src=ref,program=[0,duration],source=[start,start+duration])])
    else:
        p.need(not q.get("audio") and dry is True and math.isfinite(gain) and -60<=gain<=0,
               "需要已确认无配乐的分段人声和有效音乐增益，不能叠在整轨混音上")
        p.need(not q.get("conform",{}).get("timing",{}).get("gaps"),"先补齐原声缺口，不能用配乐盖住")
        p.need(any(c["track"] in ("voice","original") for s in q["segments"] for c in s.get("sound",[])),
               "未找到可用的人声素材")
        p.need(not any(locks.get(c["src"])==sha for s in q["segments"] for c in s.get("sound",[])),
               "不能把同一人声或音效重复当作配乐")
        cursor=0
        for s in q["segments"]:
            cues=s.setdefault("sound",[])
            p.need(not any(c["track"]=="music" for c in cues),"已经存在配乐，先确认替换范围")
            # An original track mutes music. Only the explicitly verified dry dialogue
            # may be routed to the voice bus (duck, do not mute); locks were checked above.
            for c in cues:
                if c["track"]=="original":c["track"]="voice"
            cues.append(dict(track="music",src=ref,start=start+cursor/q["canvas"][2],gain_db=gain))
            cursor+=s["frames"]
    p.plan(folder,q,snapshot_locks=bound)
    return q,bound,require(q)


def cli(argv):
    from director import project_folder
    from revision import _install
    parser=argparse.ArgumentParser(prog="director.cmd continuity")
    parser.add_argument("id",type=p.ident)
    parser.add_argument("--version",type=p.ident)
    spec=parser.add_mutually_exclusive_group()
    spec.add_argument("--master")
    spec.add_argument("--bed")
    parser.add_argument("--dry-confirmed",action="store_true")
    parser.add_argument("--approved-audio",action="store_true")
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--start",type=float,default=0.)
    parser.add_argument("--gain",type=float,default=-18.)
    a=parser.parse_args(argv)
    folder=project_folder(a.id)
    base=folder/"versions"/a.version if a.version else folder
    p.need(base.resolve()==base,"目录重定向")
    q=p.read(base/"project.json")
    if a.version:
        receipt=p.read(base/"result.json")
        p.need(receipt["version"]==a.version and not receipt.get("only") and
            p.digest(base/"project.json")==receipt["sidecars"]["project.json"] and
            p.digest(base/"movie.mp4")==receipt["sha256"],"需要未改动的整片版本")
    path=a.master or a.bed
    if not path:
        p.need(not a.apply and not a.dry_confirmed and not a.approved_audio,"必须指定完整混音或单独配乐")
        print(json.dumps(inspect(q),ensure_ascii=False))
        return
    p.need(not a.version and not q.get("parent") and not (folder/"versions").exists(),
           "只给未出片的全新计划接入声音，不覆盖版本或既有修订")
    p.need(a.approved_audio,"必须先确认独立音源可用；不可抽取对标原音")
    p.need(not a.master or not a.dry_confirmed,"完整混音不适用干声声明")
    revised,bound,report=design(folder,q,p.read(folder/"sources.lock.json"),path,
        "master" if a.master else "bed",start=a.start,gain=a.gain,dry=a.dry_confirmed)
    if a.apply:
        p.need(q==p.read(folder/"project.json"),"检查期间工作稿已修改")
        report["backup"]=_install(folder,revised,bound,report).as_posix()
    print(json.dumps(dict(report,applied=a.apply),ensure_ascii=False))
