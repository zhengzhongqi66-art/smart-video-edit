"""Compile short, approved explainers to ordinary reusable director projects."""
import argparse
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import motion
from pipeline import AUDIO, ROOT, bind, ident, local, media_info, need, plan, save
from soundtrack import TRACKS


THEMES = {
    "mint": ("#8BF5C4", "#0A191A", "#102427", "#CDDFD8"),
    "ocean": ("#7CD8FF", "#0D172B", "#16243D", "#CDDCF3"),
    "amber": ("#FFBF69", "#1C1717", "#2D211A", "#F0DACA"),
}


def _fields(data, allowed):
    need(isinstance(data,dict) and data.keys() <= set(allowed.split()), "创作单须为约定的纯数据，存在不支持的字段")


def _text(value, limit):
    need(isinstance(value,str) and 0<len(value.strip())<=limit and value.isprintable(),
         f"请使用非空、单行、最多 {limit} 字的讲解文案")
    return value.strip()


def _seconds(value):
    need(type(value) in (int,float) and math.isfinite(value) and value>=0, "秒数必须为有限非负数")
    return value


def _reserved(path):
    return os.path.isreserved(path) if hasattr(os.path,"isreserved") else path.is_reserved()


def _file(base, raw, suffixes):
    need(isinstance(raw,str) and raw and raw.isprintable() and not raw.startswith(("/","\\"))
         and not re.search(":",raw[2:] if re.match("^[A-Za-z]:[/\\\\]",raw) else raw),
         "仅支持本地文件，不接受网址、共享目录或命令")
    name = Path(raw)
    need(name.suffix.lower() in suffixes and ".." not in name.parts and not _reserved(name),
         "文件类型或路径不适用")
    path = local(base, raw)
    need(path==base/name, "文件不能通过链接重定向")
    return path


def _source(assets, base, ref, spec, visual):
    need(spec.get("confirmed") is True, "只接受明确确认可用于本片的素材")
    if visual:
        need(spec.get("redacted") is True, "录屏和图片须先核实已脱敏")
    path = _file(base, spec["path"], (motion.IMAGES if visual else AUDIO) | motion.VIDEO)
    for name, asset in assets.items():
        if asset["path"] == path.as_posix():
            return name, path
    assets[ref] = dict(path=path.as_posix(), role="source", confirmed=True)
    return ref, path


def _sound(cues, base, assets, sid, picture, fps):
    need(isinstance(cues,list) and len(cues)<=32, "声音应为每步至多 32 个片段")
    clips = []
    for j,cue in enumerate(cues):
        _fields(cue, "track path confirmed src start at gain_db locked")
        need(cue["track"] in TRACKS and ("src" in cue) != ("path" in cue), "声音需指定轨道与唯一来源")
        clip = {k:cue[k] for k in ("track","at","gain_db","locked") if k in cue}
        if "src" in cue:
            need(cue["src"]=="media" and picture and "confirmed" not in cue,
                 "src 只允许重用本步已确认的画面原声")
            clip["src"] = picture["src"]
            default = picture["start"]
            if "at" in cue:
                need(isinstance(cue["at"],list) and len(cue["at"])==2
                     and all(type(t) is int for t in cue["at"]), "原声起止须为段内两帧")
                default += cue["at"][0] / fps
        else:
            clip["src"], _ = _source(assets, base, f"{sid}_audio{j+1}", cue, False)
            default = 0
        clip["start"] = _seconds(cue.get("start", default))
        clips.append(clip)
    return clips


def _lines(text):
    if len(text)<=16:
        return [text]
    # Keep both lines readable, prefer a natural pause, never drop the second half.
    options = [i for i in range(max(1,len(text)-16),min(16,len(text)-1)+1)
               if text[i] not in "，。、；：！？）》”" and text[:i].strip() and text[i:].strip()]
    need(options, "请在副标题中调整断句")
    split = min(options,key=lambda i: (abs(i-len(text)/2) -
                                       (3 if text[i-1] in "，。；：！？、 " else 0)))
    return [text[:split].strip(),text[split:].strip()]


