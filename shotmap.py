"""Local shot memory. Only identities, clocks, provenance and scope; never an approval."""
import re

from pipeline import ROOT, key, need, read, save


SCHEMA = "shot-map/v1"
HOME = ROOT / ".local" / "shot-maps"


def _inside(path):
    need(path.resolve() == path, "选镜记录路径发生重定向")
    return path


def _context(data):
    # A different recording, added clip, missing SRT or new SKU is a *different* question.
    # Aliases and file order are deliberately irrelevant. Audio is checked independently.
    return dict(schema=SCHEMA, kind=data["kind"], product_key=key(data["product"]),
                goal_key=key(data["title"]) if data["kind"] == "tutorial" else None,
                content_key=key(sorted(set(data["media"].values()))))


def _slot(data):
    scope = key([_context(data), data["root"], data["title"]])
    return _inside(HOME / "tasks" / (scope + ".json"))


def _anchor(slot, token):
    return dict(shot_map=token, binding=key([slot.stem, token]))


def _path(token):
    need(isinstance(token, str) and re.fullmatch("[a-f0-9]{32}", token), "选镜编号无效")
    return _inside(HOME / (token + ".json"))


def _automatic(data):
    return not (data.get("explicit_assignment") or data.get("fresh_shots") or data.get("reuse_shots"))


def lookup(data):
    """Automatically reuse within one task only. Moving to another task requires an explicit token."""
    token = data.get("reuse_shots")
    if not token and _automatic(data):
        slot = _slot(data)
        if slot.exists():
            anchor = read(slot)
            token = anchor["shot_map"]
            need(token and anchor == _anchor(slot, token), "选镜编号与任务绑定不符")
    if not token:
        return None
    path = _path(token)
    need(path.is_file(), "缺少指定选镜记录，不改用文件名猜测")
    frozen = read(path)
    need(key(frozen)[:32] == token, "选镜记录摘要不符，停止复用")
    need(all(frozen[k] == v for k, v in _context(data).items()),
         "选镜依据已变化：核对片型、商品、教学目标、视频及标记文件，不能沿用")
    return frozen


def _put(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        need(read(path) == record, "本次选镜与已保存的记录不符，保留旧选择")
    else:
        save(path, record)


def remember(data, index, brief, expected):
    rows = []
    for shot in brief["shots"]:
        item = index["assets"][shot["src"]]
        row = dict(role=shot["id"], sha256=item["sha256"], range=shot["range"],
                   evidence=shot["evidence"])
        if data["kind"] == "tutorial":
            marker, = shot["markers"]
            row.update(marker=marker["source"], marker_hash=marker["marker_sha256"],
                       declared_s=marker["declared_s"])
        rows.append(row)
    frozen = dict(_context(data), shots=rows, canvas=brief["canvas"])
    need(expected is None or frozen == expected, "选镜顺序、证据或源时间窗与原计划不一致，停止复用")
    token = key(frozen)[:32]
    _put(_path(token), frozen)
    if _automatic(data):
        slot = _slot(data)
        _put(slot, _anchor(slot, token))
    return token


def resolve(frozen, index):
    """Rebind against the current scan, without reading paths from a prior project."""
    assets = index["assets"]
    lookup = {a["sha256"]: mid for mid, a in assets.items()}
    roles = {}
    for shot in frozen["shots"]:
        mid = lookup.get(shot["sha256"])
        need(mid and mid == "m" + shot["sha256"][:16], "原计划的画面不在本次清单中")
        roles[shot["role"]] = dict(src=mid, evidence=shot["evidence"])
    if frozen["kind"] == "tutorial":
        row = frozen["shots"][0]
        if row["marker"] == "srt":
            mid = lookup.get(row["marker_hash"])
            need(mid and assets[mid]["kind"] == "srt", "缺少已核对的操作标记")
            return {"marker_hash": row["marker_hash"]}
        return {}
    return {"reuse": roles}
