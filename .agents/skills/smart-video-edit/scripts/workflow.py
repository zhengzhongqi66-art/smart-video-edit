"""Project skill for director.cmd. No independent runtime, network or model."""
import argparse
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[4]
if not (ROOT/"director.cmd").is_file() or not (ROOT/"src/director.py").is_file():
    sys.exit("安装不完整：需安装 smart-video-edit 仓库根目录（--path . --name smart-video-edit），不能只复制技能子目录。")
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import batch
import library
import pipeline as p
from components import bridge
from director import project_folder
from pipeline import key, need, read, save

SKILL = "smart-video-edit/v1"
HOME = ROOT / ".local" / "skill" / "tickets"


def doctor():
    """Verify tools and numeric bridges by executing probes, not checking folders alone."""
    checks = {}

    def check(name, run):
        try:
            value = run()
            need(value, "缺失或实测不符")
            checks[name] = {"ok": True, "value": value}
        except (OSError, ValueError, TypeError, KeyError, PackageNotFoundError, sp.SubprocessError) as err:
            checks[name] = {"ok": False, "reason": str(err)}

    def tool(name, *flags):
        exe = shutil.which(name)
        need(exe, "未找到本机 " + name)
        return sp.check_output([exe, *flags], stderr=sp.STDOUT, timeout=15).decode("utf8", "replace")

    def packages():
        installed = {}
        for line in (ROOT / "requirements.txt").read_text("utf8").splitlines():
            if "==" not in line or line.startswith("#"):
                continue
            name, pin = line.split("==")
            actual = version(name)
            need(actual == pin, f"{name} 需要 {pin}，当前 {actual}")
            installed[name] = actual
        return installed

    def codecs():
        text = tool("ffmpeg", "-hide_banner", "-encoders")
        return all(re.search(r"\s" + n + r"\s", text) for n in ("libx264", "aac"))

    check("packages", packages)
    check("font", lambda: p.FONT.is_file())
    def verify_fonts():
        from components.typefaces import catalogue, checked, configured
        return {face:len(checked(face)) for face in catalogue() if configured(face)}
    check("fonts", verify_fonts)
    check("ffmpeg", lambda: tool("ffmpeg", "-version").splitlines()[0])
    check("ffprobe", lambda: tool("ffprobe", "-version").splitlines()[0])
    check("encoders", codecs)
    def curves():
        for curve in bridge.CURVES:
            values = bridge.easing(25, curve)
            need((values[0], values[-1]) == (0, 1) and values == sorted(values), "曲线校验失败")
        return list(bridge.CURVES)
    check("motionsmith", curves)
    check("agentcut", lambda: bridge.crop_boxes([(0, 0, 0, 4, 4), (1, 2, 2, 2, 2)], [.5])[0] == (1, 1, 3, 3))
    check("cut-as-code", lambda: bridge.map_to_source([(2, 6, 0, 2)], 1) == 4)
    check("presets", lambda: {group: sorted(items) for group, items in library.catalog().items()})
    def shots():
        from components import shotlib as lib
        records=lib.catalog()
        need([s["number"] for s in records]==list(range(1,151)),"镜头库编号或数量异常")
        for spec in records:
            lib.renderer_key(spec["id"])
            lib.segment(spec["id"],demo=True)
        return {c["name"]:c["count"] for c in lib.categories(records)}
    check("shots", shots)
    def scene():
        from components.scene import Scene
        from components.scene_preset import title_segment
        from components.scene_paint import Renderer
        seg = title_segment("联动","本机图层检查")
        state = Scene(seg,[1920,1080,24]).inspect(90)
        need(callable(Renderer.draw) and state["controls"]["beat"] == 1
             and state["nodes"]["pin"]["effects"][1]["amount"] == 3, "场景联动检查失败")
        return dict(controls=list(state["controls"]), nodes=len(state["nodes"]))
    check("scene", scene)
    def motion_tools():
        from components.scene import Spring
        from components.scene_fx import clusters, BLENDS
        from components.vector import paths, align
        shape = "M0 0 L30 0 L0 30 Z"
        trajectory, = paths("M0 0 Q30 15 60 0")
        need(max(Spring({"spring":{}},48,24).values)>1 and clusters("字e\u0301")== (1,3)
             and trajectory.length>60 and align(shape,shape).shape==(1,2,192,2),
             "场景弹簧、字素或路径计算失败")
        return dict(presets=["signal","orbit","amber"], blend=list(BLENDS))
    check("scene_motion", motion_tools)
    def optics_check():
        from components.optics import shutter, particles
        from components.scene import Scene
        seg=dict(frames=5,layers=[dict(kind="particles",name="dust")],
                 scene=dict(camera=dict(focus=0,aperture=20),nodes=dict(dust=dict(plane=dict(z=300)))))
        frame=Scene(seg,[320,180,24]).inspect(0)
        need(frame["nodes"]["dust"]["effects"][-1]["radius"]>0 and
             len(shutter(dict(samples=3)))==3 and particles({},160,90,0,"#ffeecc").getbbox(),
             "摄影机、景深、粒子或快门未通过")
        return ["light","bloom","particles","shutter","plane","camera"]
    check("scene_optics",optics_check)
    def drive_check():
        import numpy as np
        from components import drivers, charts
        clock=drivers.indices({"time_map":[[0,0],[1,2],[3,2]]},4)
        signal=drivers.sound_features(np.zeros(8000,dtype=np.float32),24)
        chart=dict(title="测试",unit="秒",note="模拟",data=charts.dataset([["甲",0],["乙",1]],"fixture"))
        charts.validate(chart)
        need(clock==[0,2,2,2] and not signal["onset"].any() and
             charts.state(chart,4,5)["points"][1]["display"]=="1.00秒","数据、变速或声音校验失败")
        return dict(inputs=["roi","audio","time_map","csv","compare"],channels=list(signal))
    check("scene_drive",drive_check)
    return dict(skill=SKILL, ready=all(item["ok"] for item in checks.values()), checks=checks,
                scope="执行依赖、模板与数值样例，不代表片源、主观审片或发布验收")