def _layout(index, count, portrait, wide_media):
    # header, headline, subtitle cell, media or orbit, progress, align, graphic style
    if wide_media is not None:
        if portrait:
            if wide_media:
                return ([68,138,944,68],[66,352,948,150],[76,1380,928,198],
                        [40,582,1000,712],[76,1736,928,29],.5,"media")
            return ([68,90,944,64],[68,195,944,118],[68,1540,944,188],
                    [46,346,988,1152],[68,1796,944,24],.5,"media")
        if wide_media:
            return ([54,67,534,62],[625,45,536,114],[1182,40,666,120],
                    [80,195,1760,770],[104,1006,1712,20],0,"media")
        return ([124,126,844,74],[124,342,868,137],[124,547,828,180],
                [1060,52,765,976],[124,896,820,30],0,"media")
    if index==count:
        if portrait:
            return ([90,142,900,70],[56,1050,968,165],[82,1310,916,205],
                    [276,365,528,528],[110,1720,860,26],.5,"end")
        return ([148,97,686,62],[200,512,1520,156],[260,713,1400,148],
                [795,124,330,330],[360,930,1200,24],.5,"end")
    if index%2:
        if portrait:
            return ([85,156,910,70],[70,1030,940,164],[80,1270,920,202],
                    [268,374,544,544],[94,1716,892,31],0,"orbit")
        return ([145,148,825,75],[138,359,985,157],[145,578,946,176],
                [1208,259,558,558],[145,887,914,28],0,"orbit")
    if portrait:
        return ([84,137,912,74],[68,455,944,154],[76,672,928,192],
                [280,1030,520,520],[86,1704,908,32],.5,"type")
    return ([140,128,1590,72],[730,345,1050,150],[734,560,1020,186],
            [126,306,468,468],[145,904,1625,30],0,"type")


