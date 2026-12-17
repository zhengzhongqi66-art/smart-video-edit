"""Evidence-only local tutorial route. No recognition, generated UI or synthesized speech.

Supply one approved recording. Use embedded chapter titles or adjacent, same-stem
SRT cues such as "[入口] 打开导出菜单". Tags must name the role explicitly.
"""
import json
import math
from pathlib import Path
import re
import shutil
import subprocess as sp

import inventory as inv
import planning
from pipeline import digest, ident, need
from storyboard import cues


TAGS = {"起点":"start", "入口":"entry", "操作":"operate", "变化":"change", "验证":"verify"}
WHY = {
    "start":"先核对起始条件，防止在错误状态下跟做。",
    "entry":"给观众时间在真实界面找到入口。",
    "operate":"连续呈现操作，保留动作前后的停顿。",
    "change":"让观众看清动作引起的变化，阅读区间不跳过。",
    "verify":"用实录中的验证步骤检查结果。",
}
TAG = re.compile(r"^(?:\[(起点|入口|操作|变化|验证)\]|【(起点|入口|操作|变化|验证)】)\s*[:：]?\s*(.*)$")
CHAPTER_PREFIX = re.compile(r"^(起点|入口|操作|变化|验证)\s*[:：]\s*(.*)$")
ORDER = "起点 → 入口 → 操作 → 变化 → 验证"


def _bound(root,relative,item):
    path=Path(relative)
    need(not path.is_absolute() and not path.drive and ".." not in path.parts and ":" not in str(path),
         "标记与录屏须为当前目录内文件")
    need(item.get("role","source")=="source" and item.get("use")!="analysis_only"
         and item.get("allowed_in_final",True) is True and not item.get("packaging_issue"),
         "仅供分析或未获准的文件不能作为教学依据")
    target=root
    for part in path.parts:
        need(not inv.REFERENCE.search(part) and part.casefold() not in inv.SKIP
             and not part.startswith((".","~","$")) and not inv.SECRET.search(part),
             "不使用参考、隐藏或排除目录中的文件")
        target/=part
        need(not inv._redirected(target.lstat()), "录屏或标记不能重定向")
    need(target.is_file() and digest(target)==item["sha256"], "录屏或标记文件已变更，需重新清点和核实")
    return target


def _chapters(path,root):
    exe=shutil.which("ffprobe")
    need(exe and not Path(exe).resolve().is_relative_to(root),"需本机既有 ffprobe")
    cmd=[exe,"-v","error","-protocol_whitelist","file,pipe","-format_whitelist",inv.FORMATS,
         "-show_entries","chapter=start_time,end_time:chapter_tags=title:"
                         "stream=codec_type,start_time,duration:stream_disposition=attached_pic:format=duration",
         "-of","json","-i",str(path)]
    data=json.loads(sp.check_output(cmd,stderr=sp.DEVNULL,timeout=30))
    videos=[s for s in data["streams"] if s["codec_type"]=="video"
            and not s.get("disposition",{}).get("attached_pic")]
    audio=[s for s in data["streams"] if s["codec_type"]=="audio"]
    need(len(videos)==1 and len(audio)<=1,"请明确单一画面及原声轨后再处理")
    video=videos[0]
    start=float(video.get("start_time",0))
    if audio:
        need(abs(float(audio[0].get("start_time",0))-start)<=.001,
             "画面与声音首时间不同，需先核对同步")
    duration=float(video.get("duration",data.get("format",{}).get("duration",0)))
    need(math.isfinite(duration) and duration>0,"无法核实录屏时长")
    rows=[]
    for chapter in data.get("chapters",[]):
        label=chapter.get("tags",{}).get("title","")
        if not label:
            continue
        rows.append((float(chapter["start_time"])-start,float(chapter["end_time"])-start,label))
    return rows,duration,bool(audio)