def _ticket(token):
    need(isinstance(token, str) and re.fullmatch("[a-f0-9]{32}", token), "需要当前项目任务编号")
    path = HOME / (token + ".json")
    need(path.resolve() == path, "任务记录不能重定向")
    return path


def _read(token):
    path = _ticket(token)
    need(path.is_file() and path.stat().st_size <= 8_000_000, "缺少本项目的任务记录或记录过大")
    data = read(path)
    need(key(data)[:32] == token and data["skill"] == SKILL and data["engine"] == batch.REVISION,
         "任务内容或执行器版本变化，需重新规划")
    return data


def _freeze(options, result):
    # Never persist a grant to render. A resume is read-only unless newly requested.
    members = {}
    for job in result["jobs"]:
        members[job["task_key"]] = dict(project=job.get("project"), input_key=job.get("input_key"),
            shot_map=job.get("shot_map"), ready=job["status"] in ("planned", "preview", "reused"),
            question=job["status"] == "needs_judgment")
        if "layout_key" in job:
            members[job["task_key"]]["layout_key"] = job["layout_key"]
    data = dict(skill=SKILL, engine=batch.REVISION, options=options, members=members)
    token = key(data)[:32]
    path = _ticket(token)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        need(read(path) == data, "已有任务记录不符，不覆盖")
    else:
        save(path, data)
    return token


def _run(options, prior=None, preview=False, *, ticket=None, project=None, only=None,
         clean=False, inspect=False, all_projects=False):
    args = batch.parse(options)
    need(not args.preview and not args.approved_sources, "plan 只规划，试剪需单独指定已核实的任务编号")
    # Keep the source root absolute even when resume is run from another directory.
    options = [str(args.root), *options[1:]]
    args.preview = preview
    args.approved_sources = preview or inspect
    result = batch.run(args, expected=prior, project=project, only=only, clean=clean,
                       inspect=inspect, all_projects=all_projects)
    # A scoped execution is not a new plan. Keep the original ticket (including siblings)
    # and never retain the approval, preview scope or selection of the next execution.
    token = ticket if preview or inspect else _freeze(options, result)
    print(json.dumps(dict(result, skill=SKILL, ticket=token, preview_requested=preview),
                     ensure_ascii=False, allow_nan=False))
    return batch.exit_code(result)


def lookup(action, query):
    """Read the published route/data index only. Never interpret examples as commands."""
    filename = {"routes": "ROUTES.md", "data": "DATA.md"}[action]
    doc = ROOT / "docs" / filename
    need(doc.resolve() == doc and doc.is_file(), "当前项目缺少说明表：" + filename)
    rows = [[s.strip() for s in line[1:-1].split("|")]
            for line in doc.read_text("utf8").splitlines()
            if line.startswith("|") and line.endswith("|")]
    need(len(rows) >= 3 and all(len(row) == 4 for row in rows), "说明表格式有误")
    term = query.strip().casefold()
    matches = [dict(zip(rows[0], row)) for row in rows[2:]
               if not term or term in " ".join(row).casefold()]
    return dict(index=action, document="docs/" + filename, matches=matches, count=len(matches))


