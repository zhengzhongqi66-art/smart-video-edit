"""Map song structure and approved vocal timings to the common visual engine."""
from components import visual_clock, visual_layout
from components.picture_field import Picture


def cue(line):
    role = line["role"]
    item = {k:line[k] for k in ("id","text","at","role","mood","energy","parts","onsets",
                               "focus","rest","script_runs","occurrence") if k in line}
    if "sync" in line:
        item.update(anchor=line["sync"][1],anchor_label="核准词组时码")
    elif len(line["parts"])==2 and not line.get("script_runs") and not line.get("focus"):
        item["phrase_pending"]=True
    item.update(prefix="mv",accent=role in ("chorus","peak"),reset=role in ("chorus","peak","bridge"),
                scale=.069 if role=="peak" else .062 if line["mood"] in ("tense","open") else .055)
    return item


def candidates(line,observed,canvas,avoid,palette):
    item = cue(line)
    options = visual_layout.candidates(item,observed,canvas,avoid,palette)
    line.update({k:item[k] for k in ("picture","candidates","rejected")})
    return options


def timing(line,choice,fps):
    item = cue(line)
    starts = visual_clock.timing(item,choice,fps)
    line["motion"] = item["motion"]
    return starts


def arrange(project,assets,lines,avoid,style):
    items = [cue(c) for c in lines]
    blocked = visual_layout.compose(project,assets,items,avoid,style)
    for line,item in zip(lines,items,strict=True):
        line.update({k:v for k,v in item.items() if k not in ("prefix","accent","reset","scale","anchor","anchor_label")})
    # Preserve the signed v1 project format and its historical receipts.
    for seg in project["segments"]:
        for layer in seg["layers"]:
            if "visual_phase" in layer:layer["mv_phase"] = layer.pop("visual_phase")
    return blocked
