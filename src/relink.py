"""Reopen a frozen edit after source files moved. Never change a delivered version.

The scan and preflight are read-only. --apply restores the selected version as a
new working draft, replacing paths only when the full SHA-256 already matches.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import stat

import inventory
import pipeline as p
from revision import _install
from pipeline import need, ident, digest

DRAFT = ("sources.lock.json", "project.json")
BLOCKED = re.compile(r"待确认|未确认|待授权|未授权|禁止使用|草稿|(?:^|[ ._-])(?:drafts?|unconfirmed|unapproved)(?:$|[ ._-])", re.I)
MEDIA = p.motion.IMAGES | p.motion.VIDEO | p.AUDIO


def _regular(path):
    entry = path.lstat()
    return stat.S_ISREG(entry.st_mode) and not inventory._redirected(entry)


def _snapshot(folder, version):
    """No call to delivery.verify: the old asset locations/cache can be gone."""
    base = inventory._root(folder / "versions" / ident(version))
    need(_regular(base / "result.json"), "无可核验版本")
    result = p.read(base / "result.json")
    need(result["version"] == version and result.get("technical") == "decoded"
         and result.get("status", "success") in ("completed", "success"), "版本未完成或标识不符")
    names = {"project.json", "sources.lock.json", "timeline.json"}
    if (base / "captions.srt").exists():
        names.add("captions.srt")
    need(set(result.get("sidecars", {})) == names, "版本缺少冻结的工程或素材锁")
    for name, sha in {**result["sidecars"], "movie.mp4": result["sha256"]}.items():
        path = base / name
        need(_regular(path) and digest(path) == sha, f"冻结版 {name} 已改变，不能重连")
    project = p.read(base / "project.json")
    timeline = p.read(base / "timeline.json")
    locks = p.read(base / "sources.lock.json")
    need(all(item.get("project_id", folder.name) == folder.name for item in (project, timeline, result))
         and project["canvas"] == result["canvas"] and project.get("parent") == result.get("parent")
         and timeline["frames"] == result["frames"] and timeline["fps"] == project["canvas"][2],
         "冻结工程与版本回执不符")
    need(isinstance(locks, dict) and locks and locks.keys() == project["assets"].keys(),
         "素材锁缺失、无外部素材或 ID 已变化")
    reference = project.get("conform", {}).get("reference_sha256")
    for ref, asset in project["assets"].items():
        ident(ref)
        sha = locks[ref]
        need(isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha)
             and asset.get("sha256", sha) == sha, f"{ref} 素材锁与工程不符")
        need(sha != reference and asset.get("role") == "source" and asset.get("confirmed") is True
             and asset.get("allowed_in_final", True) is True and asset.get("use") != "analysis_only"
             and not asset.get("packaging_issue"), f"{ref} 对标、未确认或受限素材不可重连")
    for section in timeline["sections"]:
        for src in section["sources"]:
            need(locks.get(src["id"]) == src["sha256"], "时间轴与素材锁不一致")
    return project, locks, result


def _permitted(path):
    return not any(inventory.REFERENCE.search(s) or BLOCKED.search(s) or inventory.SECRET.search(s)
                   for s in path.parts)


def _index(root):
    """Reuse inventory's local filters and traversal; no need to decode unrelated media."""
    ignored = Counter()
    by_sha, by_name = defaultdict(list), defaultdict(set)
    for path, before in inventory._walk(root, ignored):
        if path.suffix.lower() not in MEDIA or not _permitted(path.relative_to(root)):
            ignored["excluded"] += 1
            continue
        sha = digest(path)
        need(inventory._identity(before) == inventory._identity(path.lstat()), "素材在清点期间变化")
        by_sha[sha].append(path)
        by_name[path.name.casefold()].add(sha)
    return by_sha, by_name, dict(ignored)


def _old_path(folder, raw, sha):
    """For a partial move, keep untouched sources only if still byte-identical."""
    try:
        path = folder / raw
        if not _permitted(path) or path.suffix.lower() not in MEDIA:
            return None
        path = inventory._root(path.parent) / path.name
        if _regular(path) and digest(path) == sha:
            return path
    except (OSError, ValueError):
        pass
    return None


