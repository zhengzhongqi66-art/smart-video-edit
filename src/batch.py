"""Deterministic folder-to-preview runner. Only unresolved editorial choices leave a local question."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import sys
import time
from collections import Counter

import inventory
import library
import shotmap
import pipeline as p
from pipeline import ROOT,ident,need,read,save,digest,key
from director import project_folder

KINDS={"介绍":"intro","电商":"commerce","教学":"tutorial",**{t:t for t in p.TYPES}}
REVISION="batch/v2"


def _folder(root,names,*,ref=False):
    found=[f for f in root.iterdir() if f.name.casefold() in names]
    need(len(found)<=1,"同一用途存在多个目录，不自动合并")
    if not found:return None
    f=found[0]
    need(not inventory._redirected(f.lstat()) and f.is_dir() and f.resolve()==f,"输入目录需普通本机文件夹")
    return f if ref else inventory._root(f)


def _files(root):
    ignored=Counter()
    result={}
    for f,info in inventory._walk(root,ignored):
        sha=digest(f)
        need(inventory._identity(info)==inventory._identity(f.lstat()),"指纹计算期间源文件被替换")
        result[f.relative_to(root).as_posix()]=sha
    need(not ignored["unreadable"],"部分本机文件无法读取")
    return result


def _reference(folder):
    if folder is None:return None
    movies=[f for f in folder.iterdir() if f.suffix.lower() in p.motion.VIDEO and not f.name.startswith(".")]
    need(len(movies)==1,"对标目录必须明确一条原片；不会自动选择最新版")
    f=movies[0]
    need(not inventory._redirected(f.lstat()) and f.resolve()==f and f.is_file(),"对标片不能重定向")
    return f


def _discover(root,args):
    if args.type:
        yield root,args.type,args.title or root.name
        return
    need(not any((args.title,args.product,args.assign,args.recipe,args.motion,args.style,args.reuse_shots,args.staging,
                  args.overlay,args.keep,args.avoid_box,args.typeset,args.carry_type,args.type_focus)),
         "指定项目参数时需用 --type 处理单个目录，避免把同一文案套进整批")
    for group in sorted(root.iterdir()):
        kind=KINDS.get(group.name.casefold())
        if not kind or inventory._redirected(group.lstat()) or not group.is_dir():continue
        for job in sorted(group.iterdir()):
            if (job.name.startswith(".") or job.name.casefold() in inventory.SKIP or
                inventory._redirected(job.lstat()) or not job.is_dir()):continue
            yield job,kind,job.name


def _assign(values):
    result={}
    for value in values:
        role,eq,ref=value.partition("=")
        need(eq and role not in result,"补充同一角色只能指定一次")
        result[ident(role)]=ident(ref)
    return result


def _identity(job,kind,title,args):
    job=inventory._root(job)
    source=_folder(job,{"素材","sources"})
    audio=_folder(job,{"独立音频","音频","audio"})
    ref=_reference(_folder(job,{"参考","对标","reference"},ref=True))
    need(source or not audio,"有独立音频时应把画面放在 素材/，避免把混音当作源声")
    source=source or job
    need(not (job.is_relative_to(ROOT/"projects") or ROOT.is_relative_to(job)),
         "不要把工程输出或整个仓库当成原素材")
    need(not ref or not (args.motion or args.style or args.recipe or args.assign or args.staging),
         "同源对位保留画面，不额外套用包装或手动指定角色")
    need(not ref or kind!="tutorial","教学需核对实际操作标记，不能直接用对标匹配冒充")
    need(not args.assign or kind!="tutorial","教学需要实录标记而不是镜头猜测")
    need(kind=="commerce" or not args.product,"非电商不接收商品标识")
    need(not (args.reuse_shots and (ref or args.assign or args.fresh_shots)),
         "复用选镜不能和同源还原、手动指派或重新选镜混用")
    kit=library.choose(kind,args.recipe,args.style,args.motion,args.staging) if not ref else None
    if args.art_from:
        from components.art_direction import reference
        kit["art_direction"]=reference(*args.art_from,support=getattr(args,"art_support",None))
        kit["sha256"]=key({k:v for k,v in kit.items() if k!="sha256"})
    if args.type and kind=="commerce" and not ref:
        need(args.product,"单项目电商需明确 --product；不能把宣传标题当作商品 ID")
    product=(args.product or (job.name if not args.type else None)) if kind=="commerce" else None
    files=_files(source)
    need(files,"可剪范围为空，请检查批次目录")
    if audio:need(args.approved_audio,"独立音频未确认，不读取该目录")
    data=dict(schema=REVISION,kind=kind,title=title,product=product,root=job.as_posix(),
              reuse_shots=args.reuse_shots,fresh_shots=args.fresh_shots,explicit_assignment=bool(args.assign),
              media=files,recipe=kit,assignment=_assign(args.assign),reference=digest(ref) if ref else None,
              sound=_files(audio) if audio else None,dry=args.dry_confirmed,verified=args.verified_markers)
    from components.layer_policy import request
    policy=request(args)
    if policy:
        need(not ref,"同源对标不改包装，请另做明确的包装项目")
        data["layer_request"]=policy
    return data,source,ref,audio


def _sections(brief,compiled=None):
    """Auto-recipes already choose complete, frame-aligned shots. No estimated durations."""
    fps=brief["canvas"][2]
    cursor=0
    result=[]
    kit=brief.get("kit",{})
    adaptive=kit.get("staging",{}).get("name")=="adaptive"
    for i,shot in enumerate(brief["shots"]):
        a,b=shot["range"]
        n=round((b-a)*fps)
        need(n>0 and abs((b-a)*fps-n)<.00001,"已选镜头缺少可核实的整帧区间")
        result.append(dict(id=ident(shot["id"]),label=shot["label"],frames=n,fps=fps,
                           global_frames=[cursor,cursor+n],seconds=n/fps))
        if "layer_policy" in shot:
            from components.layer_policy import report
            result[-1]["layer_policy"]=report(shot["layer_policy"],brief.get("clean",False))
        if compiled is not None:
            seg=compiled["segments"][i]
            need(seg["id"]==shot["id"] and seg["frames"]==n,"排字与选镜段不一致")
            result[-1]["staging"]=(dict(applied=False,reason="净版不编排") if brief.get("clean") else
                                   compiled["staging_decisions"][shot["id"]])
            if "layer_policy" in seg:
                from components.layer_policy import report
                result[-1]["layer_policy"]=report(seg["layer_policy"],brief.get("clean",False))
        elif not adaptive and "staging" in kit:
            from components.staging import route
            result[-1]["staging"]=route(brief["kit"]["staging"],shot,n,fps,i,len(brief["shots"]),brief.get("clean"))
        cursor+=n
    if adaptive:
        from components.arrangement import decide
        inputs=[(s,r["frames"],s.get("heading") or brief["title"])
                for s,r in zip(brief["shots"],result,strict=True)]
        for row,state in zip(result,decide(kit,brief["canvas"],inputs,brief.get("clean")),strict=True):
            row["staging"]=state
    return result


def _workload(folder,project,clean,only):
    """Use the renderer's real keys. Encoded size cannot be inferred from duration."""
    import shutil
    rows,audio,_,frames=p.plan(folder,project,clean,only)
    pcm=0
    if audio and "spec" in audio and audio["stems"] is None:
        from soundtrack import TRACKS
        pcm=audio["spec"]["samples"]*2*4*(len(TRACKS)+1)
    return dict(only=only,variant="clean" if clean else "design",
                frames=frames,global_offset=rows[0]["offset"],fps=project["canvas"][2],
                redraw=[r["seg"]["id"] for r in rows if not r["hit"]],
                reuse=[r["seg"]["id"] for r in rows if r["hit"]],
                audio="absent" if not audio else "reuse" if audio["hit"] else "render",
                new_stem_pcm_bytes=pcm,new_encoded_bytes=None,free_bytes=shutil.disk_usage(folder).free)


