"""Shared typography search. Inputs describe intent, never production-specific sections."""
from collections import Counter
import re

import numpy as np

from components import visual_text as text, picture_field as field, type_pair, visual_clock, art_direction
from editclock import hits
from motion import copy_layout
from pipeline import ROOT, digest, key


def compiler():
    files = ("components/visual_layout.py","components/visual_text.py","components/visual_clock.py",
             "components/picture_field.py","components/type_pair.py","components/typefaces.py",
             "components/canvas.py","components/vertical.py","components/art_direction.py",
             "components/ink_paint.py","components/vector.py","src/motion.py","library/fonts.json")
    return key([digest(ROOT/name) for name in files])


def shape(line,palette,vertical,split,size,strong,width,mix,*,directed=False):
    parts = line["parts"] if split else [line["text"]]
    if vertical and any(not re.fullmatch(r"[\u3400-\u9fff ]{1,12}",part) for part in parts):
        return None
    intent = line.get("intent",{})
    if not split and ("\n" in parts[0] or "anchor" in line or intent.get("call")
                      or "focus" in line and len(line["parts"])>1):
        return None
    important = line.get("focus")
    punch = line.get("accent",False) or line["mood"] in ("open","tense")
    principal = next((i for i,s in enumerate(parts) if important and important in s),
                     len(parts)-1 if punch else 0)
    if intent.get("call") or directed and not important:principal = 0
    if directed:
        lettering = art_direction.lettering(palette["reference"],line,parts,principal,size,line["scale"],vertical)
        if not lettering:return None
    layers,measured = [],[]
    gap = round(size*.26)
    for i,part in enumerate(parts):
        lead = i==principal and (bool(important) or punch)
        if directed:
            row,px = lettering[i]
            face,weight = row["font"],row["weight"]
            metrics = type_pair.optics(face,weight,px,part)
        else:
            selection = type_pair.select(part,palette,lead,strong,mix,line["mood"]=="quiet",
                                         None if mix else type_pair.script(line["text"]))
            if not selection:return None
            face,weight = selection
            nominal = round(size*(1.17 if lead else .85 if important or punch else 1))
            px,metrics = type_pair.adapt(part,face,weight,nominal)
        if px<38:return None
        measured.append(metrics)
        layer = dict(name=f"{line.get('prefix','text')}_{line['id']}_{i}",font=face,weight=weight,text=part,size=px,rise=0)
        dims = text.measure(layer,width,vertical)
        if not dims or not vertical and not copy_layout(layer,*dims):return None
        if directed:
            ornament = vertical and intent["emphasis"] and i==principal
            layer["finish"] = art_direction.finish(row,palette["reference"],ornament)
            dims = dims[0],dims[1]+art_direction.mark_space(layer["finish"],px)
        layer["box"] = [0,0,*dims]
        layers.append(layer)
    pairing = type_pair.review(layers,measured,principal if important or punch or intent.get("call") else None)
    if not pairing:return None
    # A measured hanging indent distinguishes a reply from two equally weighted lines.
    inset = round(size*.68) if split and (punch or important or directed) else 0
    if vertical and split and directed:
        if intent["call"]:inset = round(size*1.5)
        elif intent["emphasis"] and principal==0:
            # Let a short echo begin near the end of the lead, not beside its ornament.
            first,reply = (l["box"][3] for l in layers[:2])
            inset = round(max(inset,min(first*.62,first-reply*.82)))
    row = sum(l["box"][2 if vertical else 3]+gap for l in layers)-gap
    span = max(l["box"][3 if vertical else 2]+(inset if i else 0) for i,l in enumerate(layers))
    return layers,((row,span) if vertical else (span,row)),gap,inset,pairing