def _segment(index, count, step, project, base, palette):
    _fields(step,"title subtitle seconds media sound")
    heading = _text(step["title"],12)
    caption = _text(step["subtitle"],30)
    secs = _seconds(step["seconds"])
    need(2<=secs<=60, "每步时长须为 2–60 秒")
    sid = f"step{index:02}"
    w,h,fps = project["canvas"]
    n = round(Fraction(str(secs))*fps)
    assets = project["assets"]
    picture = wide = None
    if "media" in step:
        media = step["media"]
        _fields(media, "path confirmed redacted start")
        src,path = _source(assets, base, sid+"_media", media, True)
        start = _seconds(media.get("start",0))
        need(path.suffix.lower() not in motion.IMAGES or not start, "静图不能指定非零入点")
        info = media_info(path)
        need(info["dims"], "画面素材没有图像")
        wide = info["dims"][0] >= info["dims"][1]
        picture = dict(kind="media",src=src,start=start,fit="contain")
    sound = _sound(step.get("sound",[]),base,assets,sid,picture,fps)
    header, title, sub, display, progress, align, style = _layout(index,count,w<h,wide)
    accent, base_bg, alt_bg, secondary = palette
    layers = []
    seg = dict(id=sid,label=heading,frames=n,layers=layers,bg=base_bg if index%2 else alt_bg)
    if sound:
        seg["sound"] = sound
    rise = max(8,round(fps*.46))
    if picture:
        picture["box"] = display
        layers.append(picture)
        seg.update(avoid=[dict(box=display)],clean_layers=[dict(picture)])
    else:
        x,y,d,_ = display
        if style=="type":
            # The oversized numeral and square corner marks are a graphic index, not a software UI.
            layers.append(dict(kind="focus",box=display,pulse=False,rise=rise))
        else:
            layers.append(dict(kind="orbit",box=display))
        layers.append(dict(kind="metric",box=[x+d//5,y+d//4,3*d//5,d//2],
                           text=f"{index:02}",size=round(d*.33),color=accent,
                           align=.5,weight=820,rise=rise))
    if style=="media" or style=="type":
        layers.append(dict(kind="chapter",box=header,text=project["title"],number=f"{index:02}",
                           name=sid+"_section",rise=rise))
    else:
        layers.append(dict(kind="reveal",box=header,text=project["title"],color=accent,
                           name=sid+"_section",size=43,weight=650,rise=rise))
    headline_style = style if style in ("type","end") else "reveal"
    layers.append(dict(kind=headline_style,box=title,text=heading,align=align,
                       name=sid+"_title",size=min(124,round(title[3]*.79)),min_size=36,
                       rise=rise+2,at=[round(.1*fps),n]))
    parts = _lines(caption)
    x,y,width,height = sub
    line_height = min(height//len(parts),90)
    y += (height-line_height*len(parts))//2
    for j,text in enumerate(parts):
        layers.append(dict(kind="reveal",box=[x,y+j*line_height,width,line_height],
                           text=text,weight=540,align=align,color=secondary,
                           name=f"{sid}_subtitle{j+1}",size=min(53,round(line_height*.73)),
                           min_size=28,at=[round((.32+.12*j)*fps),n],rise=rise))
    layers.append(dict(kind="ruler",box=progress))
    return seg


def compile_brief(brief, base):
    _fields(brief, "approved title type orientation fps steps theme")
    need(brief.get("approved") is True, "未明确批准本次讲解稿，不建工程")
    kind = brief.get("type","tutorial")
    orient = brief.get("orientation","horizontal")
    fps = brief.get("fps",30)
    theme = brief.get("theme","mint")
    steps = brief["steps"]
    need(kind in ("tutorial","intro") and orient in ("horizontal","vertical"), "仅支持教学、介绍及横竖两种布局")
    need(type(fps) is int and fps in (24,25,30) and theme in THEMES, "帧率或配色不支持")
    need(isinstance(steps,list) and 3<=len(steps)<=6, "需要 3–6 步讲解内容")
    title = _text(brief["title"],18)
    canvas = [1920,1080,fps] if orient=="horizontal" else [1080,1920,fps]
    project = dict(schema=1,type=kind,title=title,canvas=canvas,accent=THEMES[theme][0],
                   assets={},segments=[],parent=None)
    for i,step in enumerate(steps,1):
        project["segments"].append(_segment(i,len(steps),step,project,base,THEMES[theme]))
    return project


def create(pid, brief, base):
    folder = ROOT/"projects"/ident(pid)
    need(folder.resolve()==folder and not folder.exists() and not _reserved(folder),
         "只创建新工程，ID 已存在或路径不可用")
    if brief.get("format")=="walkthrough":
        from guide import compile_walkthrough
        project=compile_walkthrough(brief,base)
    else:
        project = compile_brief(brief,base)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".explain-",dir=folder.parent) as tmp:
        stage = Path(tmp)/pid
        stage.mkdir()
        save(stage/"project.json",project)
        save(stage/"brief.json",brief)
        (stage/"创作单.md").write_bytes((Path(__file__).resolve().parents[1]/"templates/创作单.md").read_bytes())
        bind(stage,project)
        rows,audio,_,frames = plan(stage,project)
        need(not folder.exists(), "项目 ID 已被占用")
        stage.rename(folder)
    return dict(id=pid,project=(folder/"project.json").as_posix(),canvas=project["canvas"],
                frames=frames,seconds=round(frames/project["canvas"][2],6),sound=bool(audio),
                steps=[dict(id=row["seg"]["id"],title=row["seg"]["label"],frames=row["seg"]["frames"],
                            start_frame=row["offset"],source="media" if any(l["kind"]=="media" for l in row["seg"]["layers"]) else "graphics")
                       for row in rows])


def _unique(items):
    need(len(items)==len(dict(items)), "输入 JSON 含有重复字段")
    return dict(items)


def cli(argv):
    parser = argparse.ArgumentParser(prog="director.cmd explain",description="本机结构化讲解模板，由 Codex 代办")
    parser.add_argument("id")
    parser.add_argument("--brief",required=True)
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--pitch")
    a = parser.parse_args(argv)
    try:
        path = _file(Path.cwd(),a.brief,{".json"})
        need(path.stat().st_size<=131072, "讲解稿超出大小限制")
        brief = json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=_unique)
        if (a.pitch or brief.get("type","tutorial")=="tutorial" or brief.get("format")=="walkthrough"):
            from planning import load
            load(a.id,a.pitch,"tutorial" if brief.get("format")=="walkthrough" else brief.get("type","tutorial"))
        info = create(a.id,brief,path.parent)
        print(json.dumps(info,ensure_ascii=False),flush=True)
        if a.preview:
            return subprocess.call([sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"render",a.id]+(["--pitch",a.pitch] if a.pitch else []),cwd=ROOT)
        return 0
    except (ValueError, TypeError, KeyError, IndexError, OSError, ArithmeticError, subprocess.SubprocessError) as e:
        print(json.dumps(dict(error=str(e) if isinstance(e,ValueError)
                              else "请核对讲解字段、媒体时长、原声授权及本机组件"),ensure_ascii=False))
        return 2