def _render(folder,pitch,*,change=None,only=None,clean=False):
    cmd=[sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"render",folder.name]
    if pitch:cmd.extend(["--pitch",pitch])
    if change:cmd.extend(["--change",change])
    if only is not None:cmd.extend(["--only",ident(only)])
    if clean:cmd.append("--clean")
    proc=sp.run(cmd,cwd=ROOT,capture_output=True,encoding="utf8",errors="replace")
    need(proc.returncode==0,(proc.stderr.strip() or proc.stdout.strip() or "渲染失败")[-400:])
    result=json.loads(proc.stdout.strip().splitlines()[-1])
    return ident(result["version"])


def _preview(folder,version,*,only=None,clean=False):
    from delivery import verify
    from receipt import describe
    check=verify(folder,version)
    rec=describe(folder,version)
    need(rec["only"]==only and rec["variant"]==("clean" if clean else "design") and
         rec["motion_mode"]=="full" and not (check.get("continuity") or {}).get("blocked"),
         "试剪范围、包装版本不符或声音未确认")
    approved=False
    if (folder/"review"/"events.json").is_file():
        from review import status
        approved=status(folder,version)["creator_approved"]
    extra={k:rec[k] for k in ("only","variant","global_offset","evidence_windows","evidence_scope","staging","layer_policies") if k in rec}
    if only is not None:
        extra["scope_note"]="单段预览，非全片确认；单段独立混音不能代替跨段接缝与配乐让位的听审"
    return dict(version=version,technical=check["technical"],movie=rec["movie"],seconds=rec["duration_s"],**extra,
                sha256=check["sha256"],frames=check["frames"],usage=rec["usage"],usage_detail=rec.get("usage_detail"),
                chapters=rec["chapters"],audio_warnings=rec["audio_warnings"],human_approved=approved,
                redrawn=rec["redrawn"],reused=rec["reused"],audio_reused=rec["audio_reused"])


