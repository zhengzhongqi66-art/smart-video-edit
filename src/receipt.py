"""Codex hand-off: resolve an actual completed local render, not a default selection."""
from fractions import Fraction
from pathlib import Path
from pipeline import ROOT, ident, need, read

def timeline_position(result,seconds):
    """Resolve a correction on the displayed cut; --only uses a zero-based local clock."""
    fps=result["canvas"][2]
    try:
        value=Fraction(str(seconds))*fps
    except (ValueError, ZeroDivisionError) as err:
        raise ValueError("请给出有效的预览内秒数") from err
    need(0<=value<result["frames"],"时间超出该版成片，不自动吸附到片尾")
    frame=int(value)
    for seg in result["segments"]:
        k=frame-seg["offset"]
        if 0<=k<seg["frames"]:
            pos=dict(segment=seg["id"],label=seg["label"],frame=frame,segment_frame=k,
                     protect=seg.get("protect",False))
            if "typography" in seg:
                pos["typography"]=[t for t in seg["typography"] if t["at"][0]<=k<t["at"][1]]
            return pos
    raise ValueError("该时间没有对应段")

def _segment_windows(result, timeline, windows):
    """The saved pitch describes the full project, not what a single MP4 proves."""
    sid=ident(result["only"])
    origin=result["global_offset"]
    frames=result["frames"]
    need(timeline and len(timeline["sections"])==len(result["segments"])==1,
         "局部预览缺少唯一可核对的教学时间轴")
    sec=timeline["sections"][0]
    row=result["segments"][0]
    need(type(origin) is int and origin>=0 and type(frames) is int and frames>0
         and sid==sec["id"]==row["id"] and sec["offset"]==row["offset"]==0
         and frames==timeline["frames"]==sec["frames"]==row["frames"]
         and origin==timeline["global_offset"]==sec["global_frame"]
         and timeline["fps"]==result["canvas"][2], "局部预览段和时间轴不一致")
    selected=[]
    for window in windows:
        if window["segment"]!=sid:
            continue
        a,b=window["frames"]
        need(type(a) is int and type(b) is int and origin<=a<b<=origin+frames,
             "实录证据不在该段完整范围内，不能截短后作为已展示")
        selected.append(dict(window,local_frames=[a-origin,b-origin]))
    return selected