def _draft(folder):
    prior = {}
    for name in DRAFT:
        path = folder / name
        try:
            need(_regular(path), "工作稿路径不允许重定向")
            prior[name] = path.read_bytes()
        except FileNotFoundError:
            prior[name] = None
    return prior


def _publish(folder, work, locks, prior, version):
    """Use the same two-file transaction and recovery history as revise."""
    need(prior == _draft(folder), "清点期间工作稿已改变，请重新预检")
    try:
        if all(json.loads(prior[name]) == body for name, body in zip(DRAFT, (locks, work))):
            return None
    except (TypeError, ValueError):
        pass  # A missing or broken working draft must not prevent snapshot recovery.
    audit = dict(action="relink", parent=version, missing_before=[k for k in DRAFT if prior[k] is None])
    return _install(folder, work, locks, audit).relative_to(folder).as_posix()


def relink(folder, version, root, *, apply=False):
    """Return a preview/receipt; unresolved IDs never result in a partial update."""
    need(type(apply) is bool, "必须明确指定是否应用")
    folder = inventory._root(folder)
    root = inventory._root(root)
    need(_permitted(root) and not folder.is_relative_to(root), "请选择独立的允许使用的本机素材目录")
    if root.is_relative_to(folder):
        need(root.relative_to(folder).parts[0].casefold() == "media", "项目内仅允许从 media 重新定位")
    project, locks, frozen = _snapshot(folder, version)
    prior = _draft(folder) if apply else None
    by_sha, by_name, ignored = _index(root)
    result = dict(project=folder.name, version=version, ready=False, applied=False, backup=None,
                  matches={}, missing=[], changed_names=[], ignored=ignored)
    for ref, item in project["assets"].items():
        old, sha = Path(item["path"]), locks[ref]
        name = old.name.casefold()
        if by_name.get(name, set()) - {sha}:
            result["changed_names"].append(ref)
        options = sorted(by_sha.get(sha, ()), key=lambda path: (
            path.name.casefold() != name, path.suffix.casefold() != old.suffix.casefold(),
            path.as_posix().casefold(), path.as_posix()))
        if options:
            candidate = options[0]
            need(inventory._root(candidate.parent) == candidate.parent and _regular(candidate)
                 and candidate.is_relative_to(root), "候选素材被重定向")
            item["path"] = candidate.as_posix()
            result["matches"][ref] = dict(status="matched", path=candidate.relative_to(root).as_posix(),
                                          sha256=sha, identical_copies=len(options))
        elif _old_path(folder, item["path"], sha):
            result["matches"][ref] = dict(status="retained", sha256=sha)
        else:
            result["missing"].append(ref)
    if result["missing"]:
        return result

    project["parent"] = version
    # Preflight with frozen locks, never the possibly stale locks in the current draft.
    rows, audio, _, frames = p.plan(folder, project, snapshot_locks=locks)
    result.update(ready=True, frames=frames, segments=len(rows), sound=bool(audio),
                  reused_video=[r["seg"]["id"] for r in rows if r["hit"]],
                  reused_audio=bool(audio and audio["hit"]))
    if apply:
        need(frozen == _snapshot(folder, version)[2], "重连期间冻结版本发生了变化")
        result["backup"] = _publish(folder, project, locks, prior, version)
        result["applied"] = result["backup"] is not None
    return result


def cli(argv):
    from director import project_folder
    parser = argparse.ArgumentParser(prog="director.cmd relink")
    parser.add_argument("project", type=ident)
    parser.add_argument("version", type=ident)
    parser.add_argument("root", type=Path)
    parser.add_argument("--apply", action="store_true", help="备份工作稿后应用重连；默认只读")
    args = parser.parse_args(argv)
    report = relink(project_folder(args.project), args.version, args.root, apply=args.apply)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ready"] else 2