def _one(job,kind,title,args,expected=None,*,only=None,clean=False,inspect=False):
    start=time.monotonic()
    data,source,ref,audio=_identity(job,kind,title,args)
    scoped=only is not None or clean
    need(not (ref and scoped),"同源对标须整片独立复测声音和画面，不按局部或净版代替")
    slot=("clean" if clean else "design")+":"+(only or "*")
    original_key=key(data)
    if expected is not None:
        need(expected.get("input_key")==original_key,"规划后素材、用途、模板或参数变化，请按当前目录重新规划")
    # Each local reply can resolve one or more *new* roles. Walk the chain on restart.
    from autorecipe import _ROLES
    allowed=_ROLES.get(kind,{}) if not ref and not args.reuse_shots else {}
    accepted={}
    while True:
        fingerprint=key(data)
        answer=ROOT/".local"/"batches"/("auto-"+fingerprint[:20])/"selection.json"
        need(answer.resolve()==answer,"选择记录重定向")
        if not answer.is_file():break
        selected=read(answer)
        more=selected["assignment"]
        need(selected["fingerprint"]==fingerprint and isinstance(more,dict) and more
             and more.keys()<=allowed.keys()-data["assignment"].keys(),"选择记录超出本轮范围或重复指定")
        for mid in more.values():ident(mid)
        accepted.update(more)
        data["assignment"].update(more)
    frozen=None if ref else shotmap.lookup(data)
    map_id=key(frozen)[:32] if frozen else None
    selection_mode="reference" if ref else ("recalled" if frozen else "planned")
    pid="auto-"+fingerprint[:20]
    if expected is not None and (args.preview or inspect):
        need(expected.get("ready") and pid==expected.get("project"),
             "尚未完成这版规划或选择已变，先不带试剪参数续跑")
    folder=project_folder(pid)
    state=ROOT/".local"/"batches"/pid
    need(state.resolve()==state,"批次目录重定向")
    state.mkdir(parents=True,exist_ok=True)
    info=state/"state.json"
    need(info.resolve()==info,"批次记录重定向")
    sections=[]
    layout_key=None
    def done(status,**result):
        body=dict(project=pid,type=kind,title=title,status=status,input_key=original_key,elapsed_s=round(time.monotonic()-start,4),
                  recipe=(data["recipe"] or {}).get("recipe"),runtime="local_rules",
                  shot_map=map_id,sections=[s for s in sections if only is None or s["id"]==only],
                  selection="cached" if status=="reused" else selection_mode,**result)
        if layout_key:body["layout_key"]=layout_key
        save(state/("run-"+p.clock()+".json"),body)
        return body

    def checked(result,previous=False):
        # On a repeat, re-check the actual named movie, not the presence of an output path.
        if ref:
            from comparecut import compare
            proof=state/"measurement.json"
            if proof.is_file():
                report=read(proof)
                need(report["movie_sha256"]==result["sha256"] and report["reference_sha256"]==digest(ref),
                     "复测记录与当前输出不符")
            else:
                report=compare(pid,result["version"],ref)
                save(proof,report)
            risks=report["audio"]["bed"]["risks"]
            result["comparison"]=report["report"]
            if risks or report["audio"]["reference_present"]!=report["audio"]["movie_present"]:
                return done("needs_listen",route="audio",reasons=["已完成技术复测但存在声音疑点，禁止自动采用"],
                            risks=risks,comparison=report["report"],version=result["version"],rendered_now=not previous)
        if previous:return done("reused",prior=result,rendered_now=False)
        return done("preview",**result,sound_mode=sound["mode"],rendered_now=True,pitch=pitch)

    if info.exists():
        old=read(info)
        need(old["fingerprint"]==fingerprint,"批次标识冲突")
        cached=old.get("scoped",{}).get(slot,{}) if scoped else old
        if cached.get("version"):
            v=ident(cached["version"])
            if not ref:
                map_id=old["shot_map"]
                need(not frozen or key(frozen)[:32]==map_id,"已缓存版本与指定选镜记录不符")
            if expected is not None and (args.preview or inspect):
                need(map_id==expected["shot_map"],"已缓存版本与授权的选镜不符")
            prior=_preview(folder,v,only=only,clean=clean)
            layout_key=old.get("layout_key")
            if layout_key and expected is not None:
                need(expected.get("layout_key")==layout_key,"缓存排字结果与原计划不符")
            need(prior["sha256"]==cached["sha256"],"旧输出摘要不一致，不冒充命中")
            if not ref:
                # Use the verified version, never a mutable brief left beside the draft.
                timeline=read(folder/"versions"/v/"timeline.json")
                fps=timeline["fps"]
                sections=[dict(id=s["id"],label=s["label"],frames=s["frames"],fps=fps,
                               global_frames=[s["global_frame"],s["global_frame"]+s["frames"]],
                               seconds=s["frames"]/fps) for s in timeline["sections"]]
                for s in sections:
                    if s["id"] in prior.get("layer_policies",{}):
                        s["layer_policy"]=prior["layer_policies"][s["id"]]
                if "staging" in prior:
                    for s in sections:
                        s["staging"]=prior["staging"].get(s["id"],dict(applied=False,reason="该版未编排此段"))
            return checked(prior,True)
    else:old={}
    if folder.exists():
        need(old.get("draft_sha256") and digest(folder/"project.json")==old["draft_sha256"]
             and digest(folder/"sources.lock.json")==old["locks_sha256"],
             "原批次已人工修改或上次建档未完成，不覆盖。请检查工作稿")
        known={old.get("version"),*(item["version"] for item in old.get("scoped",{}).values())}
        need(all(f.parent.name in known for f in (folder/"versions").glob("*/result.json")),
             "存在尚未登记的完成版，停止重复渲染")
    inventory_file=state/"inventory.json"
    index=read(inventory_file) if inventory_file.is_file() else inventory.scan(source,cached=True)
    if not inventory_file.is_file():save(inventory_file,index)
    need(index.get("schema")=="source-inventory/v1","索引异常")
    actual={name:a["sha256"] for a in index["assets"].values() for name in (a["path"],*a["aliases"])}
    need(actual==data["media"],"素材扫描后发生改变，请重试")
    def hold(route,reasons,**extra):
        roles=[d for d in extra.get("decisions",[]) if isinstance(d,dict)
               and d.get("status") in ("ambiguous","unclassified")]
        options={item["src"] for role in roles for item in role["candidates"]}
        report=dict(schema="question/v1",project=pid,route=route,reasons=reasons,transport="local_file_only",
            fingerprint=fingerprint,kind=kind,choices=roles,assigned=data["assignment"],
            can_assign=route=="editorial" and bool(allowed) and bool(options) and not frozen,
            candidates=[dict(id=k,path=m["path"],kind=m["kind"],duration=m["duration"],dims=m["dims"])
              for k,m in index["assets"].items() if k in options])
        question=state/"decision.json"
        save(question,report)
        return done("needs_judgment" if route=="editorial" else "blocked",route=route,reasons=reasons,
                    question=question.as_posix(),rendered_now=False,**extra)

    pitch=None
    if ref:
        import conform
        out=state/"alignment"
        if (out/"alignment.json").is_file():
            report=read(out/"alignment.json")
            need(report["reference_sha256"]==data["reference"],"原片指纹改变")
            if report["status"]=="picture_map" and report["reference"]["audio"]:
                report=conform.add_audio(ref,source,out)
        else:
            need(not out.exists(),"上轮对位中断，保留证据，拒绝覆盖")
            report=conform.align(ref,source,index,out)
        conform._summary(report,out)
        if not report.get("sources") or any(not c.get("src") for c in report["parts"]):
            return hold("editorial",["不是完整同源素材。需判断是换品仿写还是缺镜，不自动拼凑。"])
        proposal=dict(ready=True,decisions=[dict(shots=len(report["parts"]),sources=len(report["sources"]))])
    else:
        binding=shotmap.resolve(frozen,index) if frozen else {}
        if kind=="tutorial":
            from autolesson import propose
            proposal=propose(source,index,title,verified_markers=args.verified_markers,**binding)
        else:
            from autorecipe import propose
            if frozen:
                need(all(binding["reuse"][r]["src"]==mid for r,mid in accepted.items()),
                     "已保存的选择与本次回复不符，请另开选镜方案")
            else:
                binding["assign"]=data["assignment"]
            proposal=propose(source,index,kind,title,data["product"],**binding)
        if not proposal["ready"]:
            return hold("editorial",proposal["reasons"],decisions=proposal.get("decisions",[]))
        if kind=="tutorial":
            import planning
            concept=planning.freeze(pid,proposal["concept"])
            if not concept["pitch"]:return hold("editorial",concept["missing"])
            pitch=concept["pitch"]
        brief=proposal["brief"]
        map_id=shotmap.remember(data,index,brief,frozen)
        if "layer_request" in data:
            from components.layer_policy import prepare
            prepare(brief,data["layer_request"])
        brief["kit"]=data["recipe"]
        brief["shot_map"]=map_id
        compiled=None
        if brief["kit"].get("staging",{}).get("name")=="responsive":
            import studio
            compiled=studio.pack(index,source,brief)
            layout_key=key(compiled["staging_decisions"])
            if expected is not None and (args.preview or inspect):
                need(expected.get("layout_key")==layout_key,"画面排字与原计划不符，重新规划")
        sections=_sections(dict(brief,clean=True) if clean else brief,compiled)
        if only is not None:
            need(any(s["id"]==only for s in sections),"未找到规划中的指定段，不扩大到整片")
    save(state/"decisions.json",proposal["decisions"])
    if not (args.preview or inspect):
        return done("planned",decisions=proposal["decisions"],rendered_now=False,pitch=pitch)
    need(args.approved_sources,"试剪需要确认本批可剪素材")
    if expected is not None:
        need(map_id==expected["shot_map"],"选镜方案与先前规划不一致，停止试剪")
    if not folder.exists():
        if ref:
            import conformplan
            conformplan.create(pid,source,report,kind,headroom_db=1.2)
        else:
            import studio
            studio.intake(folder,source,brief,index)
            if brief.get("audio")=="none":
                q=read(folder/"project.json")
                need(not any(s.get("sound") for s in q["segments"]),"不能把有声计划改成无声")
                q["audio"]=None
                save(folder/"project.json",q)

    def checkpoint():
        if layout_key:old["layout_key"]=layout_key
        old.update(fingerprint=fingerprint,shot_map=map_id,draft_sha256=digest(folder/"project.json"),
                   locks_sha256=digest(folder/"sources.lock.json"))
        save(info,old)
    checkpoint()
    import autosound
    sound=autosound.prepare(folder,audio,approved=args.approved_audio,dry=args.dry_confirmed)
    checkpoint()
    if not sound["ready"]:return hold("audio",sound["reasons"])
    project=read(folder/"project.json")
    if pitch:
        import planning
        planning.prepare(folder,project,pitch,clean=clean)
    if not ref:
        if layout_key:
            need(key(project.get("staging_decisions"))==layout_key,"工作稿排字与预检不一致")
        if not clean and brief["kit"].get("staging",{}).get("name")=="adaptive":
            need(project.get("staging_decisions")=={r["id"]:r["staging"] for r in sections},
                 "标题编排与预检不一致，不试剪")
        need(project["shot_map"]==map_id and project["canvas"]==brief["canvas"] and
             [(s["id"],s["frames"]) for s in sections]==[(s["id"],s["frames"]) for s in project["segments"]],
             "编译后的分段与规划不符，不执行")
    if inspect:
        return done("inspected",workload=_workload(folder,project,clean,only),sound_mode=sound["mode"],
                    rendered_now=False,pitch=pitch)
    # Recheck the entire selection before encoding, not just the first visual.
    refreshed=_identity(job,kind,title,args)[0]
    refreshed["assignment"].update(accepted)
    need(key(refreshed)==fingerprint,"源文件在计划后改变，停止渲染")
    version=_render(folder,pitch,only=only,clean=clean)
    result=_preview(folder,version,only=only,clean=clean)
    record=dict(version=version,sha256=result["sha256"])
    if scoped:old.setdefault("scoped",{})[slot]=record
    else:old.update(record)
    checkpoint()
    return checked(result)


