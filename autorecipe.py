"""Conservative, local role-based selection for explicitly approved, non-reference batches.

No source is opened here. inventory.scan measures, this module proposes, and studio.intake
binds and rechecks selected content. A role is a filing hint, not a claim about a scene.
"""
import math
from pathlib import Path
import re
import unicodedata

from inventory import REFERENCE, UNAPPROVED, _root
from pipeline import ROOT, read
from references import SECRET
from storyboard import check_copy
from soundtrack import RATE


# Keep the role order editorial, never alphabetical. Optional beats are not invented.
_ROLES = {
    "intro": {
        "effect": "效果|成效|开场|开头|片头|亮点|预览|效果展示|效果预览|亮点展示|effect|effects|preview|open|intro|opening|hook|highlight|highlights|result|outcome",
        "pain": "痛点|问题|难点|需求|pain point|pain points|pain|problem|challenge",
        "demo": "功能演示|功能展示|功能介绍|功能|使用|演示|操作|实操|演示操作|操作演示|demo|demonstration|feature demo|feature|features|workflow|walkthrough",
        "work": "作品展示|作品|成品|样片|案例|对照|对比|前后对比|work|works|showcase|portfolio|example|examples|comparison|compare|before after|before and after|output",
    },
    "commerce": {
        "hook": "开头|开场|片头|钩子|痛点|问题|痛点开场|开场痛点|hook|open|opening|intro|pain|pain point|problem",
        "product": "商品图|主图|商品|产品图|产品|包装|包装图|实物|外观|product|product shot|product image|hero|main image|packshot|pack shot|packaging",
        "demo": "商品展示|产品展示|展示|使用|演示|试用|试穿|试吃|试喝|穿搭|开箱|操作|实拍|细节|product demo|product showcase|demo|showcase|show|display|action|use|usage|in use|unboxing|try on|tasting",
        "result": "使用效果|使用结果|试吃结果|展示结果|效果|结果|反应|反馈|感受|试吃反应|试穿效果|reaction|response|feedback|result|results|outcome|after",
        "cta": "催单|促单|下单|购买引导|收尾|片尾|结尾|cta|closing|outro|call to action",
    },
}
_OPTIONAL = {"pain", "cta"}
_LABEL = dict(effect="效果或开场", pain="痛点", demo="演示或使用", work="作品或对比",
              hook="开场或痛点", product="商品或主图", result="反应或结果", cta="催单或收尾")
_SCOPE = "仅按文件或分组的用途标签与本机测量编排，未核实画面、声音、商品和活动"
_COMMON = set("素材 可剪 原片 原始素材 素材库 可剪素材 正片 视频 图片 电商 带货 文件 源素材 视频素材 图片素材 raw source sources approved images video videos clips originals footage assets media commerce takes photos".split())
_ID = re.compile(r"^(?:sku|货号|商品编号|产品编号|商品id|产品id|product id|item id)\s*", re.I)
_UNSAFE = re.compile(r"待确认|未确认|未授权|未获授权|待授权|禁用|禁剪|待审|草稿|废片|禁止使用|仅分析|仅参考|(?:^| )(?:pending|unapproved|unconfirmed|unauthorized|not approved|do not use|draft|rejected|competitor|reference|benchmark)(?: |$)")


def _norm(value):
    value = unicodedata.normalize("NFKC", value)
    return re.sub(r"[\W_]+", " ", value.casefold()).strip()


def _product(value):
    return _ID.sub("", _norm(value)).replace(" ", "")


def _matcher(kind):
    # Consume multi-word roles before individual words ("product demo" != two roles).
    words = {word: role for role, names in _ROLES[kind].items() for word in names.split("|")}
    patterns = [r"(?<![a-z])" + word.replace(" ", " *") + r"(?![a-z])" if word.isascii() else word
                for word in sorted(words, key=len, reverse=True)]
    return re.compile("|".join(patterns)), {w.replace(" ", ""): r for w, r in words.items()}


def _excluded(asset, paths):
    if (not asset.get("usable") or asset.get("status") not in ("sampled", "decoded")
            or asset.get("issues") or asset.get("use") == "analysis_only" or asset.get("packaging_issue")
            or asset.get("allow") or asset.get("exclude") or asset.get("role", "source") != "source"
            or asset.get("allowed_in_final", True) is not True):
        return "源不可用、包装有疑点或未获选用"
    for name in paths:
        if not name or Path(name).anchor or ":" in name:
            return "不接受绝对路径或协议"
        for part in Path(name).parts:
            if (part.startswith((".", "~", "$")) or part in UNAPPROVED or SECRET.search(part)
                    or REFERENCE.search(part) or _UNSAFE.search(_norm(part))):
                return "参考或未确认路径（包括相同内容的别名）"