def place(spec,x,y,align,vertical):
    layers,(w,h),gap,inset,pairing = spec
    result = []
    advance = 0
    if vertical and inset==-2:
        for layer in layers:
            p,q=layer["box"][2:]
            result.append(dict(layer,box=[x+(w-p)//2,y+advance,p,q],align=align))
            advance+=q+gap
        return result
    if inset<0:
        # Keep a short function word attached to its clause, even around a larger focal word.
        for l,top in zip(layers,pairing["tops"],strict=True):
            p,q = l["box"][2:]
            result.append(dict(l,box=[x+advance,y+top,p,q],align=align))
            advance += p+gap
        return result
    for i,l in enumerate(layers):
        p,q = l["box"][2:]
        indent = inset if i else 0
        if vertical:
            box = [x+w-advance-p,y+indent,p,q]
            advance += p+gap
        else:
            box = [x+round((w-p-indent)*align)+round(indent*(1-align)),y+advance,p,q]
            advance += q+gap
        result.append(dict(l,box=box,align=align))
    return result


def positions(rect,w,h,target):
    x,y,p,q = rect
    if w>p or h>q:return
    # High, low and optical-balance anchors; no baked coordinates or forced alternation.
    def axis(origin,room,length,aim):
        places = {origin+round((room-length)*f) for f in (0,.24,.5,.76,1)}
        places.add(max(origin,min(origin+room-length,round(aim-length/2))))
        return sorted(places)
    for a in axis(x,p,w,target[0]):
        for b in axis(y,q,h,target[1]):
            yield [a,b,w,h]


def inline(spec,size):
    layers,pair = spec[0],spec[-1]
    bases = [type_pair.baseline(l,m) for l,m in zip(layers,pair["optics"],strict=True)]
    tops = pair["tops"] = [max(bases)-value for value in bases]
    gap = max(3,round(size*.12))
    return layers,(sum(l["box"][2] for l in layers)+gap*(len(layers)-1),
                   max(l["box"][3]+t for l,t in zip(layers,tops,strict=True))),gap,-1,pair


def running_column(spec,size):
    """One reading axis, two independent entrances. Keep the measured pause between groups."""
    layers=spec[0]
    gap=round(size*.42)
    return layers,(max(l["box"][2] for l in layers),sum(l["box"][3] for l in layers)+gap),gap,-2,spec[-1]


def search(spec,safe,target,canvas,observed,avoid,breathing,strong,duration,rejected,*,busy=False,edge=False):
    """Apply the same hard constraints to every candidate, on the worst observed frame."""
    w,h,fps = canvas
    pairing = spec[-1]
    finished = all("finish" in l for l in spec[0])
    protection = None
    if edge and not finished and not strong:
        protection = [dict(l,finish=art_direction.finish({"ink":"#ffffff"},{})) for l in spec[0]]
    for box in positions(safe,*spec[1],target):
        x,y,p,q = box
        padded = [x-breathing,y-breathing,p+2*breathing,q+2*breathing]
        if any(hits(padded,r) for r in avoid):
            rejected["avoid"]+=1
            continue
        signals = {sid:s.read(box) for sid,_,s in observed}
        contrast = min(s["contrast"] for s in signals.values())
        clearance = min(s["clearance_px"] for s in signals.values())
        detail = max(s["texture"] for s in signals.values())
        move = max(s["movement"] for s in signals.values())
        risk = busy or contrast<7 or detail>.055 or move>.045
        assisted = protection is not None and risk and (contrast<4.5 or detail>.055 or move>.045)
        if finished or assisted:
            signals = art_direction.surface(spec[0] if finished else protection,signals,pairing,duration,fps)
            if not signals:
                rejected["unsafe_ink"]+=1
                continue
        elif contrast<4.5 or detail>.19 or move>.18:
            rejected["contrast" if contrast<4.5 else "texture"]+=1
            continue
        if risk and not (strong or finished or assisted):continue
        if not (finished or assisted) and pairing["mixed"] and (contrast<5.5 or move>.085 or detail>.095 or
                duration<fps*1.25 or pairing["min_stroke_px"]<1.65):
            rejected["pair_risk"]+=1
            continue
        u,v = (x+p/2)/w,(y+q/2)/h
        align = 0 if u<.39 else 1 if u>.61 else .5
        cost = (abs(u-target[0]/w)*1.18+abs(v-target[1]/h)*1.04
                +.92*max(0,1-clearance/breathing)
                +detail*3.8+move*3.2+1/contrast+(.23 if strong and not risk else 0))
        if finished:
            cost += .23*sum(s["guard"] for s in signals.values())/len(signals)
        elif assisted:
            cost += .12 if contrast<4.5 or move>.16 else .045
        elif strong and risk and edge:
            cost += .14
        yield box,signals,align,cost


def candidates(line,observed,canvas,avoid,palette):
    w,h,fps = canvas
    intent = line["intent"] = art_direction.intent(line,palette.get("reference"),fps)
    margin = round(min(w,h)*.064)
    safe = [margin,margin,w-2*margin,h-2*margin]
    for _,_,space in observed:safe = field.intersection(safe,space.rect)
    cx,cy = np.mean([s.centre for _,_,s in observed],axis=0)
    line["picture"] = [dict(shot=sid,frames=ids,centre=[round(z,3) for z in s.centre],
                           delta=round(s.motion,3),active=s.rect) for sid,ids,s in observed]
    target = [w*min(.75,max(.25,.5+(.5-cx)*1.42)),
              h*min(.82,max(.18,(.49 if line.get("accent",False) else .71)+(.5-cy)*.85))]
    if intent["upright"]:
        target = [w*(.90 if cx<.5 else .10),h*(.49+(.5-cy)*.35)]
    size = round(min(w,h)*line["scale"])
    accepted = {}
    rejected = Counter()
    style = palette["style"]
    # Always compete against a restrained same-family setting.
    policies = [(False,False),(True,False)]
    if len(line["parts"])>1 and (line.get("focus") or line.get("script_runs") or line["mood"] in ("open","tense")
                                 or len({type_pair.script(t) for t in line["parts"]})>1
                                 or line.get("accent",False)):
        policies += [(False,True),(True,True)]
    variants = [(strong,mix,False) for strong,mix in policies]
    if intent["matched"]:variants.insert(0,(False,False,True))
    for strong,mix,directed in variants:
        for vertical in (False,True):
            modes = [False,True] if len(line["parts"])>1 else [False]
            if not vertical and len(modes)>1 and "\n" not in line["text"]:modes.append("inline")
            if vertical and directed and len(line["parts"])==2 and "anchor" in line and not line.get("closing") and (
                intent["purpose"]=="narration" and line["energy"]<.52 and line["mood"] in ("story","quiet")
                and "\n" not in line["text"]):
                modes.append("flow")
            for split in modes:
                if mix and not split:continue
                for factor in (1,.84):
                    spec = shape(line,palette,vertical,split,round(size*factor),strong,min(safe[2],round(w*.72)),mix,
                                 directed=directed)
                    if spec and split=="inline":
                        spec = inline(spec,size)
                    if spec and split=="flow":
                        spec = running_column(spec,size)
                    if not spec or any(a>b for a,b in zip(spec[1],safe[2:])):
                        rejected["fit_or_glyph"]+=1
                        continue
                    if vertical and spec[1][1]>h*intent["max_height"]:
                        rejected["dominance"]+=1
                        continue
                    pairing = spec[-1]
                    for box,signals,align,cost in search(spec,safe,target,canvas,observed,avoid,
                            round(size*.72),strong,line["at"][1]-line["at"][0],rejected,
                            edge=not intent["matched"]):
                        x,y = box[:2]
                        form = ("inline" if split=="inline" else "column" if vertical else "line")
                        form += {2:"-pair",3:"-trio"}.get(len(spec[0]),"")
                        if split=="flow":
                            form="column-flow"
                            cost-=.34+.4*(.52-line["energy"])
                        emphasis = line.get("accent",False) or line["mood"]=="tense"
                        if intent["matched"]:
                            cost += (0 if directed else 2.6)+(.86 if intent["upright"]!=vertical else 0)
                            if intent["upright"]:
                                cost += 3.2*abs((y+box[3]/2)/h-.50)
                                cost += 1.15*int(.23<(x+box[2]/2)/w<.77)
                                if not .29<(y+box[3]/2)/h<.71:cost+=1.45
                            if len(line["parts"])>1 and not split and not intent["flow"]:cost+=.38
                        if intent["flow"] and not split:
                            cost -= .25+.55*(.52-line["energy"])
                        if intent["purpose"]=="aside":
                            cost += 3*abs((y+box[3]/2)/h-.52)
                        cost += (-.26 if pairing["mixed"] else 0)
                        cost += ((.22 if line.get("script_runs") and split!="inline" else 0)
                                +(1-factor)*1.3
                                +(.14 if vertical and (style=="modern" or h<w and not split) else 0)
                                +(.14 if not vertical and style=="ink" else 0)
                                +(.41 if split is True and not intent["call"] and min(map(len,line["parts"]))==1 else 0)
                                +(.08 if split=="inline" and not line.get("focus") else 0)
                                -(.22 if split and emphasis else .02 if split else 0))
                        tag = (form,align,pairing["mixed"],directed)
                        if tag not in accepted or cost<accepted[tag]["cost"]:
                            layers = place(spec,x,y,align,vertical)
                            if not directed and any("edge_contrast" in s for s in signals.values()):
                                for layer in layers:layer["finish"]=art_direction.finish({"ink":"#ffffff"},{})
                            accepted[tag] = dict(cost=round(cost,5),form=form,box=box,align=align,
                                pairing=pairing,directed=directed,signals=signals,layers=layers,reinforced=strong)
    # The public cue summary uses a single count for rejected backgrounds.
    bad = rejected.pop("contrast",0)+rejected.pop("texture",0)
    if bad:rejected["contrast_or_motion"] = bad
    line["rejected"] = dict(rejected)
    line["candidates"] = len(accepted)
    return sorted(accepted.values(),key=lambda v:v["cost"])


def direct(lines,options,fps):
    """Beam search: stabilize nearby phrases, reserve contrast for section changes and returns."""
    beam = [(0.,[],0)]
    for c in lines:
        pool = options.get(c["id"],[])
        if not pool:
            for _,path,_ in beam:path.append(None)
            continue
        next_beam = []
        for score,path,run in beam:
            last = path[-1] if path else None
            prev = lines[len(path)-1] if last else None
            for choice in pool:
                cost = score+choice["cost"]
                same = last and last["form"]==choice["form"]
                if last:
                    nearby = c["at"][0]-prev["at"][1]<fps
                    jump = abs(choice["align"]-last["align"])
                    cost += jump*(.31 if nearby else .11)
                    if c["role"]==prev["role"] and nearby:
                        cost += .12*int(not same)
                    if c["role"]==prev["role"] and choice["pairing"]["faces"]!=last["pairing"]["faces"]:
                        cost += .08
                    elif c.get("reset",False):
                        cost += .16*int(bool(same))
                    if same and run>=3 and not c.get("intent",{}).get("emphasis"):
                        cost += min(.36,.12*(run-2))
                    if c.get("occurrence",1)>1:
                        earlier = next((s for s,old in zip(reversed(path),reversed(lines[:len(path)]))
                                        if s and old["text"]==c["text"]),None)
                        if earlier:
                            cost += .42*abs(choice["align"]-earlier["align"])
                            if earlier["form"]==choice["form"]:cost -= .35
                next_beam.append((cost,path+[choice],run+1 if same else 1))
        beam = sorted(next_beam,key=lambda row:row[0])[:12]
    return beam[0][1]


def compose(project,assets,lines,avoid,style):
    fps = project["canvas"][2]
    options = {}
    for i,c in enumerate(lines):
        c["closing"] = i==len(lines)-1 or lines[i+1]["at"][0]-c["at"][1]>=fps*.75
    for line,probes in field.observations(project,assets,lines):
        options[line["id"]] = candidates(line,probes,project["canvas"],
                                          avoid.get("all",[])+avoid.get(line["id"],[]),style)
    choices = direct(lines,options,fps)
    offset = 0
    shots = []
    for seg in project["segments"]:
        shots.append((offset,seg))
        offset += seg["frames"]
    for line,choice in zip(lines,choices,strict=True):
        if not choice:
            line["status"] = "rest" if line.get("rest") else "blocked"
            continue
        visual_clock.timing(line,choice,fps)
        pair = choice["pairing"]
        pair["basis"] = ("沿用核准字族分工，按当前内容测量" if choice["directed"] else
                          "按文种分工，统一光学尺度" if pair["mixed"] and
                          len({type_pair.script(t) for t in line["parts"]})>1 else
                          "正文与重音分字族，字面和笔画通过" if pair["mixed"] else
                          "强干扰或对比受限，统一字族" if choice["reinforced"] else
                          "同族控制层级或保留整句")
        line.update(status="placed",**choice)
        for seg,layer in visual_clock.slices(line,choice,shots):
            seg["layers"].append(layer)
    return [c["id"] for c in lines if c["status"]=="blocked"]
