"""Frame budgets and continuous, shot-local slices of a single visual event."""
from components import visual_text as text
from pipeline import need


def timing(line,choice,fps):
    """Distribute entrances inside the reading budget; only honor explicit time anchors."""
    a,b = line["at"]
    layers = choice["layers"]
    count = len(layers)
    busy = max(s["movement"] for s in choice["signals"].values())>.05
    held = line.get("read_frames") or text.reading_frames([l["text"] for l in layers],fps)
    room = max(0,b-a-held)
    if "entrance" in line:
        # A bounded entrance can be supplied by any caller (including a hard cut).
        budget = min(room,line["entrance"])
        delay = min(round(budget*.37),line.get("first_window",b-a)-1) if count>1 and not line.get("together") else 0
        starts = [a]+[a+delay]*(count-1)
        attack = budget-delay
        basis = "按阅读余量分组" if budget else "直切 · 变化大或阅读余量少"
        if budget and line.get("together"):basis = "同行文字同时入场"
        effect = ("fade" if choice["layers"][0]["kind"]=="column" else "wipe") if attack else "cut"
        return record(line,starts,attack,0,effect,basis,held)
    if "anchor" in line:
        need(count==2 and a<line["anchor"]<b,"指定分句必须保留两个独立入场的词组")
        starts = [a,line["anchor"]]
        basis = line.get("anchor_label","核准分组时码")
    elif line.get("script_runs"):
        starts,basis = [a]*count,"同句异文种同时入场"
    elif line.get("phrase_pending") and count==2:
        budgets=[text.reading_frames([l["text"]],fps) for l in layers]
        free=max(0,b-a-sum(budgets))
        goal=min(b-1,a+budgets[0]+free//2)
        peaks=[p for p in line["onsets"] if a+budgets[0]<=p<=b-budgets[1] and abs(p-goal)<=fps*.2]
        starts=[a,min(peaks,key=lambda p:abs(p-goal)) if peaks else goal]
        basis="分句预排，待核对人声（非演唱时码）"
    elif line.get("intent",{}).get("call") and count==2:
        delay = min(round(fps*(.86-.48*line["energy"])),round(room*.65))
        starts,basis = [a,a+delay],"短呼语独立出现，按阅读余量留白（非演唱时码）"
    else:
        spacing = min(round(fps*(.46-.27*line["energy"])),room//2)
        starts = [a]
        basis = "整句"
        for i in range(1,count):
            goal = a+round(i*spacing/(count-1))
            peaks = [p for p in line["onsets"] if starts[-1]<p<=a+room//2 and abs(p-goal)<=fps*.11]
            chosen = min(peaks,key=lambda p:abs(p-goal)) if peaks else max(starts[-1],goal)
            starts.append(chosen)
            if peaks:basis = "近邻瞬态"
            elif basis=="整句":basis = "按阅读余量分组"
    anchored = "anchor" in line or line.get("phrase_pending") and count==2
    sustain = text.reading_frames([layers[-1]["text"]],fps) if anchored else held
    budget = max(0,b-starts[-1]-sustain)
    attack = min(budget*2//3,round(fps*(.38-.26*line["energy"])))
    if busy or line["mood"]=="tense":attack = min(attack,round(fps*.1))
    finished = "finish" in layers[0]
    if finished and line["mood"]!="tense":
        attack = min(budget*2//3,round(fps*(.28 if busy else .56-.24*line["energy"])))
    if anchored:
        attack=min(attack,round(fps*.21),max(0,starts[1]-a-1))
    tail = min(budget-attack,round(fps*(.23 if line["mood"]=="quiet" else .11)))
    effect = ("cut" if attack<2 else "wipe" if line["mood"] in ("open","tense")
              and not busy else "fade")
    if effect=="cut":attack=0
    if finished and attack>=3:
        if line["mood"]=="quiet" or line.get("closing") or line.get("intent",{}).get("call"):
            effect="fade"
        elif line["mood"]=="tense" or line["energy"]>.85 and not busy:effect="wipe"
        else:effect="unfold"
    return record(line,starts,attack,tail,effect,basis,sustain)


def record(line,starts,attack,tail,effect,basis,sustain):
    b = line["at"][1]
    line["motion"] = dict(starts=starts,attack=attack,release=tail,mode=effect,basis=basis,
                         hold=b-starts[-1]-attack-tail,requested_hold=sustain,
                         tight=b-starts[-1]<sustain)
    return starts



def slices(line,choice,shots):
    """Keep geometry and phase; only contrast may change at a shot boundary."""
    m = line["motion"]
    end = line["at"][1]
    for offset,seg in shots:
        for layer,start in zip(choice["layers"],m["starts"],strict=True):
            left,right = max(start,offset),min(end,offset+seg["frames"])
            if left>=right:continue
            phase = dict(offset=left-start,duration=end-start,attack=m["attack"],release=m["release"],mode=m["mode"])
            color = layer.get("finish",{}).get("ink",choice["signals"][seg["id"]]["color"])
            yield seg,dict(layer,at=[left-offset,right-offset],visual_phase=phase,color=color)


def validate(phase,frames):
    fields = {"offset","duration","attack","release"}
    need(type(phase) is dict and set(phase)==fields|{"mode"} and
         all(type(phase[k]) is int and phase[k]>=0 for k in fields) and
         phase["offset"]+frames<=phase["duration"] and
         phase["attack"]+phase["release"]<phase["duration"] and
         phase["mode"] in ("wipe","fade","cut","unfold") and
         (phase["mode"]=="cut")==(phase["attack"]==0),"文字动效时钟越界或类型不符")


def check(project):
    """Reassemble linked scopes before rendering, even for a single-shot preview."""
    shots = project["segments"]
    active = {}
    for index,seg in enumerate(shots):
        scope = seg.get("layer_policy",{}).get("scope",{})
        chain = scope.get("carry")
        rows = [l for l in seg["layers"] if "visual_phase" in l]
        for row in rows:
            a,b = row["at"]
            need(row["kind"] in ("reveal","column") and
                 "font" in row and 0<=a<b<=seg["frames"],"续显只支持已排版的文字")
            validate(row["visual_phase"],b-a)
        if not chain:
            need(all(l["visual_phase"]["offset"]==0 and
                     l["visual_phase"]["duration"]==l["at"][1]-l["at"][0] for l in rows),
                 "未指定续显，不可借用其他镜头的时窗")
            continue
        need(len(chain)>=2 and seg["id"] in chain,"续显缺少相邻段")
        j = chain.index(seg["id"])
        if not j:
            group = shots[index:index+len(chain)]
            need([s["id"] for s in group]==chain and all(
                s.get("layer_policy",{}).get("scope",{}).get("carry")==chain for s in group),
                "续显镜头顺序或授权已变")
            active[seg["id"]] = {}
        need(chain[0] in active,"续显首段缺失")
        clocks = active[chain[0]]
        a,b = scope["at"]
        need((not j or a==0) and (j==len(chain)-1 or b==seg["frames"]) and
             len(rows)==len(seg["layer_policy"]["effects"]) and (not j or len(rows)==len(clocks)),
             "续显文字或时窗不连续")
        for row in rows:
            start,end = row["at"]
            phase = row["visual_phase"]
            style = {k:v for k,v in row.items() if k not in ("at","color","visual_phase")}
            signature = (style,{k:v for k,v in phase.items() if k!="offset"})
            expected = clocks.get(row["name"]) if j else (signature,0)
            elapsed = phase["offset"]+end-start
            need(expected==(signature,phase["offset"]) and (not j or start==0) and
                 end==b and (j<len(chain)-1 or elapsed==phase["duration"]),
                 "续显文字、版式或动效相位不连续")
            clocks[row["name"]] = (signature,elapsed)