def cli(argv):
    need(p.ROOT == ROOT and HERE.relative_to(ROOT).as_posix() ==
         ".agents/skills/smart-video-edit/scripts/workflow.py", "只能使用同一项目内的执行器与技能")
    if argv[:1] == ["mv"]:
        from components.mv import cli as mv_cli
        return mv_cli(argv[1:])
    if argv[:1]==["plan"] and ("--type=mv" in argv or
            any(argv[i:i+2]==["--type","mv"] for i in range(len(argv)))):
        from components.mv import cli as mv_cli
        args = list(argv)
        if "--type=mv" in args:args.remove("--type=mv")
        else:
            i = args.index("--type")
            del args[i:i+2]
        return mv_cli(args)
    if argv[:1] == ["shots"]:
        from components.shotlib import cli as shots_cli
        return shots_cli(argv[1:])
    if argv[:1] == ["drive"]:
        from components.drive_preset import cli as drive_cli
        return drive_cli(argv[1:])
    if argv[:1] == ["scene"]:
        from components.scene_preset import cli as scene_cli
        return scene_cli(argv[1:])
    if argv[:1] == ["plan"]:
        need(len(argv) > 1 and not argv[1].startswith("-"), "plan 后先给本机素材目录，再给片型等选项")
        return _run(argv[1:])

    from change import add_commands, change_cli
    ap = argparse.ArgumentParser(prog="director.cmd skill", allow_abbrev=False)
    sub = ap.add_subparsers(dest="action", required=True)
    add_commands(sub)
    for cmd, title in (("routes", "查任务路由与停止条件"), ("data", "查文件、字段与数据边界")):
        index = sub.add_parser(cmd, allow_abbrev=False, help=title)
        index.add_argument("query", nargs="?", default="", help="关键词；省略时列出全部")
    sub.add_parser("shots", help="检索本地镜头库、建立样片或参数镜头工程")
    sub.add_parser("scene", help="查询场景能力或建立多层联动标题工程")
    sub.add_parser("drive", help="按来源建数据图、跟踪、声音联动或变速工程")
    sub.add_parser("doctor", help="只读核验本机依赖和模板")
    sub.add_parser("plan", help="本机目录 + batch 选项，只规划")
    resume = sub.add_parser("resume", allow_abbrev=False, help="核对任务和素材后继续，默认不出片")
    resume.add_argument("ticket")
    action = resume.add_mutually_exclusive_group()
    action.add_argument("--preview", action="store_true")
    action.add_argument("--inspect", action="store_true", help="授权建档后核对所选范围的缓存与空间，不编码")
    scope = resume.add_mutually_exclusive_group()
    scope.add_argument("--project", type=p.ident, help="多任务中仅处理指定的已规划项目")
    scope.add_argument("--all-projects", action="store_true", help="只在明确要求整批时使用")
    resume.add_argument("--only", type=p.ident, help="仅渲染指定段，使用计划 sections 中的 ID")
    resume.add_argument("--clean", action="store_true", help="仅看去除新增包装的净版")
    resume.add_argument("--approved-sources", action="store_true")
    answer = sub.add_parser("answer", allow_abbrev=False, help="只记录本轮有歧义的选镜")
    answer.add_argument("ticket")
    answer.add_argument("project")
    answer.add_argument("--assign", action="append", required=True)
    loc = sub.add_parser("locate", allow_abbrev=False, help="核对本次实际试剪或差异片和帧号")
    loc.add_argument("project", type=p.ident)
    loc.add_argument("version", type=p.ident)
    loc.add_argument("--at", required=True)
    loc.add_argument("--clip", help="所看差异片一侧的 clip_ref，--at 为片内时间")
    a = ap.parse_args(argv)
    code = 0
    if a.action in ("routes", "data"):
        result = lookup(a.action, a.query)
    elif a.action in ("change", "preview-change"):
        result = change_cli(a)
        code = 2 if result.get("needs_clarification") else 0
    elif a.action == "doctor":
        result = doctor()
        code = 0 if result["ready"] else 2
    elif a.action == "locate":
        from delivery import verify
        from receipt import describe
        folder = project_folder(a.project)
        clock = None
        if a.clip is not None:
            import review
            clock = review.clip_clock(review._cut(folder, a.version), a.clip, a.at)
        result = describe(folder, a.version, clock["version_at"] if clock else a.at)
        if clock:
            result["clip_clock"] = clock
        result["sha256"] = verify(folder, a.version)["sha256"]
        result["project"] = a.project
    else:
        data = _read(a.ticket)
        if a.action == "answer":
            need(any(m["project"] == a.project and m["question"] for m in data["members"].values()),
                 "不是这份任务中的待答项目")
            return batch.decide([a.project, *[v for pick in a.assign for v in ("--assign", pick)]])
        need((a.preview or a.inspect) == a.approved_sources, "建档检查或试剪须有本次素材授权，默认只重读计划")
        return _run(data["options"], prior=data["members"], preview=a.preview, ticket=a.ticket,
                    project=a.project, only=a.only, clean=a.clean, inspect=a.inspect,
                    all_projects=a.all_projects)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return code


if __name__ == "__main__":
    try:
        sys.exit(cli(sys.argv[1:]))
    except (OSError, ValueError, KeyError, sp.SubprocessError) as exc:
        sys.exit("未执行完毕：" + str(exc))