def decide(argv):
    """Accept only a minimal structured answer; never run untrusted text or change an existing cut."""
    import re
    parser=argparse.ArgumentParser(prog="director.cmd decide")
    parser.add_argument("id")
    parser.add_argument("--assign",action="append",required=True)
    args=parser.parse_args(argv)
    need(re.fullmatch("auto-[0-9a-f]{20}",args.id),"需要批次的缺口编号")
    folder=ROOT/".local"/"batches"/args.id
    file=folder/"decision.json"
    need(file.resolve()==file and file.is_file(),"没有这条本地选择请求")
    pending=read(file)
    need(pending.get("can_assign") is True and pending["project"]==args.id and
         args.id=="auto-"+pending["fingerprint"][:20],"只能回复镜头用途或候选同分问题")
    requested=_assign(args.assign)
    valid=set({"commerce":"hook product demo result cta","intro":"effect pain demo work"}[pending["kind"]].split())
    choices={r["role"]:{c["src"] for c in r["candidates"]} for r in pending["choices"]}
    prior=pending.get("assigned",{})
    need(not requested.keys() & prior.keys() and not set(prior.values()) & set(requested.values()),
         "已有选择不可重复覆盖或占用，请另开选镜方案")
    need(len(set(requested.values()))==len(requested) and all(
         role in valid and value in choices.get(role,set()) for role,value in requested.items()),
         "角色与指定候选不符，不能指派重复、缺失或跨项目素材")
    answer=folder/"selection.json"
    data=dict(fingerprint=pending["fingerprint"],assignment=requested)
    need(answer.resolve()==answer,"选择路径重定向")
    if answer.exists():need(read(answer)==data,"已有不同选择，需另建显式指派分支")
    else:
        with answer.open("x",encoding="utf8") as f:json.dump(data,f,ensure_ascii=False)
    print(json.dumps(dict(project=args.id,recorded=requested,rendered=False),ensure_ascii=False))
    return 0


