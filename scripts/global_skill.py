"""Bind a complete checkout to a per-user Codex skill. No package or network access."""
import argparse
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = "smart-video-edit"
SKILL = ".agents/skills/" + NAME


def payload(root):
    for rel in ("director.cmd", SKILL+"/SKILL.md", SKILL+"/scripts/workflow.py",
                "components/typefaces.py", "library/fonts.json", "docs/ROUTES.md"):
        if not (root/rel).is_file():
            raise ValueError("需要完整执行器，缺少 " + rel)
    if not any((root/name).is_file() for name in ("director.py","src/director.py")):
        raise ValueError("缺少 director.py")
    loc = root.as_posix()
    if any(c in loc for c in "\n\r`"):
        raise ValueError("不支持该安装路径")
    guide = f"""---
name: smart-video-edit
description: 在任意工作区使用已绑定的本机智能剪辑执行器，做视频剪辑、动态字幕、MV、包装、按版本试剪和修订。
---

# 智能剪辑包装 · 用户入口

执行器根目录固定为 `{loc}`，与当前对话目录无关。
先读取 `{loc}/{SKILL}/SKILL.md`，按其路由工作。使用 `{loc}/director.cmd` 的绝对路径；首次先用 skill doctor。文件缺失时停止并提示重新绑定，切勿在调用方项目中搜索同名脚本执行。
用户相对素材路径以原对话目录为基准，先转为绝对路径。工程、缓存和版本存放在已绑定仓库；若工作区限制写入，先请求相应权限。不得上传媒体、未经授权渲染或发布。
"""
    return {"SKILL.md":guide.encode("utf8"),
            "agents/openai.yaml":(root/SKILL/"agents/openai.yaml").read_bytes()}


def bind(root, parent, action):
    root = root.resolve()
    parent = parent.absolute()
    dest = parent/NAME
    if parent.resolve()!=parent or dest.resolve()!=dest or root.is_relative_to(dest):
        raise ValueError("拒绝重定向或自覆盖的技能路径")
    files = payload(root)
    if dest.exists():
        if not dest.is_dir() or (dest/"agents").resolve()!=dest/"agents":
            raise ValueError("同名路径冲突")
        if any(not (dest/k).is_file() or (dest/k).resolve()!=dest/k or
               (dest/k).read_bytes()!=v for k,v in files.items()):
            raise ValueError("已有同名技能来自其他目录或被修改；请先备份并核对，未覆盖")
        if action!="remove":
            return "already-bound"
        if ({p.name for p in dest.iterdir()}!={"SKILL.md","agents"} or
                {p.name for p in (dest/"agents").iterdir()}!={"openai.yaml"}):
            raise ValueError("技能目录有额外文件，保留原状")
        for k in files:
            (dest/k).unlink()
        (dest/"agents").rmdir()
        dest.rmdir()
        return "removed"
    if action=="remove":
        return "absent"
    if action=="check":
        raise ValueError("尚未绑定")
    dest.mkdir(parents=True)
    (dest/"agents").mkdir()
    for k in ("agents/openai.yaml","SKILL.md"):
        with (dest/k).open("xb") as out:
            out.write(files[k])
    return "installed"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["install","check","remove"])
    args=parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    if not home.is_absolute():
        raise ValueError("CODEX_HOME 必须为绝对路径")
    parent = home/"skills"
    print(bind(ROOT,parent,args.action),parent/NAME,"->",ROOT)


if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