def _marked(rows,chapter=False):
    chosen=[]
    for a,b,label in rows:
        label=label.strip()
        tagged=TAG.fullmatch(label)
        prefix=CHAPTER_PREFIX.fullmatch(label) if chapter else None
        if tagged:
            role=tagged[1] or tagged[2]
            note=tagged[3].strip()
        elif prefix:
            role,note=prefix[1],prefix[2].strip()
        else:
            continue  # A transcript or unlabelled chapter isn't proof of an action.
        need(planning._text(note) and len(note)<=120 and any(c.isalnum() for c in note)
             and not any(t in note for t in ("[起点]","[入口]","[操作]","[变化]","[验证]")),
             "每个动作标记须独立提供一条已核实的简短描述")
        need(math.isfinite(a) and math.isfinite(b) and 0<=a<b,"标记区间无效")
        need(not chosen or a>=chosen[-1][1]-1e-7,"标记重叠或顺序倒置，请核对实录")
        chosen.append((a,b,role,note))
    return chosen


def _srt(root,assets,video,marker_hash=None):
    target=Path(video["path"]).with_suffix(".srt").as_posix().casefold()
    matches=[(item,path) for item in assets.values() if item["kind"]=="srt"
             for path in (item["path"],*item.get("aliases",[]))
             if Path(path).as_posix().casefold()==target]
    if marker_hash:
        need(all(item["sha256"]==marker_hash for item,_ in matches),
             "当前同名标记与已核实的动作标记冲突")
        if not matches:
            matches=[(item,item["path"]) for item in assets.values()
                     if item["kind"]=="srt" and item["sha256"]==marker_hash]
        need(matches,"找不到录屏原先的动作标记")
    need(len(matches)<=1,"有多份同名标记，请只保留一个明确来源")
    if not matches:
        return [],None
    item,relative=matches[0]
    need(item.get("status")=="timecodes_only" and not item.get("invalid_cues"),"同名 SRT 时间码不可核实")
    path=_bound(root,relative,item)
    result=cues(root,{"srt":relative})
    need(digest(path)==item["sha256"],"读取期间 SRT 已改变")
    return _marked([(*cue["range"],cue["quote"]) for cue in result]),item["sha256"]


def _fps(record):
    value=record.get("fps")
    need(type(value) in (float,int) and math.isfinite(value) and 0<value<=120,"录屏帧率不明")
    return {24:24,48:24,25:25,50:25}.get(round(value),30)