def parse(argv):
    parser=argparse.ArgumentParser(prog="director.cmd batch",allow_abbrev=False,description="按本机素材目录运行；无模型、无服务、无自动发布")
    parser.add_argument("root",type=Path)
    parser.add_argument("--type",choices=p.TYPES)
    for name in ("title","product","style","motion","recipe"):parser.add_argument("--"+name)
    parser.add_argument("--staging",help="编排：responsive、adaptive、press、scope、folio、sequence，或用 / 自选开篇/过程/收尾")
    parser.add_argument("--art-from",nargs=2,metavar=("PROJECT","VERSION"),help="仅参考指定设计版的字族、用色和层次；不扩大原画授权")
    parser.add_argument("--art-support",choices=("body",),help="副字与正文字族一致")
    parser.add_argument("--carry-type",action="append",default=[],metavar="A:B[:C]",
                        help="已各自授权相同文案、时窗相接的相邻段共用版式和动效时钟")
    parser.add_argument("--type-focus",action="append",default=[],metavar="SEG:原词",
                        help="单行主文案的原词强调候选；空间或对比不足时保留整句")
    parser.add_argument("--typeset",action="append",nargs=7,default=[],
                        metavar=("SEG","ROLE","START","END","BOX","TITLE","DETAIL"),
                        help="原画排字（默认使用 responsive）；段内起止秒，区域 full 或 x,y,w,h，无副文案用 -")
    parser.add_argument("--keep",action="append",default=[],metavar="SEG",help="指定原画段，不加包装")
    parser.add_argument("--overlay",action="append",default=[],metavar="SEG:EFFECT[:START:END[:BOX[:TEXT]]]",
                        help="原画叠加；时间用段内秒数，区域为输出像素 x,y,w,h")
    parser.add_argument("--avoid-box",action="append",default=[],metavar="SEG:X,Y,W,H",help="本次叠加避让区")
    parser.add_argument("--assign",action="append",default=[],metavar="ROLE=ASSET")
    parser.add_argument("--reuse-shots",metavar="MAP",help="按已核对的选镜编号匹配相同素材，不继承授权")
    for name in ("approved-sources","verified-markers","approved-audio","dry-confirmed","preview","fresh-shots"):
        parser.add_argument("--"+name,action="store_true")
    args=parser.parse_args(argv)
    if (args.typeset or args.art_from) and args.staging is None:args.staging="responsive"
    need(not args.art_support or args.art_from,"副字跟随正文需要明确的设计版")
    need(not args.art_from or (args.type and args.staging=="responsive"),"风格基线只适用于单任务响应式编排")
    need(not args.preview or args.approved_sources,"未确认素材，只允许计划")
    need(not args.dry_confirmed or args.approved_audio,"干声声明须配合已确认独立音源")
    args.root=inventory._root(args.root)
    return args


