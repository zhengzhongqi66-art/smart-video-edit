"""MV skill: inspect an entire approved song, freeze decisions, build a NEW normal project."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import inventory
import motion
import pipeline as p
from pipeline import ROOT, need, key, digest, read, save
from components import mv_layout, mv_score, typefaces, type_pair, visual_layout, visual_clock, art_direction
from components.layer_policy import region

HOME = ROOT/".local"/"mv-plans"
SCHEMA = "mv-director/v1"


def compiler():
    files = ("components/mv.py","components/mv_layout.py","components/mv_score.py",
             "components/drivers.py","components/edit_rhythm.py")
    return key([visual_layout.compiler(),*[digest(ROOT/name) for name in files]])


def source(name):
    path = Path(name)
    root = inventory._root(path.parent)
    path = root/path.name
    need(path.is_file() and not inventory._redirected(path.lstat()) and path.resolve()==path and
         not inventory.REFERENCE.search(path.name) and not any(bad in path.name for bad in ("未授权","待确认","禁剪")),
         "只可使用已核准的普通本机素材，不能读取参考片或链接")
    return p.local(root,path.name)


def sources(args):
    if args.folder:
        need(not (args.video or args.music or args.lyrics),"目录模式与逐项指定不能混用")
        files = list(inventory._root(args.folder).iterdir())
        def one(ext):
            matches = [f for f in files if f.suffix.lower() in ext]
            need(len(matches)==1,"目录需要唯一底片、整轨和 SRT；多镜头须按创作顺序逐项指定")
            return matches[0]
        args.video,args.music,args.lyrics = [one(motion.VIDEO|motion.IMAGES)],one(p.AUDIO),one({".srt"})
    need(args.video and args.music and args.lyrics,"缺少可剪画面、完整音乐或已核对歌词时码")
    need(len(args.video)==1 or args.auto_cuts,"多镜头只在明确允许剪尾对齐时使用 --auto-cuts")
    paths = {"music":source(args.music)}
    need(paths["music"].suffix.lower() in p.AUDIO,"须给出独立的完整混音，不推断分轨")
    for i,name in enumerate(args.video):
        path = source(name)
        need(path.suffix.lower() in motion.VIDEO|motion.IMAGES,"底片只接受本地视频或图片")
        paths[f"clip{i+1:03}"] = path
    return paths,source(args.lyrics)


def signature(project):
    """Bind all actual layers (including clean), offsets, original inputs and explanatory evidence."""
    return key({k:v for k,v in project.items() if k not in ("mv_key","project_id")})


def check(project):
    marked = any("mv_phase" in l for s in project["segments"] for l in s["layers"])
    if project.get("format")!=SCHEMA and not marked and not ({"mv","mv_key"}&project.keys()):return
    need(project.get("format")==SCHEMA and project.get("mv_key")==signature(project),
         "MV 编排、时钟或底片已变化，按整曲重新规划，不沿用旧决策")
    mv = project["mv"]
    need(not mv["blocked"] and mv["schema"]==SCHEMA,"存在尚未解决的歌词或画面冲突")
    actual = Counter()
    for shot in project["segments"]:
        need(shot["layers"][:1]==shot["clean_layers"] and len(shot["clean_layers"])==1,
             "MV 净版底片与设计版不一致")
        for row in shot["layers"][1:]:
            need("mv_phase" in row and "visual_phase" not in row and row["kind"] in ("column","reveal"),"歌词层未经整曲规划")
            phase = row["mv_phase"]
            a,b = row["at"]
            need(0<=a<b<=shot["frames"],"MV 跨镜包络越界")
            visual_clock.validate(phase,b-a)
            actual[row["name"]] += b-a
    expected = Counter()
    for line in mv["lines"]:
        if line["status"]=="rest":continue
        for row,start in zip(line["layers"],line["motion"]["starts"],strict=True):
            expected[row["name"]] = line["at"][1]-start
    need(expected==actual,"规划的词组未完整落到画面时钟")


def audit(folder,version):
    """Compare actual glyph windows to the archived decisions; identify bypassed runs."""
    from delivery import verify
    status = verify(folder,version)
    root = folder/"versions"/p.ident(version)
    result = read(root/"result.json")
    project = read(root/"project.json")
    rows = {s["id"]:s for s in result["segments"]}
    graphics = []
    for s in project["segments"]:
        if s["id"] not in rows or result["variant"]=="clean":continue
        row = rows[s["id"]]
        for l in s["layers"]:
            if l.get("kind") not in ("column","reveal","type") or not l.get("enabled",True):continue
            at = l.get("at",[0,s["frames"]])
            graphics.append((l["kind"],l.get("font"),l.get("size"),l.get("text"),row["offset"]+at[0],row["offset"]+at[1]))
    evidence = dict(version=version,technical=status["technical"],variant=result["variant"],
                    integrated="mv" in project,graphic_windows=len(graphics),
                    kinds=dict(Counter(r[0] for r in graphics)),fonts=dict(Counter(r[1] or "default" for r in graphics)))
    if "mv" in project:
        evidence.update(mv=report(project,result))
    else:
        evidence["limit"]="该版没有整曲决策证据，不能由字体或图层数量推断已使用 MV 编排"
    return evidence


def compile_song(args):
    paths,lyrics = sources(args)
    lyrics_hash = digest(lyrics)
    assets = {name:dict(path=path,sha256=digest(path),**p.media_info(path)) for name,path in paths.items()}
    music = assets["music"]
    fps = args.fps
    need(music.get("audio") and math.isfinite(music["audio"]),"缺少可用整轨")
    n = math.floor(music["audio"]*fps+.000001)
    canvas = [1080,1920,fps] if args.portrait else [1920,1080,fps]
    drive,pulses,seconds = mv_score.listen(music["path"],n,fps,measured=True)
    n = len(drive)
    lines = mv_score.parse(lyrics,n,fps,args)
    avoid = {}
    for value in args.avoid:
        cid,box = value.split(":",1)
        need(cid=="all" or any(c["id"]==cid for c in lines),"避让区找不到对应歌词")
        avoid.setdefault(cid,[]).append(region(box,canvas))
    sections = mv_score.describe(lines,drive,pulses,fps)
    refs = [name for name in paths if name!="music"]
    lengths = []
    for ref in refs:
        item = assets[ref]
        need(item["dims"],"底片必须含画面")
        need(not item["audio"] or args.replace_sound,"底片有声，须明确授权使用整曲替换原声")
        lengths.append(math.floor(item["duration"]*fps+.000001) if item["duration"] is not None else n)
    starts = [0.]*len(refs)
    ranged = set()
    for value in args.window:
        index,start,end = value.split(":")
        i = int(index)-1
        a,b = float(start),float(end)
        need(0<=i<len(refs) and i not in ranged and assets[refs[i]]["duration"] is not None
             and 0<=a<b<=assets[refs[i]]["duration"]+.000001,"镜头源窗口重复、缺失或越界")
        ranged.add(i)
        lengths[i] = math.floor((b-a)*fps+.000001)
        starts[i] = a
    need(len(refs)>1 or paths[refs[0]].suffix.lower() in motion.IMAGES or lengths[0]==n or args.auto_cuts,
         "底片比整曲长，须限定窗口或明确授权剪尾")
    cuts,evidence = mv_score.allocate(lengths,n,lines,pulses,drive,fps)
    shots = []
    for i,ref in enumerate(refs):
        base = dict(kind="media",src=ref,fit="contain",start=starts[i])
        shots.append(dict(id=f"shot{i+1:03}",frames=cuts[i+1]-cuts[i],label=f"镜头 {i+1}",
                          layers=[base],clean_layers=[deepcopy(base)]))
    project = dict(schema=1,type="intro",format=SCHEMA,title=args.title or lyrics.stem,
                   canvas=canvas,accent="#efe6cd",audio=dict(src="music",start=0),
                   assets={name:dict(path=item["path"].as_posix(),sha256=item["sha256"],role="source")
                           for name,item in assets.items()},segments=shots)
    palette = type_pair.system(lines,args.style)
    support,mark = getattr(args,"art_support",None),getattr(args,"art_mark",None)
    need(not (support or mark) or getattr(args,"art_from",None),"副字或装饰引用需要明确的设计版")
    if getattr(args,"art_from",None):
        need(args.style=="auto","基线与指定风格不可同时覆盖字族，请二选一")
        palette["reference"] = art_direction.reference(*args.art_from,support=support,mark=mark)
    blocked = mv_layout.arrange(project,assets,lines,avoid,palette)
    fonts = typefaces.fingerprints([l for s in shots for l in s["layers"]])
    project["mv"] = dict(schema=SCHEMA,compiler=compiler(),visual_engine=visual_layout.compiler(),
                         style=palette["style"],palette=palette,sections=sections,lines=lines,
                         art_review=art_direction.judge(lines,canvas,palette.get("reference")),
                         onsets=pulses,edits=evidence,avoid=avoid,blocked=blocked,fonts=fonts,
                         audio_sha256=music["sha256"],source_frames=lengths,ignore_source_audio=args.replace_sound,
                         tail_s=round(seconds-n/fps,6),lyrics_sha256=lyrics_hash)
    need(digest(lyrics)==lyrics_hash and all(digest(paths[k])==a["sha256"] for k,a in assets.items()),
         "规划过程中输入已改变，请重新分析")
    return dict(project=project,lyrics_path=lyrics.as_posix())


def ticket(token):
    need(re.fullmatch("[a-f0-9]{32}",token),"MV 任务号无效")
    path = HOME/(token+".json")
    need(path.resolve()==path,"MV 任务目录不可重定向")
    return path


def plan(args):
    data = compile_song(args)
    token = key(data)[:32]
    file = ticket(token)
    file.parent.mkdir(exist_ok=True,parents=True)
    if file.exists():need(read(file)==data,"MV 任务号冲突")
    else:
        with file.open("x",encoding="utf8") as f:json.dump(data,f,ensure_ascii=False,allow_nan=False)
    project = data["project"]
    mv = project["mv"]
    return dict(status="blocked" if mv["blocked"] else "planned",ticket=token,plan=file.as_posix(),
                title=project["title"],canvas=project["canvas"],frames=sum(s["frames"] for s in project["segments"]),
                cuts=mv["edits"],tail_s=mv["tail_s"],blocked=mv["blocked"],sections=mv["sections"],
                shots=[dict(id=s["id"],frames=s["frames"],start=s["layers"][0]["start"],
                            trim_frames=length-s["frames"]) for length,s in zip(mv["source_frames"],project["segments"])],
                palette=mv["palette"],visual_engine=mv["visual_engine"],art_review=mv["art_review"],
                lines=[{k:l[k] for k in ("id","status","role","mood","form","box","motion","rejected","pairing","intent") if k in l}
                       for l in mv["lines"]],rendered=False)


def build(args):
    from director import project_folder
    need(args.approved_sources,"建档需要核准本次画面、整轨与歌词")
    data = read(ticket(args.ticket))
    need(key(data)[:32]==args.ticket,"MV 计划与任务号不一致")
    project = data["project"]
    mv = project["mv"]
    need(mv["compiler"]==compiler() and digest(source(data["lyrics_path"]))==mv["lyrics_sha256"],
         "歌词或编排引擎已变，请重做 MV 计划")
    need(not mv["blocked"],"未解决的歌词时窗或避让冲突，不能自动删句")
    if "reference" in mv["palette"]:
        ref = mv["palette"]["reference"]
        origin = ref["origin"]
        need(ref==art_direction.reference(origin["project"],origin["version"],support=ref.get("support_policy"),
                                           mark=ref.get("mark_name")),"风格基线已变，更换任务号前请重新规划")
    folder = project_folder(args.project)
    need(not folder.exists() and folder.resolve()==folder,"只允许新项目，不覆盖既有工程")
    for item in project["assets"].values():
        source(item["path"])
        item["confirmed"] = True
    project["mv"]["ticket"] = args.ticket
    project["mv_key"] = signature(project)
    check(project)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=folder.parent,prefix=".mv-") as tmp:
        staged = Path(tmp)/"new"
        staged.mkdir()
        save(staged/"project.json",project)
        p.bind(staged,project)
        rows,_,_,frames = p.plan(staged,project)
        need(not folder.exists(),"项目已存在")
        staged.rename(folder)
    return dict(status="built",project=folder.name,frames=frames,ticket=args.ticket,mv_key=project["mv_key"],
                shots=[r["seg"]["id"] for r in rows],rendered=False)


def report(project,result,pos=None):
    check(project)
    mv = project["mv"]
    a = result.get("global_offset",0)
    b = a+result["frames"]
    design = result["variant"]=="design"
    lines = [c for c in mv["lines"] if c["at"][0]<b and a<c["at"][1]]
    visible = [c for c in lines if c["status"]=="placed"] if design else []
    out = dict(ticket=mv["ticket"],key=project["mv_key"],style=mv["style"],scope=[a,b],
               anchored=[c["id"] for c in visible if "sync" in c],
               ornaments=[c["id"] for c in visible if any("motif" in l.get("finish",{}) for l in c["layers"])],
               mixed=[c["id"] for c in visible if c.get("pairing",{}).get("mixed")],
               forms=dict(Counter(c["form"] for c in visible)),applied=len(visible),
               cuts=[e for e in mv["edits"] if a<=e["frame"]<b],
               tight=[c["id"] for c in visible if c["motion"]["tight"]],
               rest=[c["id"] for c in lines if c["status"]=="rest"])
    if "visual_engine" in mv:out["visual_engine"] = mv["visual_engine"]
    if design and "art_review" in mv:
        out["art_review"] = art_direction.judge(visible,project["canvas"],mv["palette"].get("reference"))
    if pos is not None:
        f = a+pos["frame"]
        out["song_frame"] = f
        out["section"] = next(s for s in mv["sections"] if s["at"][0]<=f<s["at"][1])
        line = next((c for c in visible if c["at"][0]<=f<c["at"][1]),None)
        if line:
            out["cue"] = {k:line[k] for k in ("id","at","role","basis","mood","mood_basis","repeat",
                                                 "energy","onsets","form","box","motion","candidates")}
            out["cue"]["field"] = line["signals"][pos["segment"]]
            if "intent" in line:out["cue"]["intent"] = line["intent"]
            if "pairing" in line:out["cue"]["pairing"] = line["pairing"]
            out["cue"]["active"] = [l["name"] for l in pos.get("typography",[])]
            out["cue"]["phases"] = {l["name"]:f-start for l,start in
                zip(line["layers"],line["motion"]["starts"],strict=True) if start<=f}
    return out


def cli(argv):
    ap = argparse.ArgumentParser(prog="director.cmd skill mv",allow_abbrev=False)
    commands = ap.add_subparsers(dest="op",required=True)
    inspect = commands.add_parser("plan",allow_abbrev=False)
    inspect.add_argument("folder",nargs="?")
    inspect.add_argument("--video",action="append",default=[])
    for name in ("music","lyrics","title"):inspect.add_argument("--"+name)
    for name in ("section","mood","focus","sync","avoid","rest","window"):
        inspect.add_argument("--"+name,action="append",default=[])
    for name in ("portrait","auto-cuts","replace-sound"):
        inspect.add_argument("--"+name,action="store_true")
    inspect.add_argument("--fps",type=int,choices=(24,25,30),default=24)
    inspect.add_argument("--style",choices=("auto","editorial","ink","modern"),default="auto")
    inspect.add_argument("--art-from",nargs=2,metavar=("PROJECT","VERSION"),help="从指定设计版提取字族、比例、颜色与方向，不继承内容或位置")
    inspect.add_argument("--art-mark",help="仅复用用户明确指定的装饰矢量名称，不继承位置和时码")
    inspect.add_argument("--art-support",choices=("body",),help="副字沿用正文笔形，缩小字号分层")
    create = commands.add_parser("build",allow_abbrev=False)
    create.add_argument("ticket")
    create.add_argument("project")
    create.add_argument("--approved-sources",action="store_true")
    review = commands.add_parser("audit",allow_abbrev=False)
    review.add_argument("project")
    review.add_argument("version")
    args = ap.parse_args(argv)
    if args.op=="audit":
        from director import project_folder
        result = dict(status="audited",**audit(project_folder(args.project),args.version))
    else:
        result = plan(args) if args.op=="plan" else build(args)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return 2 if result["status"]=="blocked" else 0
