"""Shot choreography compiled into native layers. No renderer, media or client dependency."""
from copy import deepcopy
from pathlib import Path

from pipeline import digest, need

SCORES = {
    "press": "印刷海报 · 分栏节拍、标题上揭、说明后落",
    "scope": "轨道仪表 · 环形引导、中心锁定、刻度读数",
    "folio": "画册展签 · 叠页错峰、作品优先、展签收尾",
    "sequence": "按角色组接 · 开篇海报、过程仪表、结尾画册",
}
PHASES = ("open", "step", "end")


def select(name):
    need(isinstance(name, str), "需要编排名")
    slots = name.split("/")
    if name in SCORES:
        label = SCORES[name]
    else:
        need(len(slots)==3 and all(s in SCORES and s!="sequence" for s in slots),
             "未注册的镜头编排，组合须为 开篇/过程/收尾 三个已登记的单项")
        label = " → ".join(SCORES[s].split(" · ")[0] for s in slots)
    return dict(name=name, label=label, compiler=digest(Path(__file__)))


def route(score, shot, frames, fps, index, count, clean=False):
    """Explain skipped shots during plan as well as in the materialized project."""
    name = score["name"]
    phase = shot.get("layout", "open" if not index else "end" if index == count-1 else "step")
    if clean or phase == "full" or shot.get("protect") or shot.get("locks"):
        return dict(applied=False, reason="保留完整画面或保护段")
    if any(shot.get(k) for k in ("avoid", "panel", "focus", "overlays")):
        return dict(applied=False, reason="保留坐标、避让区及手工图层")
    if frames < fps:
        return dict(applied=False, reason="不足一秒，沿用原布局")
    if name == "sequence":
        name = "press/scope/folio"
    if "/" in name:
        slots = dict(zip(PHASES, name.split("/"), strict=True))
        name = slots.get(phase, slots["step"])
    return dict(applied=True, name=name, picture_fixed=bool(shot.get("lock_picture")))


def _tone(bg, ink, amount):
    return "#" + "".join(f"{round((1-amount)*int(bg[k:k+2],16)+amount*int(ink[k:k+2],16)):02x}"
                        for k in (1, 3, 5))