def run(args,*,expected=None,project=None,only=None,clean=False,inspect=False,all_projects=False):
    entries=list(_discover(args.root,args))
    need(entries,"没有可用批次。请指定 --type，或按片型/项目名组织")
    total=len(entries)
    if project or only or clean or inspect or all_projects:
        need(expected and (args.preview != inspect) and args.approved_sources,
             "指定范围需使用已规划的任务及本次明确的素材授权")
    if expected is not None and (args.preview or inspect):
        need(set(expected)=={key(job.as_posix()) for job,_,_ in entries},
             "批次目录有增减，先重新规划，不将新任务纳入原授权")
        need(not all_projects or not (project or only or clean),"整批不能混用单项目、单段或净版")
        if project:
            entries=[entry for entry in entries if expected[key(entry[0].as_posix())].get("project")==project]
            need(len(entries)==1,"任务号内没有唯一对应的已规划项目")
        need(len(entries)==1 or all_projects,"有多个项目，请逐个指定 --project，已确认整批才可加 --all-projects")
    jobs=[]
    for job,kind,title in entries:
        job_key=key(job.as_posix())
        try:
            pinned=expected.get(job_key,{}) if expected is not None else None
            jobs.append(_one(job,kind,title,args,pinned,only=only,clean=clean,inspect=inspect))
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError,RuntimeError,sp.SubprocessError) as ex:
            jobs.append(dict(type=kind,title=title,status="error",reasons=[str(ex)]))
        jobs[-1]["task_key"]=job_key
    result=dict(schema=REVISION,counts=dict(Counter(i["status"] for i in jobs)),jobs=jobs)
    if expected is not None and (args.preview or inspect):
        result["scope"]=dict(project=project,only=only,clean=clean,inspected_only=inspect,
                             all_projects=all_projects,not_selected=total-len(entries))
    base=ROOT/".local"/"batches"
    need(base.resolve()==base,"批次报告路径重定向")
    base.mkdir(parents=True,exist_ok=True)
    file=base/("summary-"+p.clock()+".json")
    save(file,result)
    return dict(result,report=file.as_posix())


def exit_code(result):
    return 0 if all(i["status"] in ("preview","reused","planned","inspected") for i in result["jobs"]) else 2


def cli(argv):
    result=run(parse(argv))
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return exit_code(result)