def describe(folder,version,at=None):
    base=Path(folder)/"versions"/ident(version)
    movie=base/"movie.mp4"
    need((base/"result.json").is_file() and movie.is_file(),"不是已完成的成片")
    r=read(base/"result.json")
    need(r["version"]==version,"版本和记录不匹配")
    from ledger import preview_usage
    out={k:r.get(k) for k in ("version","parent","variant","only","frames","canvas","audio_reused","run_id")}
    out["movie"]=movie.as_posix()
    if "smoothness" in r:
        out["smoothness"]=dict(r["smoothness"],report=(base/"smoothness.json").as_posix())
    out["duration_s"]=round(r["frames"]/r["canvas"][2],4)
    out["redrawn"]=[s["id"] for s in r["segments"] if not s["reused"]]
    out["reused"]=[s["id"] for s in r["segments"] if s["reused"]]
    out["usage"],out["usage_detail"]=preview_usage(ROOT,base.parent.parent.name,r)
    out.update(audio_warnings=r.get("audio_warnings",[]),motion_mode=r.get("motion_mode","full"),
               global_offset=r.get("global_offset",0),technical=r.get("technical","legacy"))
    if (base/"project.json").is_file():
        snapshot=read(base/"project.json")
        engine=snapshot.get("visual_engine") or snapshot.get("mv",{}).get("visual_engine")
        if engine and r["variant"]=="design":out["visual_engine"]=engine
        if "mv" in snapshot:
            from components.mv import report as mv_report
            out["mv"]=mv_report(snapshot,r,timeline_position(r,at) if at is not None else None)
        elif ("visual_engine" not in snapshot and snapshot.get("audio") and r["variant"]=="design" and
              sum(l.get("kind") in ("column","reveal","type") and bool(l.get("at"))
                  for s in snapshot["segments"] for l in s["layers"])>=8):
            out["mv_notice"]="本版有整轨和多组文字，但没有整曲编排回执，不视为已运行 MV 导演。"
        if at is not None and r.get("variant")=="design":
            pos=timeline_position(r,at)
            for section in snapshot.get("segments",[]):
                if section["id"]!=pos["segment"]:
                    continue
                for layer in section.get("layers",[]):
                    a,b=layer.get("at",[0,section["frames"]])
                    k=pos["segment_frame"]
                    if (layer["kind"]=="chart" and a<=k<b and layer.get("enabled",True)
                            and layer.get("intensity",1)>0):
                        from components.charts import state
                        out.setdefault("charts_at",[]).append(state(layer,k-a,b-a))
        scenes={s["id"]:s for s in snapshot.get("segments",[]) if "scene" in s and r.get("only") in (None,s["id"])}
        if scenes:
            out["scene_segments"]=list(scenes) if r["variant"]=="design" else []
            if at is not None and out["scene_segments"]:
                pos=timeline_position(r,at)
                if pos["segment"] in scenes:
                    from components.scene import Scene
                    from editclock import layout
                    from copy import deepcopy
                    seg=deepcopy(scenes[pos["segment"]])
                    layout(seg,r["canvas"],False)
                    out["scene_at"]=Scene(seg,r["canvas"]).inspect(pos["segment_frame"])
                    if "inputs" in seg["scene"]:
                        out["scene_at"]["inputs"]=seg["scene"]["inputs"]
        if "shot_demo" in snapshot:
            out["shot_demo"]=snapshot["shot_demo"]
            out["visual_only"]=snapshot.get("visual_only",False)
        if any("layer_policy" in s for s in snapshot.get("segments",[])):
            from components.layer_policy import report
            out["layer_policies"]={s["id"]:report(s["layer_policy"],r["variant"]=="clean")
                for s in snapshot["segments"] if "layer_policy" in s and r.get("only") in (None,s["id"])}
            if at is not None:
                pos=timeline_position(r,at)
                policy=out["layer_policies"].get(pos["segment"])
                if policy:
                    out["active_overlays"]=[fx for fx in policy["effects"]
                                            if fx["at"][0]<=pos["segment_frame"]<fx["at"][1]]
        if "staging_decisions" in snapshot:
            out["staging"]={sid:state for sid,state in snapshot["staging_decisions"].items()
                            if r.get("only") in (None,sid)} if r["variant"]=="design" else {}
        elif "staging" in snapshot.get("kit",{}):
            out["staging"]={s["id"]:s["staging"] for s in snapshot["segments"]
                            if "staging" in s and r.get("only") in (None,s["id"])} if r["variant"]=="design" else {}
        if snapshot.get("conform") or snapshot.get("type")=="commerce" or snapshot.get("audio_design"):
            from soundguard import inspect
            out["continuity"]=inspect(snapshot)
            if out["continuity"]["blocked"]:
                out["audio_warnings"]=[*out["audio_warnings"],*out["continuity"]["reasons"]]
        if "story_plan" in snapshot:
            out["pitch"]=snapshot["story_plan"]["token"]
            out["evidence_windows"]=snapshot["story_plan"]["windows"]
    if (base/"timeline.json").is_file():
        from editclock import locate
        timeline=read(base/"timeline.json")
        out["markers"]=timeline["markers"]
        out["chapters"]=[dict(id=s["id"],label=s["label"],local_s=s["offset"]/timeline["fps"],
                               global_s=s["global_frame"]/timeline["fps"]) for s in timeline["sections"]]
    else:timeline=None
    if r.get("only") is not None and "evidence_windows" in out:
        out["evidence_windows"]=_segment_windows(r,timeline,out["evidence_windows"])
        out["evidence_scope"]="segment"
    if at is not None:
        out["position"]=timeline_position(r,at)
        if timeline:out["position"].update(locate(timeline,out["position"]["frame"]))
    return out

def completed(folder):
    return [p.parent.name for p in sorted((folder/"versions").glob("*/result.json"),reverse=True)
            if (p.parent/"movie.mp4").is_file()]
