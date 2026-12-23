"""Editorial facets steer an open shortlist, never decide whether a font is eligible."""
import json
import re
from . import typefaces

NAMES = dict(title="标题",lyric="歌词",caption="字幕",body="正文",number="数字",credit="署名")
SYNONYMS = ({"手书","手写","书写感"},{"书法","毛笔","笔墨"},{"细字","纤细","轻字重","细体"},
            {"楷书","正楷","楷体"},{"回应","副句","副字"},{"冷静","克制","冷静感"},
            {"数字","数值","数据"},{"动感","速度","运动"},{"旁白","叙述","叙事"},
            {"情歌","抒情","温柔"},{"手记","日记","随笔"},{"题字","题签","题款"})


def catalogue():
    return json.loads((typefaces.LIB/"font-facets.json").read_bytes())


def attributes(face,table):
    spec=typefaces.catalogue()[face]
    row=table.get(face,{})
    lo,hi=spec["weights"]
    weight=["可变字重" if lo<hi else "固定字重"]
    for a,b,name in ((1,300,"轻字重"),(301,450,"常规字重"),(451,599,"中字重"),(600,1000,"粗字重")):
        if lo<=b and hi>=a:weight.append(name)
    # A new, uncurated face still participates; it need not wait for a single role assignment.
    return dict(shape=row.get("shape",[]),mood=row.get("mood",[]),uses=row.get("uses",[]),
                partners=row.get("partners",[]),roles=[NAMES[r] for r in spec["roles"]],
                weights=weight,notes=spec["style"].split(" · "))


def expand(term):
    return {term}.union(*(s for s in SYNONYMS if term in s))


def explain(row,facets,terms,role,lead,relation):
    # Do not confuse suggested partners with this face's own shape or weight.
    signals=set().union(*(v for k,v in facets.items() if k!="partners"))
    matched=[]; score=0.
    for term in terms:
        exact=term in signals
        nearby=bool(expand(term)&signals)
        if exact or nearby or any(len(term)>1 and term in x for x in signals):
            matched.append(term)
            score+=2. if exact else 1.5 if nearby else .8
    preferred=bool(role and NAMES[role] in signals)
    if preferred:score+=1.
    reasons=dict(matched=matched,unmatched=[t for t in terms if t not in matched],suggested_role=preferred)
    if lead:
        name,model=lead
        shared=sorted(set(model["shape"])&set(facets["shape"]))
        mood=sorted(set(model["mood"])&set(facets["mood"]))
        partner=sorted((set(model["partners"])&set(facets["shape"]))|
                       (set(facets["partners"])&set(model["shape"])))
        same=row["id"]==name
        if relation=="echo":
            score+=min(2.25,.75*len(shared))+min(1.,len(mood)*.5)+(1.25 if partner else 0.)
        else:
            score+=min(1.,len(mood)*.5)+(2. if partner else 0.)+(1. if not shared else 0.)
        if same:score-=1. if relation=="echo" else 3.
        reasons["pair"]=dict(lead=name,mode=relation,similar_shape=shared,similar_mood=mood,
                             complementary=partner,same_face=same)
    return dict(reasons,score=round(score,2))


def rank(rows,text,prefer,role,pair_with,relation):
    if not rows:return
    table=catalogue()
    terms=list(dict.fromkeys(t for s in (prefer or []) for t in re.split(r"[，,、\s]+",s) if t))
    if pair_with:
        typefaces.checked(pair_with)
    lead=(pair_with,attributes(pair_with,table)) if pair_with else None
    for row in rows:
        row["facets"]=facets=attributes(row["id"],table)
        row["affinity"]=explain(row,facets,terms,role,lead,relation)
        if terms or lead or role:
            from .type_pair import optics
            # Raster measurements for this text, size and weight; they are not style labels.
            metrics=optics(row["id"],row["weight"],row["size"],text)
            row["sample"]={k:metrics[k] for k in ("ink_height","density","stroke_px")}
    if terms or lead or role:
        rows.sort(key=lambda row:-row["affinity"]["score"])
