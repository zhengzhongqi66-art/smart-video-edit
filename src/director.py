"""智能剪辑包装 · Codex 内部的本地执行入口。"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

# Direct launch: local engine modules live here, shared components one level up.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import ROOT,TYPES,ident,read,save,clock,bind,plan,render,need,motion
from meter import measure

def project_folder(pid):
    base=ROOT/"projects"
    folder=base/ident(pid)
    need(folder.resolve().parent==base.resolve() and base.resolve().parent==ROOT,"项目不能重定向")
    return folder

def new(kind,pid):
    folder=project_folder(pid)
    p=read(ROOT/"templates"/(kind+".json"))
    p["title"]=pid
    folder.mkdir(exist_ok=False,parents=True)
    (folder/"media").mkdir()
    save(folder/"project.json",p)
    (folder/"创作单.md").write_text((ROOT/"templates/创作单.md").read_text("utf8"),encoding="utf8")
    print(folder/"project.json")
    print("填本地路径、核对素材与文案、将 confirmed 设为 true，再 bind → plan → render。")

def revise(folder,parent,edits,**options):
    from revision import revise as change
    print(json.dumps(change(folder,parent,edits,**options),ensure_ascii=False))

def main():
    import importlib
    if len(sys.argv)>1 and sys.argv[1]=="skill":
        import runpy
        path=ROOT/".agents"/"skills"/"smart-video-edit"/"scripts"/"workflow.py"
        need(path.resolve()==path and path.is_file(),"缺少本仓库的剪辑技能，不能改用全局副本")
        return runpy.run_path(str(path))["cli"](sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=="decide":
        from batch import decide
        return decide(sys.argv[2:])
    plugins={"skill":"项目技能：自检、仅规划、续跑、按版本定位","decide":"仅补充批次里不确定的镜头选择","library":"检索与复用风格、动效和方案","batch":"按目录自动生产并隔离缺口","pitch":"先策划观众任务与实录证据，缺项时停在策划","continuity":"检查音频断档或接入确认过的独立连续音源","relink":"按版本摘要重连搬迁后的源文件","compare":"与指定参考实测差异","redact":"逐帧核验遮挡的中间素材，不作教程交付","match":"自动匹配对标片与源素材，生成独立复剪计划","explain":"参数化动效讲解",
             "studio":"从新素材目录清点、规划、试剪","storyboard":"证据与分镜编译","trial":"M3 可选对照实验",
             "ledger":"项目消耗统计","review":"人工反馈与差异片","delivery":"校验与交付"}
    plugins["flow"]="通用聚字、音谱对齐与演奏模板"
    plugins["unified"]="素材指纹与音频、跨版 --compare、剪映 --draft 与只读 --audit"
    plugins["pool"]="本地镜头库、区间反馈、跨版本去重与建档"
    if len(sys.argv)>1 and sys.argv[1]=="pool":
        from components.pool_cli import cli
        return cli(sys.argv[2:])
    plugins["fonts"]="本机字体、缺字检查和字样对照"
    if len(sys.argv)>1 and sys.argv[1]=="flow":
        from components.flow_cli import cli
        return cli(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=="fonts":
        from components.typefaces import cli
        return cli(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1] in plugins:
        return importlib.import_module({"match":"conform","explain":"explainer","compare":"comparecut","continuity":"soundguard","pitch":"planning"}.get(sys.argv[1],sys.argv[1])).cli(sys.argv[2:])
    parser=argparse.ArgumentParser(description="智能剪辑包装 · 本地剪辑与代码动画")
    cmds=parser.add_subparsers(dest="cmd",required=True)
    for name,help_text in plugins.items():cmds.add_parser(name,help=help_text)
    c=cmds.add_parser("baseline",help="只读导入历史工程");c.add_argument("id")
    c=cmds.add_parser("new",help="新建项目，不复制历史商品、活动或素材")
    c.add_argument("type",choices=TYPES);c.add_argument("id")
    for cmd,desc in {"bind":"核对并绑定素材","plan":"检查时间轴与预计复用","render":"本机试剪并记录消耗",
                     "_run":"内部渲染进程","revise":"从历史版本生成新工作稿"}.items():
        c=cmds.add_parser(cmd,help=desc,allow_abbrev=cmd not in ("render","_run"))
        c.add_argument("id")
        if cmd in ("plan","render","_run"):
            c.add_argument("--clean",action="store_true");c.add_argument("--only",metavar="段ID")
            c.add_argument("--pitch",help="本项目策划编号；教学出片需先核对实录窗口")
            c.add_argument("--basic",action="store_true",help="显式预览降级：线性缓动与固定框，不依赖 Node")
        if cmd in ("render","_run"):
            c.add_argument("--change",help=argparse.SUPPRESS)
            c.add_argument("--draft",action="store_true",help="可选：另生成本地剪映草稿包，默认只出 MP4")
            c.add_argument("--calibrated",action="store_true",help="采用已标定的竖屏字幕布局")
        if cmd=="bind":c.add_argument("--replace",action="store_true")
        if cmd=="revise":
            c.add_argument("parent");c.add_argument("--text",action="append",default=[])
    c.add_argument("--move",action="append",default=[],help="包装层名=dx,dy")
    c.add_argument("--delta",action="append",default=[],help="段ID=+12 或 段ID=-12，单位帧")
    c.add_argument("--inspect",action="store_true",help="仅预检影响，不改工作稿")
    c=cmds.add_parser("index",help="索引参考片，不加入剪辑时间轴")
    c.add_argument("id");c.add_argument("source",type=Path)
    c=cmds.add_parser("report",help="按版本和成片秒定位反馈，向 Codex 交回本地结果")
    c.add_argument("id");c.add_argument("--version");c.add_argument("--at")
    cmds.add_parser("layers",help="列出可用动画")
    c=cmds.add_parser("usage",help="导出本机用量表");c.add_argument("id")
    a=parser.parse_args()
    if a.cmd=="baseline":
        import baseline
        print(json.dumps(baseline.import54(project_folder(a.id)),ensure_ascii=False));return
    if a.cmd=="layers":
        for name,desc in motion.KINDS.items():print(name.ljust(12),desc)
        return
    if a.cmd=="report":
        from receipt import completed,describe
        folder=project_folder(a.id)
        need(a.at is None or a.version,"按时间定位请先明确版本")
        versions=[a.version] if a.version else completed(folder)
        print(json.dumps([describe(folder,v,a.at) for v in versions],ensure_ascii=False,indent=2))
        return
    if a.cmd=="index":
        import references
        references.build(a.source,ROOT/"references"/ident(a.id));return
    if a.cmd=="usage":
        from ledger import export_csv
        print(export_csv(a.id));return
    if a.cmd=="new":return new(a.type,a.id)
    folder=project_folder(a.id)
    if getattr(a,"change",None) is not None:
        from change import materialize
        need(not (a.basic or a.clean or a.only or a.pitch),"版本修订不可另换画面、时钟或策划")
        # Only the measured child needs to reconstruct the frozen change.
        project=materialize(folder,a.change) if a.cmd=="_run" else None
    else:
        project=read(folder/"project.json")
    if a.cmd=="revise":return revise(folder,a.parent,a.text,moves=a.move,deltas=a.delta,inspect=a.inspect)
    if a.cmd=="bind":
        print("已绑定本机素材：",", ".join(bind(folder,project,a.replace)));return
    if getattr(a,"basic",False):
        project["motion_mode"]="basic"
        print("降级预览：基础线性动画和固定框，不计上游联调通过")
    if project is not None and a.cmd in ("plan","render","_run") and (a.pitch or project.get("story_plan") or
            (project["type"]=="tutorial" and a.cmd!="plan")):
        from planning import prepare
        prepare(folder,project,a.pitch,clean=a.clean)
    if a.cmd=="plan":
        rows,audio,assets,n=plan(folder,project,a.clean,a.only)
        for r in rows:
            s=r["seg"]
            print(s["id"],s.get("label",""),r["offset"],"→",r["offset"]+s["frames"],
                  "复用" if r["hit"] else "新绘",", ".join(l["kind"] for l in s["layers"]))
        print("总帧数",n,"时长",round(n/project["canvas"][2],3),"秒",
              "无音轨" if not audio else "复用音轨" if audio["hit"] else "取原音轨")
        return
    if a.cmd=="render":
        need(not a.draft or not (a.clean or a.basic or a.only),"剪映双输出要求完整设计版")
        need(not a.calibrated or a.draft,"标定只适用于草稿")
        from receipt import describe
        info={}
        code=measure(a.id,[sys.executable,"-B","-X","utf8",str(ROOT/"src"/"director.py"),"_run",*sys.argv[2:]],folder,info)
        if code==0:
            done=next((e for e in info.get("events",[]) if e["stage"]=="preview"),None)
            if a.draft:
                need(done,"没有取得本轮版本号，未生成草稿")
                from unified import build
                try:
                    draft=build(folder,done["version"],draft=True,calibrated=a.calibrated)
                except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as error:
                    print(json.dumps(describe(folder,done["version"]),ensure_ascii=False))
                    raise ValueError(f"MP4 已保留，附加草稿失败；可按版号单独补出：{error}") from error
                print(json.dumps(draft,ensure_ascii=False))
            if done:
                try:print(json.dumps(describe(folder,done["version"]),ensure_ascii=False))
                except (ValueError,KeyError,OSError):print("成片已保存，消耗或版本摘要待核实",file=sys.stderr)
        return code
    render(folder,project,a.clean,a.only)

if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as e:
        print("未执行完毕：",e,file=sys.stderr);sys.exit(2)
