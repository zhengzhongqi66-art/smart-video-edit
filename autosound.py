"""Choose only explicitly labelled local audio for an approved, unrendered project.

This is a deterministic routing/preflight step, not music recognition or approval.
No candidate, approval, or playable signal means stop, never manufacture a track.
"""
from collections import Counter
from pathlib import Path
import re
import subprocess
import unicodedata

import inventory
import pipeline as p
import soundguard
import soundtrack as st
from revision import _install


# Token boundaries exclude remix/mastering/musical and loosely related filenames.
_ROLE = {
    "master": re.compile(r"(?:完整混音|成品混音|成片混音|master|mix|fullmix|finalmix)\d*"),
    "bed": re.compile(r"(?:配乐|背景音乐|bgm|music)\d*"),
}
_EXCLUDE = re.compile(r"未确认|待确认|仅分析|禁用|禁止使用|未授权|草稿|试听|临时|样例|示例|干声|人声|对白|音效|旁白|无配乐|无音乐|静音|"
                      r"(?:^|[\W_])(no|not|without|vocal|voice|dry|demo|test|temp|draft|sfx|silent|mute|pending|unapproved|rejected)(?:$|[\W_])")


def _role(file):
    labels = [unicodedata.normalize("NFKC", x).casefold() for x in (file.stem, file.parent.name)]
    tokens = [token for name in labels for token in re.split(r"[\W_]+", name)]
    roles = [k for k, rx in _ROLE.items() if any(rx.fullmatch(t) for t in tokens)]
    p.need(len(roles) <= 1, "文件名或父目录同时指向混音和配乐，请分开标明")
    if not roles or any(_EXCLUDE.search(label) for label in labels):
        return None
    return roles[0]


def _select(folder, directory, samples):
    root = inventory._root(directory).resolve()
    p.need(not folder.is_relative_to(root), "需要独立音频目录，不能扫描项目自身、工程集或其上级")
    if root.is_relative_to(folder):
        p.need(not set(part.casefold() for part in root.relative_to(folder).parts)
               & {"versions", "history", "cache", "exports", "review"}, "不能用历史成片或缓存作为独立音源")
    choices = {"master": [], "bed": []}
    ignored = Counter()
    for file, _ in inventory._walk(root, ignored):
        if file.suffix.lower() in p.AUDIO:
            mode = _role(file)
            if mode:
                choices[mode].append(file)
    p.need(not ignored["unreadable"], "有候选目录无法完整核实，未自动选取")
    mode = "master" if choices["master"] else "bed"
    p.need(choices[mode], "找不到明确的本批独立音源；请将文件或父目录标为完整混音/master/mix 或配乐/BGM/music")
    valid = []
    for file in choices[mode]:
        length = p.media_info(file)["audio"]
        if length and round(length*st.RATE) >= samples:
            valid.append(file)
    p.need(valid, "明确标注的音频过短或没有音轨，无法覆盖全片；不循环、不补音")
    p.need(len(valid) == 1, "有多条足长的同角色音频，不能按顺序、文件名或时长猜选")
    file = valid[0]
    p.need(file.resolve() == file and file.is_relative_to(root), "独立音源发生重定向")
    return mode, file, p.digest(file)


def _signal(mix, assets, samples, reference):
    """Decode the actual selected intervals, not a loud section outside the edit."""
    if "spec" in mix:
        clips = mix["spec"]["clips"]
    else:
        key = next(k for k, item in assets.items() if item["path"] == mix["src"])
        clips = [dict(src=key, track="original", begin=0, end=samples, sha256=assets[key]["sha256"],
                      source_sample=round(mix["start"]*st.RATE))]
    p.need(all(c["sha256"] != reference for c in clips), "不能使用分析用对标文件作为音源")
    # Avoid reopening a continuous music bed once for every visual cut.
    regions = []
    for c in sorted(clips, key=lambda x: (x["track"], x["begin"])):
        prev = regions[-1] if regions else None
        if (prev and prev["track"] == c["track"] and prev["src"] == c["src"]
                and prev["end"] == c["begin"]
                and prev["source_sample"] + prev["end"]-prev["begin"] == c["source_sample"]):
            prev["end"] = c["end"]
        else:
            regions.append(c.copy())
    sources = st._inputs(dict(clips=regions), assets)
    audible = set()
    for c in regions:
        with st._decoder(c, sources[c["src"]]) as block:
            for a in range(c["begin"], c["end"], st.RATE):
                if block(min(st.RATE, c["end"]-a)).any():
                    audible.add(c["track"])
    required = {c["track"] for c in regions} - {"sfx"}
    p.need(audible and required <= audible, "所选时间段没有有效声音或主轨全静音，不能当作可用音源")