def _hints(paths, matcher, product):
    pattern, lookup = matcher
    roles = set()
    conflicts = False
    sku = _product(product) if product else None
    for name in paths:
        path = Path(name)
        # Folder labels survive arbitrary renames of the individual takes.
        for i, part in enumerate((*path.parts[:-1], path.stem)):
            norm = _norm(part)
            if sku and _product(norm) == sku:
                continue

            def capture(m):
                roles.add(lookup[m[0].replace(" ", "")])
                return " "

            other = " ".join(pattern.sub(capture, norm).split())
            if not product or not other:
                continue
            # A role-only batch relies on the one product explicitly assigned at intake.
            # Never silently reassign a different SKU, labelled group or product prefix.
            rest = re.sub(r" +(?:take|v|镜头|机位)?\s*\d+$", "", other)
            variants = (other, rest, re.sub(r"^\d+ +", "", other), re.sub(r"^\d+ +", "", rest))
            if any(_product(v) == sku for v in variants):
                continue
            group = i < len(path.parts) - 1
            labelled = other != norm
            generic = rest in _COMMON or re.fullmatch(
                r"(?:\d+|(?:take|shot|clip|img|vid|cam|mov|dsc|pxl|素材|机位|镜头|版本) *\d*)", rest)
            file_index = not group and len(sku) > 1 and re.fullmatch(r"[a-z]\d*", rest) and not re.fullmatch(r"[a-z]\d+", sku)
            explicit_id = _ID.match(other) or re.search(
                r"(?:^| )sku[ a-z0-9]|(?:商品|产品)[a-z](?: |$)|[a-z]款", norm)
            if explicit_id or (not generic and not file_index and (group or labelled)):
                conflicts = True
    return roles, conflicts


def _measure(asset, canvas):
    w, h, fps = canvas
    x, y = asset["dims"]
    video = asset["kind"] == "video"
    duration = asset["duration"] if video else 3.0
    if not duration or not math.isfinite(duration) or duration <= 0 or min(x, y) <= 0:
        raise ValueError("时间或画幅无效")
    frames = math.floor(duration * fps + .00001)
    if frames < 1:
        raise ValueError("不足一个时间轴帧")
    audio = asset.get("audio")
    if (asset.get("audio_tracks") and not audio) or len(asset.get("audio_tracks", [])) > 1:
        raise ValueError("原声时长不明或有多条候选音轨")
    if audio is not None and (not math.isfinite(audio) or audio <= 0 or abs(audio-duration) > 1/fps):
        raise ValueError("声画长度不一致，先核对完整音轨")
    # Same objective components as studio.pack, applied within a single role only.
    fit = min(x*h/(y*w), y*w/(x*h))
    pixels = min(1, x*y/(w*h))
    score = round(.65*fit + .25*pixels + .10*video, 8)
    return frames, score


