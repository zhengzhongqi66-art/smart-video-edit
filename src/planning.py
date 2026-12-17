"""Pre-production: plan what the viewer must see, then prove it survived the cut.

Codex writes a concept; this file validates its structure, resolves timed source
windows and reports gaps. It cannot infer what a button or a product means.
"""
import argparse
import json
import math
import re
from pathlib import Path

import pipeline as p
from pipeline import need, ident

ROUTES={
    "tutorial":[("start","观众从哪个状态开始，有什么前提？"),
                ("entry","在哪里进入？画面上认哪个控件？"),
                ("operate","具体做什么，最容易误操作的地方是什么？"),
                ("change","操作后哪一处状态会变化？保留多久才能读完？"),
                ("verify","观众怎么验证成功，失败回到哪里？")],
    "intro":[("result","先让观众看到哪个结果？"),("problem","原先卡在哪一步？"),
             ("demo","哪个操作直接证明能力？"),("proof","让观众看够哪组对比或作品？")],
    "commerce":[("hook","观众为什么停下？"),("product","第一次认出具体商品的镜头在哪？"),
                ("use","哪一镜证明正在使用这个商品？"),("reaction","效果或人物反应是什么？")]
}
QUESTIONS={"audience":"给谁看，他已经会什么？","goal":"看完能自己做成什么？",
           "approach":"用什么具体任务贯穿全片，为什么这样开场？",
           "prerequisites":"需要什么起始条件？","fallback":"失败或缺证据时怎么处理？",
           "sound":"什么由人声讲，哪里只留原声，配乐怎样连续？"}
UNKNOWN={"待定","未知","待补","未提供","暂无","TODO","?"}


def _text(value):
    return isinstance(value,str) and 0<len(value.strip())<=300 and value.isprintable() and value.strip() not in UNKNOWN


def outline(kind,goal):
    return dict(type=kind,**{k:goal if k=="goal" else "" for k in QUESTIONS},
                beats=[dict(role=role,why="",show="",say="",proof={}) for role,_ in ROUTES[kind]])


def _window(proof):
    if not isinstance(proof,dict) or not _text(proof.get("observation")):return False
    if proof.get("basis") not in ("creator","observed"):return False
    if not re.fullmatch("[0-9a-f]{64}",str(proof.get("sha256",""))):return False
    ab=proof.get("source_s")
    return (isinstance(ab,list) and len(ab)==2 and all(type(x) in (int,float) and math.isfinite(x) for x in ab)
            and 0<=ab[0]<ab[1])


def assess(brief):
    need(isinstance(brief,dict) and set(brief)<={"type","beats",*QUESTIONS},"策划单包含未知字段")
    kind=brief.get("type")
    need(kind in ROUTES,"需指定电商、介绍或操作教学")
    beats=brief.get("beats",[])
    need(isinstance(beats,list) and len(beats)<=100,"请给出有序的叙事节点")
    path=dict(ROUTES[kind])
    missing=[f"{k}：{q}" for k,q in QUESTIONS.items() if not _text(brief.get(k))]
    seen=set()
    cursor=0
    for i,beat in enumerate(beats):
        need(isinstance(beat,dict) and beat.keys()<={"role","why","show","say","proof"},
             "每个节点只写用途、景别动作、讲法与实录依据")
        role=beat.get("role")
        need(role in path,"节点必须符合当前片型")
        # Permit repeated action/change pairs. Never skip first entrance or finish without a result.
        if role not in seen:
            if list(path)[cursor]!=role:missing.append(f"{i+1}：叙事顺序不完整，先检查 {list(path)[cursor]}")
            seen.add(role)
            cursor+=1
        for field in ("why","show","say"):
            if not _text(beat.get(field)):missing.append(f"{i+1}.{field}：{path[role]}")
        proof=beat.get("proof")
        if proof:
            need(isinstance(proof,dict) and set(proof)<={"basis","observation","source_s","sha256"},"实录依据不支持附加字段")
        if not _window(proof):
            missing.append(f"{i+1}.{role} 缺实际证据：{path[role]}")
    missing.extend(f"缺少 {r}：{hint}" for r,hint in path.items() if r not in seen)
    if beats and beats[-1]["role"]!=list(path)[-1]:missing.append("结尾没有完成本次观众任务")
    if len(beats)>1 and len({b.get("show") for b in beats if _text(b.get("show"))})<2:
        missing.append("没有区分不同节点的实际画面")
    return missing


def _document(brief,missing):
    def show(x):return x if _text(x) else "待补"
    lines=["# "+show(brief.get("goal")),"","**"+("仅策划，不能开剪" if missing else "策划已列齐，开剪前还要核对实录窗口")+"**",""]
    for k,question in QUESTIONS.items():
        lines.extend(["### "+question,show(brief.get(k)),""])
    for i,b in enumerate(brief.get("beats",[]),1):
        lines.extend([f"### {i} · {dict(ROUTES[brief['type']])[b['role']]}",
                      "- 这一段的作用："+show(b.get("why")),"- 观众看到："+show(b.get("show")),
                      "- 观众听到或读到："+show(b.get("say"))])
        proof=b.get("proof")
        if _window(proof):
            lines.append(f"- 依据：{proof['basis']} / {proof['sha256'][:12]} / {proof['source_s']} 秒，{proof['observation']}")
        lines.append("")
    if missing:lines+=["## 开剪前缺口",*["- "+m for m in missing]]
    return "\n".join(lines)+"\n"