def arrange(project, seg, item, index, kit):
    score = kit["staging"]
    need(score == select(score["name"]), "编排版本已变，重新规划")
    w, h, fps = project["canvas"]
    n = seg["frames"]
    state = route(score, item, n, fps, index, len(project["segments"]))
    if (not state["applied"] or seg.get("protect") or seg.get("locks")
            or seg.get("avoid") or "clean_layers" not in seg):
        return
    style, motion = kit["style"], kit["motion"]
    bg, fg = style["bg"], style["fg"]
    mode, fixed, tall = state["name"], state["picture_fixed"], h > w
    media, *graphics = deepcopy(seg["layers"])
    need(media["kind"] == "media" and all(l["kind"] in ("reveal", "end", "type", "metric", "chapter", "ruler")
                                         for l in graphics), "仅编排标准单画面镜头，不覆盖自定义图层")
    hero, = [l for l in graphics if l.get("name") in ("hero", "title_"+seg["id"])]
    detail = next((l for l in graphics if l.get("name") == "detail_"+seg["id"]), None)
    chapter = next((l for l in graphics if l["kind"] == "chapter"), None)
    layers = []
    # Normalized beats are bounded in seconds. Finish all copy by the first half
    # even when adapting a composition to a one-second shot.
    beat = min(n//2, round(fps * (motion["rise_s"] + .58)))
    def cue(t):
        return round(t * beat)

    def art(kind, box, start=0, **kw):
        layers.append(dict(kind=kind, box=box, at=[cue(start), n], **kw))

    def ink(layer, box, size, start, stop, *, align=0, effect="reveal", color=fg, curve="quick"):
        if not layer:
            return
        layer.pop("alternatives", None)
        layer.update(box=box, at=[cue(start), n], size=size, align=align, color=color,
                     kind=effect, weight=style["weight"], curve=motion.get("curve", curve),
                     rise=max(1, cue(stop)-cue(start)))
        layers.append(layer)

    def track(box, start):
        art("panel", box, start, skin="track", steps=1, index=1)

    def sheet(box, start, tone):
        art("panel", box, start, skin="sheet", color=_tone(bg, fg, tone),
            edge=_tone(bg, fg, tone+.11), rise=max(1, cue(.36)), curve="settle")

    def picture(box, start, offset):
        if not fixed:
            media.pop("enter", None)
            media.update(box=box, radius=style["radius"], enter=offset, curve="settle",
                         rise=max(1, cue(start)))
        layers.append(media)

    if mode == "press":
        # An editorial grid. The six lane entrances make a travelling downbeat.
        if tall:
            picture([44, 544, 992, 1310], .56, [0, 42])
            title = [46, 26, 988, 123] if fixed else [46, 118, 988, 236]
            sub = [50, 150, 976, 62] if fixed else [50, 370, 976, 96]
            left, row, cell = 48, 232 if fixed else 56, 166
        else:
            picture([874, 57, 975, 966], .62, [55, 0])
            span = 553 if fixed else 740
            title = [68, 344, span, 306]
            sub = [72, 662, span, 108]
            left, row, cell = 72, 244, span//6
            ink(chapter, [72, 79, 477, 58], 34, 0, .38, effect="chapter")
        for j in range(6):
            track([left+j*cell, row, cell-12, 8], .055*j)
        ink(hero, title, 130 if tall and fixed else 188, .12, .68)
        ink(detail, sub, 51 if tall else 60, .54, 1, color="accent", effect=motion["detail"])
        if not tall:
            art("ruler", [left, 945, span, 23], .52)
    elif mode == "scope":
        # The moving rings frame a fixed text cell, never a fictitious control.
        if tall:
            picture([46, 682, 988, 1176], .46, [0, 20])
            ring = [32, 38, 180, 180] if fixed else [241, 39, 598, 598]
            title = [238, 33, 788, 112] if fixed else [284, 212, 512, 164]
            sub = [238, 147, 788, 54] if fixed else [321, 380, 438, 69]
            rule = [248, 220, 762, 14] if fixed else [329, 483, 422, 18]
        else:
            picture([66, 164, 1096, 747], .54, [0, 30])
            x = 50 if fixed else 1235
            ring = [x, 227, 590, 590]
            title = [x+48, 385 if detail else 418, 494, 186]
            sub = [x+81, 577, 428, 73]
            rule = [x+87, 900, 416, 25]
            ink(chapter, [x+73, 71, 440, 54], 36, .08, .45, effect="chapter")
        art("orbit", ring)
        art("ruler", rule, .14)
        ink(hero, title, 98, .22, .8, align=.5, effect="type", curve="quick")
        ink(detail, sub, 46, .64, 1, align=.5, color="accent")
    else:
        # Offset physical pages settle in sequence. The picture clock always
        # starts at zero; only the furniture and legend arrive late.
        if tall:
            if fixed:
                title, sub = [66, 40, 946, 103], [66, 150, 946, 55]
                pages = [29, 26, 1000, 201]
            else:
                title, sub = [66, 1496, 946, 163], [70, 1697, 940, 85]
                pages = [32, 1440, 984, 379]
            panel = [65, 64, 950, 1302]
        else:
            panel = [82, 80, 1756, 669]
            if fixed:
                pages = [44, 261, 587, 536]
                title, sub = [75, 384, 524, 205], [78, 601, 518, 94]
            else:
                pages = [93, 762, 1694, 236]
                title, sub = [491, 803, 876, 150], [1387, 837, 365, 97]
        picture(panel, .55, [0, 24])
        x, y, pw, ph = pages
        for j in range(3):
            sheet([x+16*(2-j), y+10*(2-j), pw, ph], .09*j, (.21, .12, .035)[j])
        if not tall:
            badge = [78, 305, 455, 42] if fixed else [129, 842, 330, 48]
            ink(chapter, badge, 40, .28, .65, effect="chapter")
        ink(hero, title, 106, .36, .81, effect="end", align=.5, curve="settle")
        ink(detail, sub, 50, .66, 1, align=.5, color="accent")

    seg.update(bg=bg, layers=layers, staging=dict(state, settled_by_frame=beat))