def propose(root: Path, inventory: dict, kind: str, title: str, product: str | None = None,
            *, assign: dict | None = None, reuse: dict | None = None) -> dict:
    """The caller must check authorization for the batch before submitting this brief."""
    reasons, decisions = [], []
    blocked = dict(ready=False, brief=None, reasons=reasons, decisions=decisions)
    if kind not in _ROLES:
        reasons.append("自动编排只支持无对标介绍和电商，教学需另做操作策划")
    if not isinstance(title, str) or not title.strip() or len(title) > 100 or len(title.splitlines()) != 1:
        reasons.append("需要单行短标题")
    if inventory.get("schema") != "source-inventory/v1" or not isinstance(inventory.get("assets"), dict):
        reasons.append("需要本次本机扫描清单")
    if kind == "commerce":
        if (not isinstance(product, str) or not _product(product)
                or re.search(r"[,，、;；|/\\+&\r\n]", product)):
            reasons.append("电商必须明确指定唯一商品 ID")
    elif product is not None:
        reasons.append("商品 ID 只用于电商")
    if reuse is not None:
        if not reuse or assign:
            reasons.append("不能同时指派新镜头和复用原计划")
        assign = {role: item["src"] for role, item in reuse.items()}
    assign = {} if assign is None else assign
    if not isinstance(assign, dict) or any(not isinstance(v, str) or not v for v in assign.values()):
        reasons.append("请按用途 ID 指定本次清单中的单个素材 ID")
    elif kind in _ROLES:
        if not assign.keys() <= _ROLES[kind].keys():
            options = "、".join(f"{key}（{_LABEL[key]}）" for key in _ROLES[kind])
            reasons.append("未知用途。可选用途 ID：" + options)
        if len(set(assign.values())) != len(assign):
            reasons.append("同一素材不能重复指派给多个用途")
    if reasons:
        return blocked
    appointed = {ref: role for role, ref in assign.items()}
    binding = dict(id=product.strip(), facts={}) if product else None
    try:
        dirname = _norm(_root(root).name)
        if product and _ID.match(dirname) and _product(dirname) != _product(product):
            reasons.append("素材根目录的商品标识与指定商品不符")
            return blocked
        check_copy(dict(text=title), binding, "开场标题")
    except (ValueError, OSError) as exc:
        reasons.append(str(exc))
        return blocked
    canvas = read(ROOT / "templates" / (kind+".json"))["canvas"]
    fps = canvas[2]
    matcher = _matcher(kind)
    pools = {role: [] for role in _ROLES[kind]}
    unlabelled = []
    for ref, asset in sorted(inventory["assets"].items()):
        if asset["kind"] not in ("image", "video"):
            continue
        paths = [asset["path"], *asset.get("aliases", [])]
        reason = _excluded(asset, paths)
        if reason:
            decisions.append(dict(src=ref, status="excluded", reason=reason))
            continue
        roles, conflict = _hints(paths, matcher, product)
        declared = asset.get("product", asset.get("product_id"))
        if product and (conflict or declared is not None and _product(str(declared)) != _product(product)):
            reasons.append(f"{ref} 商品标识或分组不明确，确认同品或拆分目录")
            continue
        if ref in appointed:
            roles = {appointed[ref]}
        elif reuse is not None:
            decisions.append(dict(src=ref, status="excluded", reason="原计划未采用，不按新文件名增补镜头"))
            continue
        if len(roles) > 1:
            reasons.append(f"{ref} 同一素材有多个用途标签：{'、'.join(sorted(roles))}")
            continue
        role = next(iter(roles), None)
        try:
            frames, score = _measure(asset, canvas)
        except (ValueError, TypeError, KeyError) as exc:
            decisions.append(dict(src=ref, role=role, status="excluded", reason=str(exc)))
            continue
        if role is None:
            unlabelled.append(dict(src=ref, frames=frames, technical_score=score))
            decisions.append(dict(src=ref, status="excluded", reason="没有明确用途标签"))
            continue
        pools[role].append(dict(src=ref, frames=frames, technical_score=score))

    shots = []
    for role, pool in pools.items():
        manual = role in assign
        if manual and not any(item["src"] == assign[role] for item in pool):
            reasons.append(f"{role} 指派的素材不存在、不安全或不可用，不自动替换")
            decisions.append(dict(role=role, src=assign[role], manual=True, status="rejected"))
            continue
        if not pool:
            if role not in _OPTIONAL:
                reasons.append("缺少可用的" + _LABEL[role] + "镜头")
                decisions.append(dict(role=role, status="unclassified" if unlabelled else "missing",
                                      candidates=unlabelled))
            continue
        pool.sort(key=lambda entry: (assign.get(role) != entry["src"], -entry["technical_score"]))
        if not manual and len(pool) > 1 and pool[0]["technical_score"] == pool[1]["technical_score"]:
            reasons.append(f"{_LABEL[role]}多个候选技术同分，需指定选用哪个")
            decisions.append(dict(role=role, status="ambiguous", candidates=pool))
            continue
        winner = pool[0]
        src, frames = winner["src"], winner["frames"]
        seconds = frames/fps
        asset = inventory["assets"][src]
        evidence = "user" if manual else "metadata"
        why = "按本次明确指定的用途选镜，未推断内容或商品事实" if manual else _SCOPE
        if reuse is not None:
            evidence = reuse[role]["evidence"]
            manual = evidence == "user"
            why = "按同一素材的完整摘要重用选镜和源时间窗；未新增内容判断"
        decisions.append(dict(role=role, status="selected", manual=manual, reused=reuse is not None,
                              **winner, alternatives=pool[1:],
                              evidence=evidence, reason=why, range=[0, seconds]))
        shot = dict(id=role, src=src, range=[0, seconds], label=_LABEL[role], reason=why,
                    evidence=evidence, protect=bool(shots), lock_picture=True,
                    markers=[dict(label=_LABEL[role], source_s=0, source=evidence)])
        if asset.get("audio"):
            cue = dict(src=src, track="original", locked=False)
            samples = round(asset["audio"] * RATE)
            if samples < frames*(RATE//fps):
                cue["sample_at"] = [0, samples]
            shot["sound"] = [cue]
        shots.append(shot)
    selected = [inventory["assets"][s["src"]]["sha256"] for s in shots]
    if len(set(selected)) != len(selected):
        reasons.append("不能把相同内容素材重复指派给多个用途")
    if reasons:
        return blocked
    brief = dict(type=kind, title=title.strip(), shots=shots, canvas=canvas,
                 approved=[s["src"] for s in shots], audio="original" if any("sound" in s for s in shots) else "none")
    if binding:
        brief["product"] = binding
    return dict(ready=True, brief=brief, reasons=[], decisions=decisions)