def freeze(pid,brief):
    missing=assess(brief)
    payload=dict(schema="pitch/v1",project=ident(pid),brief=brief)
    token=p.key(payload)[:24]
    folder=p.ROOT/".local"/"pitches"/pid/token
    need(folder.resolve()==folder,"策划目录不能重定向")
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/"pitch.json"
    md=folder/"策划.md"
    for file,body in ((path,json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+"\n"),
                      (md,_document(brief,missing))):
        need(file.resolve()==file,"策划文件不能重定向")
        if not file.exists():
            with file.open("x",encoding="utf8",newline="\n") as f:f.write(body)
        need(file.read_text("utf8")==body,"已冻结的策划被改动，请重新提交新依据")
    return dict(stage="need_evidence" if missing else "planned",missing=missing,
                pitch=token if not missing else None,document=md.as_posix(),rendered=False)


def load(pid,token,kind):
    need(isinstance(token,str) and re.fullmatch("[a-f0-9]{24}",token),
         "录屏不等于教程：请先策划并核对实录证据，不能用文字卡代替操作（pitch）")
    file=p.ROOT/".local"/"pitches"/ident(pid)/token/"pitch.json"
    need(file.resolve()==file and file.is_file(),"找不到当前项目已冻结的策划")
    record=p.read(file)
    need(p.key(record)[:24]==token and record.get("project")==pid and record["schema"]=="pitch/v1",
         "策划项目或摘要不一致")
    need(record["brief"]["type"]==kind and not assess(record["brief"]),"片型不符或策划缺证据")
    return record


def bind_windows(project,rows,assets,record):
    """A title, graphic, still, decorative thumbnail or chopped source is not a demonstration."""
    from editclock import project_timeline
    tl,_=project_timeline(rows,project["canvas"],assets)
    fps=tl["fps"]
    cursor=0
    hits=[]
    for i,b in enumerate(record["brief"]["beats"],1):
        proof=b["proof"]
        left,right=proof["source_s"]
        found=None
        for row,section in zip(rows,tl["sections"]):
            for src in section["sources"]:
                layer=row["seg"]["layers"][src["layer"]]
                if (src["sha256"]!=proof["sha256"] or layer.get("decor") or
                    layer["kind"]!="media" or src["speed"]!=1 or "still" in layer or
                    layer.get("intensity",1)!=1 or layer.get("blur")):continue
                x,y=src["source_s"]
                if left+1e-8<x or right>y+1e-8:continue
                origin=section["global_frame"]+src["at"][0]
                a=origin+math.floor((left-x)*fps+1e-7)
                end=origin+math.ceil((right-x)*fps-1e-7)
                if a<cursor or end<=a:continue
                found=dict(role=b["role"],segment=section["id"],layer=src["layer"],
                           source_s=[left,right],frames=[a,end])
                break
            if found:break
        need(found is not None,f"策划第 {i} 项 {b['role']} 不在成片中、顺序不对或被截短，不能用示意替代")
        hits.append(found)
        cursor=found["frames"][1]
    return hits


def prepare(folder,project,token=None,*,clean=False):
    token=token or project.get("story_plan",{}).get("token")
    if not token and project["type"]!="tutorial":return
    rec=load(folder.name,token,project["type"])
    rows,_,assets,_=p.plan(folder,project,clean)
    project["story_plan"]=dict(token=token,record=rec,windows=bind_windows(project,rows,assets,rec))


def check_snapshot(project):
    if project["type"]!="tutorial" and "story_plan" not in project:return
    snap=project.get("story_plan",{})
    rec=snap.get("record")
    need(rec and p.key(rec)[:24]==snap.get("token") and rec["brief"]["type"]==project["type"]
         and not assess(rec["brief"]) and len(snap.get("windows",[]))==len(rec["brief"]["beats"]),
         "没有可追溯的策划和操作证据，不能把历史试片当教程定版")


def resolve_inventory(brief,index):
    """Resolve evidence by inventory ID, not hand-typed paths or guessed file order."""
    from copy import deepcopy
    from studio import blocked
    need(index.get("schema")=="source-inventory/v1","需要已扫描源素材的本机索引")
    out=deepcopy(brief)
    for beat in out.get("beats",[]):
        proof=beat.get("proof",{})
        if "asset" not in proof:continue
        asset=index["assets"].get(ident(proof.pop("asset")))
        need(asset and asset["kind"]=="video" and asset.get("usable") is True
             and asset.get("status")=="sampled" and not blocked(asset),
             "来源不明确、仅供参考或不可剪，不能作为实录证据")
        need(proof.get("sha256",asset["sha256"])==asset["sha256"],"证据与索引摘要冲突")
        proof["sha256"]=asset["sha256"]
        if _window(proof):
            need(proof["source_s"][1]<=asset["duration"]+.001,"证据超出实际片长")
    return out


def cli(argv):
    ap=argparse.ArgumentParser(prog="director.cmd pitch",description="先梳理观众任务，列缺证据，只做策划")
    ap.add_argument("id",type=ident)
    ap.add_argument("--type",choices=p.TYPES)
    ap.add_argument("--goal")
    ap.add_argument("--brief")
    ap.add_argument("--inventory")
    args=ap.parse_args(argv)
    if args.brief:
        need(not args.goal and not args.type,"不要同时输入两个创意方向")
        file=p.local(Path.cwd(),args.brief)
        need(file.suffix==".json" and file.stat().st_size<=256000,"策划仅收本机小型 JSON")
        from explainer import _unique
        brief=json.loads(file.read_text("utf-8-sig"),object_pairs_hook=_unique)
    else:
        need(not args.inventory,"关联素材索引需给出策划内容")
        need(args.type and _text(args.goal),"先给出片型、观众要做成的事")
        brief=outline(args.type,args.goal)
    if args.inventory:
        brief=resolve_inventory(brief,p.read(p.local(Path.cwd(),args.inventory)))
    print(json.dumps(freeze(args.id,brief),ensure_ascii=False))