def _route(rows):
    tags=[s[2] for s in rows]
    need(tags,"缺明确动作标记：请使用录屏章节或同目录同名 SRT 的 [起点][入口][操作][变化][验证]，普通字幕不作为操作证据")
    need(5<=len(tags)<=100 and tags[:2]==["起点","入口"] and tags[-1]=="验证"
         and tags[2:-1]==["操作","变化"]*((len(tags)-3)//2),
         "缺少必要步骤或次序冲突。须为 "+ORDER+"，操作和变化可成对重复")


def _build(asset,record,title,rows,source,marker_hash,frames,fps,has_sound):
    width,height=record["dims"]
    size=[1920,1080] if width>=height else [1080,1920]
    sound="沿用实录原声，不重配、不加背景音乐；标记只作定位，不当作口播原话。" if has_sound else "实录无声，保留原静音，不编造解说。"
    concept=dict(type="tutorial",goal=title,audience="希望对照这份实录逐步跟做的观众。",
                 prerequisites=rows[0][3],
                 approach="从实录起始状态出发，保留每次操作、状态变化和结果验证，不用图示替代。",
                 fallback="若结果与实录不一致，先回到入口核对起始条件，再对照相应操作与变化。",
                 sound=sound,beats=[])
    shots=[]
    # Partition the original clock once. Unmarked lead-in, pauses and tail stay in the cut.
    boundaries=[0]+[round(a*fps) for a,_,_,_ in rows[1:]]+[frames]
    for i,(a,b,tag,note) in enumerate(rows):
        role=TAGS[tag]
        left,right=boundaries[i:i+2]
        # Proof uses only complete frame cells inside the annotated interval.
        # Preserve the original marker in the shot even when it is between frames.
        first=max(left,math.ceil(a*fps-1e-7))
        last=min(right,math.floor(b*fps+1e-7))
        need(0<=left<=first<last<=right<=frames,"标记未覆盖完整画帧，无法验证步骤，需核对时间码")
        window=[first/fps,last/fps]
        label=f"[{tag}] {note}"
        proof=dict(basis="creator",observation=note,source_s=window,sha256=record["sha256"])
        concept["beats"].append(dict(role=role,show=note,say=sound,why=WHY[role],proof=proof))
        marker=dict(source=source,source_s=window[0],window=window,label=label,
                    declared_s=[a,b],marker_sha256=marker_hash)
        shot=dict(id=f"step{i+1:02}_{role}",src=asset,range=[left/fps,right/fps],label=label,
                  action=note,evidence="srt" if source=="srt" else "user",
                  reason=WHY[role],layout="full",protect=True,markers=[marker])
        if has_sound:
            shot["sound"]=[dict(track="original",src=asset,start=left/fps,locked=True)]
        shots.append(shot)
    missing=planning.assess(concept)
    need(not missing,"；".join(missing))
    brief=dict(type="tutorial",title=title,canvas=[*size,fps],approved=[asset],
               audio="original" if has_sound else "none",shots=shots)
    return brief,concept


def propose(root:Path,inventory:dict,title:str,*,verified_markers:bool=False,marker_hash=None):
    """No file writes or approvals. The caller supplies the explicit, scoped attestation."""
    decisions=[]
    def unavailable(reason):
        return dict(ready=False,brief=None,concept=None,reasons=[reason],decisions=decisions)
    if verified_markers is not True:
        return unavailable("须先确认实录中的步骤、画面已脱敏且素材可用于本次剪辑；未确认不读取操作标记")
    try:
        need(planning._text(title) and len(title)<=120,"请明确本次教学目标")
        need(inventory["schema"]=="source-inventory/v1","需使用当前源素材索引")
        root=inv._root(root).resolve()
        assets=inventory["assets"]
        videos=[(k,m) for k,m in assets.items() if m["kind"]=="video"]
        need(len(videos)==1,"需要恰好一条已明确的录屏，不能从多个文件名猜步骤")
        asset,record=videos[0]
        ident(asset)
        need(record.get("status")=="sampled" and record.get("usable") is True and not record.get("issues")
             and Path(record["path"]).suffix.lower() in inv.VIDEO,"录屏不可用或仅部分通过测量")
        file=_bound(root,record["path"],record)
        fps=_fps(record)
        chapters,duration,audio=_chapters(file,root)
        need(abs(duration-record["duration"])<.001 and bool(record.get("audio"))==audio,
             "录屏时间或原声状态与索引不符，需重新清点")
        if audio:
            need(abs(record["audio"]-duration)<=1/fps+.001,"音轨与画面时长不一致，不能自动截掉原声")
        usable=min(duration,record["audio"]) if audio else duration
        frames=math.floor(usable*fps+1e-6)
        need(frames>0,"没有可用完整画帧")
        embedded=_marked(chapters,True)
        sidecar,sub_hash=_srt(root,assets,record,marker_hash)
        if embedded and sidecar:
            need(len(embedded)==len(sidecar) and all(a[2:]==b[2:] and abs(a[0]-b[0])<.0011 and
                 abs(a[1]-b[1])<.0011 for a,b in zip(embedded,sidecar)),
                 "内嵌章节和同名 SRT 的步骤或时段冲突，需指定依据")
        rows=embedded or sidecar
        _route(rows)
        need(rows[-1][1]<=duration+.001 and rows[-1][1]<=frames/fps+1/fps+.001,
             "验证步骤超过可用实录时长，不能补帧")
        source="chapter" if embedded else "srt"
        basis="内嵌章节" if embedded else ("摘要匹配的 SRT" if marker_hash else "同名 SRT")
        decisions.append(basis+f"：按 {len(rows)} 个经许可的动作标记顺序定位，不以普通字幕推断。")
        decisions.append(f"同一录屏连续保留 {frames} 帧 / {fps} fps；不加标题卡、裁切、变速或压缩阅读时间。")
        if duration-frames/fps>.0005:
            decisions.append(f"可用整帧之外的片尾余量为 {duration-frames/fps:.6f} 秒，须核实末步。")
        brief,concept=_build(asset,record,title,rows,source,record["sha256"] if embedded else sub_hash,frames,fps,audio)
        decisions.append(concept["sound"])
        need(digest(file)==record["sha256"],"读取期间录屏已改变")
        return dict(ready=True,brief=brief,concept=concept,reasons=[],decisions=decisions)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,ArithmeticError,sp.SubprocessError) as err:
        message=str(err)
        if type(err) is not ValueError or any(c in message for c in (":","\\","/","：ID")):
            message="录屏、时间码、来源摘要或本机 ffprobe 无法核实，请重新清点后核对"
        return unavailable(message)
