"""Style evidence and composition intent. No subject, title, absolute placement or timing preset."""
from collections import Counter, defaultdict
from functools import lru_cache
import re

from components import typefaces, type_pair
from pipeline import ROOT, digest, ident, need, read


def color(value):
    return isinstance(value,str) and bool(re.fullmatch("#[a-fA-F0-9]{6}",value))


@lru_cache(128)
def light(hex_rgb):
    rgb = [int(hex_rgb[i:i+2],16)/255 for i in (1,3,5)]
    return sum(k*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
               for k,v in zip((.2126,.7152,.0722),rgb))


def contrast(a,b):
    x,y = sorted([light(a),light(b)])
    return (y+.05)/(x+.05)


def study(snapshot):
    """Pool visible type roles by script. Collapse coincident shadow/ink pairs in paint order."""
    w,h,fps = snapshot["canvas"]
    groups = defaultdict(Counter)
    backdrops,marks = Counter(),Counter()
    orientation = Counter()
    for seg in snapshot["segments"]:
        visible = {}
        for l in seg["layers"]:
            if not l.get("enabled",True) or not l.get("intensity",1):continue
            if l["kind"]=="vector" and l.get("decor") and color(l.get("stroke")):
                if max(l["box"][2:])<=min(w,h)*.12:marks[l["stroke"]]+=1
            if l["kind"] not in ("column","reveal","type","end","metric") or not l.get("font"):continue
            if not l.get("text") or not l.get("size") or not color(l.get("color")):continue
            a,b = l.get("at",[0,seg["frames"]])
            face = l["font"]
            token = (l["text"],face,l["size"],a,b)
            prior = visible.get(token)
            if prior and max(abs(v-u) for u,v in zip(prior["box"],l["box"]))<=8:
                if contrast(prior["color"],l["color"])>=4.5:backdrops[prior["color"]]+=1
            visible[token] = l
        for (text,face,size,a,b),l in visible.items():
            weight = typefaces.weight_for(l)
            script = type_pair.script(text)
            share = (b-a)*min(12,len(text))
            groups[script][(face,weight,round(size/min(w,h),5),l["color"])]+=share
            orientation[l["kind"]=="column"]+=share
            finish = l.get("finish",{})
            if finish.get("edge"):backdrops[finish["edge"]]+=1
            if finish.get("accent"):marks[finish["accent"]]+=1
    need(groups,"该版没有可核验的排字图层，不从画面猜字体")
    voices = {}
    for script,counts in groups.items():
        faces = {}
        for (face,weight,scale,ink),_ in counts.most_common():
            if face not in faces:
                faces[face] = dict(font=face,weight=weight,scale=scale,ink=ink)
            if len(faces)>=3:break
        rows = sorted(faces.values(),key=lambda r:r["scale"])
        voices[script] = dict(support=rows[0],body=rows[len(rows)//2],display=rows[-1])
    return dict(voices=voices,vertical=round(orientation[True]/sum(orientation.values()),3),
                edge=backdrops.most_common()[0][0] if backdrops else None,
                accent=marks.most_common()[0][0] if marks else None)


def adapt(snapshot,*,support=None,mark=None):
    """An explicit role substitution or one licensed, named decoration. Never inherit position."""
    profile = study(snapshot)
    if support:
        need(support=="body","副字只可明确跟随正文")
        for family in profile["voices"].values():
            body,small = family["body"],family["support"]
            family["support"] = dict(body,scale=round(min(body["scale"]*.84,small["scale"]),5))
        profile["support_policy"]=support
    if mark:
        from components import vector
        motifs=[]
        for segment in snapshot["segments"]:
            for layer in segment["layers"]:
                if layer.get("name")!=mark or not layer.get("enabled",True):continue
                need(layer["kind"]=="vector" and layer.get("decor") and not layer.get("fill")
                     and color(layer.get("stroke")) and not layer.get("morph")
                     and max(layer["box"][2:])<=min(snapshot["canvas"][:2])*.12,
                     "标记须为小型、单色、描边装饰路径")
                spec={k:layer[k] for k in ("viewBox","d","stroke","width") if k in layer}
                vector.validate(spec)
                motifs.append(spec)
        need(motifs and all(m==motifs[0] for m in motifs),"找不到指定标记或同名路径不一致")
        profile.update(mark_name=mark,motif=motifs[0],accent=motifs[0]["stroke"])
    return profile


def reference(project,version,*,support=None,mark=None):
    """Only an explicitly named, complete local design can supply style evidence."""
    base = ROOT/"projects"/ident(project)/"versions"/ident(version)
    design,receipt,movie = (base/f for f in ("project.json","result.json","movie.mp4"))
    need(all(f.is_file() and f.resolve()==f for f in (design,receipt,movie)),"风格基线缺失或被重定向")
    r = read(receipt)
    need(r["version"]==version and r["variant"]=="design" and not r.get("only") and
         r.get("technical")=="decoded" and r.get("project_id",project)==project and
         r["sidecars"]["project.json"]==digest(design) and r["sha256"]==digest(movie),
         "风格基线须为完整、未改动的设计版")
    return dict(adapt(read(design),support=support,mark=mark),origin=dict(project=project,version=version,
                snapshot=r["sidecars"]["project.json"],movie=r["sha256"]))


def voice(profile,text,role):
    if not profile:return None
    row = profile["voices"].get(type_pair.script(text),{}).get(role)
    if row and not typefaces.missing(row["font"],text):return row
    return None


def intent(cue,profile,fps):
    """Interpret written breathing space; never infer a performed syllable time."""
    parts = cue["parts"]
    first = parts[0]
    call = (len(parts)==2 and not cue.get("script_runs") and not cue.get("focus")
            and len(first.strip("，、。！？,!?"))==1 and type_pair.script(first)=="han"
            and cue["at"][1]-cue["at"][0]>=fps*1.8)
    aside = len(cue["text"].strip())<=4 and cue["mood"]=="quiet"
    expressive = call or aside or cue.get("accent") or cue.get("focus")
    purpose = ("address" if call else "aside" if aside else "focus" if cue.get("focus")
               else "return" if cue.get("occurrence",1)>1 else "lift" if expressive else "narration")
    matching = bool(voice(profile,cue["text"],"body"))
    # A written space can be a breath inside a thought, not a second typographic voice.
    flow = (purpose=="narration" and not cue.get("closing") and len(parts)==2 and "anchor" not in cue and
            not cue.get("script_runs") and cue["mood"] in ("story","quiet") and
            cue.get("energy",1)<.52 and re.fullmatch(r"[\u3400-\u9fff]{2,6} [\u3400-\u9fff]{2,6}",cue["text"])
            and sum(map(len,parts))<=8)
    return dict(purpose=purpose,matched=matching,call=call,emphasis=bool(expressive),
                flow=bool(flow),
                upright=bool(matching and profile["vertical"]>.62),
                max_height=.55 if expressive else .48)


def lettering(profile,cue,parts,principal,size,base,vertical):
    """Preserve distinct voices and real weights, with a ceiling on display pressure."""
    intent = cue["intent"]
    display = intent["emphasis"] or cue.get("closing") and cue["mood"]=="quiet"
    result = []
    for i,part in enumerate(parts):
        role = ("display" if display else "body") if i==principal else "support"
        row = voice(profile,part,role)
        if not row:return None
        scale = min(.079,max(.042,row["scale"]))
        px = round(size*scale/base)
        if vertical and len(part)>4:px = min(px,round(size/base*.062))
        if role=="display" and intent["purpose"]=="aside":px=round(px*.94)
        result.append((row,px))
    return result


def finish(row,profile,ornament=False):
    fg = row["ink"]
    bg = profile.get("edge")
    if not bg or contrast(fg,bg)<5.5:bg = "#10141b" if light(fg)>.18 else "#ffffff"
    if contrast(fg,bg)<4.5:bg = "#000000" if light(fg)>.18 else "#ffffff"
    result = dict(ink=fg,edge=bg,accent=profile.get("accent") if ornament else None)
    if ornament and profile.get("motif"):result["motif"]=profile["motif"]
    return result


def mark_space(spec,size):
    if not spec.get("accent"):return 0
    return round(size*(.92 if spec.get("motif") else .7))


def surface(layers,signals,pair,duration,fps):
    """Evaluate keyline as a separate surface. Never rewrite measured picture contrast."""
    styles = [l["finish"] for l in layers]
    separation = min(contrast(s["ink"],s["edge"]) for s in styles)
    if separation<4.5 or pair["min_stroke_px"]<1.45:return None
    if pair["mixed"] and (duration<fps*1.25 or pair["min_stroke_px"]<1.65):return None
    result = {}
    for sid,raw in signals.items():
        if raw["texture"]>.26 or raw["movement"]>.48:return None
        def field_contrast(s):
            y = light(s["ink"])
            low,high = raw["luma"]
            return max((y+.05)/(high+.05),(low+.05)/(y+.05),1.)
        native = min(field_contrast(s) for s in styles)
        guard = native<5.5 or raw["texture"]>.055 or raw["movement"]>.045
        result[sid] = dict(raw,guard=guard,ink_contrast=round(native,2),edge_contrast=round(separation,2))
    return result


def judge(lines,canvas,profile=None):
    """These are review flags, not an aesthetic pass or an authorization to publish."""
    shown = [l for l in lines if l.get("status")=="placed"]
    risks = []
    for line in shown:
        intent = line.get("intent",{})
        layers = line["layers"]
        a,b = line["at"]
        def flag(tag):risks.append(dict(id=line["id"],at=a,reason=tag))
        if line["box"][3]>.60*canvas[1]:flag("字组占高过大")
        if intent.get("call") and len(set(line["motion"]["starts"]))<2:flag("短呼语未留停顿")
        if intent.get("matched") and not any("finish" in l for l in layers):flag("基线字族未落地")
        if line["motion"]["tight"]:flag("阅读余量不足")
        if line.get("phrase_pending"):flag("分句只有整句时码，需核对人声")
        centre = (line["box"][1]+line["box"][3]/2)/canvas[1]
        if not .29<=centre<=.71 and intent.get("purpose")=="aside":flag("弱语落在角落")
    n = len(shown)
    reinforced = sum(bool(l["reinforced"]) for l in shown)
    if n>=5 and reinforced/n>.65:risks.append(dict(reason="整段强化字重过多"))
    if n>=8 and max(Counter(l["motion"]["mode"] for l in shown).values())/n>.88:
        risks.append(dict(reason="入场节奏过于单一，复核段落转折"))
    forms = Counter(l["form"] for l in shown if "form" in l)
    if n>=12 and forms and max(forms.values())/n>.85 and len({l.get("role") for l in shown})>1:
        risks.append(dict(reason="跨段版式高度重复，核对主次与停顿是否有意保持"))
    return dict(status="review" if risks else "sample_required",risks=risks,shown=n,
                reinforced=reinforced,guarded=sum(any(s.get("guard") for s in l["signals"].values()) for l in shown),
                matched=sum(bool(l.get("directed")) for l in shown),
                address=sum(l.get("intent",{}).get("call",False) for l in shown),
                baseline=profile.get("origin") if profile else None)