def _check(folder, q, locks):
    report = soundguard.require(q)
    _, mix, assets, n = p.plan(folder, q, snapshot_locks=locks)
    tracks = report["tracks"]
    conf = q.get("conform", {})
    design = q.get("audio_design", {})
    if not mix:
        timing = conf.get("timing", {})
        silent = (q.get("silent") is True or conf.get("expects_audio") is False
                  or ("audio" in q and q["audio"] is None))
        p.need(silent and not design and not conf.get("expects_audio") and not timing.get("gaps")
               and not timing.get("sound"), "计划缺声音，不能自动改为无声交付")
        mode = "silent"
    else:
        p.need(not report["uncovered"], "存在未覆盖的声音区间，需独立完整混音")
        for name in ("music", "original"):
            lane = tracks.get(name)
            p.need(not lane or not (lane["gaps"] or lane["jumps"]), "配乐或原声存在缺口、换源或跳切")
        p.need(not ("original" in tracks and ("music" in tracks or "voice" in tracks)),
               "混合原声与旁白或配乐冲突，不盲叠")
        _signal(mix, assets, n*(st.RATE//q["canvas"][2]), conf.get("reference_sha256"))
        mode = design.get("mode", "existing")
    return dict(ready=True, applied=False, mode=mode, reasons=[], continuity=report,
                scope="仅核对本机轨道、时钟和非零信号；不判断音色、语义、权利或实际听感")


def _prepare(folder, audio_dir, approved, dry):
    # A project ID such as ref-01 is not a source role. Check its container and
    # reject redirects on the project itself, without treating its ID as media.
    path = Path(folder)
    p.need(path.name not in ("", ".", "..") and ":" not in path.name, "项目目录无效")
    folder = inventory._root(path.parent) / path.name
    p.need(not inventory._redirected(folder.lstat()) and folder.is_dir(), "项目目录不可重定向")
    folder = folder.resolve()
    project_file, lock_file = folder/"project.json", folder/"sources.lock.json"
    p.need(all(f.resolve() == f and f.is_file() for f in (project_file, lock_file)), "工作稿或素材锁缺失或重定向")
    q, locks = p.read(project_file), p.read(lock_file)
    if audio_dir is None:
        return _check(folder, q, locks)
    p.need(approved is True, "未明确确认本批独立音源可用，未读取候选目录")
    samples = sum(s["frames"] for s in q["segments"])*(st.RATE//q["canvas"][2])
    mode, file, sha = _select(folder, audio_dir, samples)
    existing = q.get("audio_design")
    if existing:
        key = existing["src"]
        p.need(existing["mode"] == mode and existing["approved_source_sha256"] == sha
               and p.local(folder, q["assets"][key]["path"]) == file,
               "计划已有已确认音源，候选或文件内容发生变化，不自动替换")
        return _check(folder, q, locks)
    p.need(not q.get("parent") and not (folder/"versions").exists(), "只允许修改未出片的新计划")
    p.need(not q.get("audio") and not any(c["track"] == "music" for s in q["segments"]
           for c in s.get("sound", [])), "已有整轨或已含配乐，不自动覆盖或叠加")
    p.need(sha not in locks.values(), "候选与项目现有素材同源，需要独立音源")
    if mode == "bed":
        p.need(dry is True, "未确认分段人声为无配乐的干声，不能叠加音乐")
        status = soundguard.coverage(q)
        p.need(not status["uncovered"], "人声计划有未覆盖的缺口，不能用音乐补齐")
    plan = q
    if "conform" in q and "timing" not in q["conform"]:
        plan = {**q, "conform": {**q["conform"], "timing": {}}}
    updated, bound, _ = soundguard.design(folder, plan, locks, file, mode, dry=(mode == "bed" and dry is True))
    p.need(updated["audio_design"]["approved_source_sha256"] == sha, "检查期间候选音频已改变")
    out = _check(folder, updated, bound)
    p.need(q == p.read(project_file) and locks == p.read(lock_file) and not (folder/"versions").exists()
           and p.digest(file) == sha, "工作稿、素材锁或音频已改变，不覆盖")
    backup = _install(folder, updated, bound, out)
    return dict(out, applied=True, backup=backup.as_posix())


def prepare(folder: Path, audio_dir: Path | None, *, approved: bool = False, dry: bool = False) -> dict:
    """Return a stop reason rather than silently switching sources or rendering a fallback."""
    try:
        return _prepare(folder, audio_dir, approved, dry)
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, subprocess.SubprocessError) as exc:
        return dict(ready=False, mode="blocked", applied=False, reasons=[str(exc) or type(exc).__name__])
