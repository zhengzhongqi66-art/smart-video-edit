"""One song clock for arrangement, authored vocal boundaries and ordered footage."""
from collections import Counter
import re
import unicodedata

from components import edit_rhythm, visual_text
from components.edit_rhythm import listen
from pipeline import need
from storyboard import cues

PARTS = ("verse","pre","chorus","bridge","peak","intro","interlude","outro")
MOODS = ("quiet","tense","open","story")


def parse(path,n,fps,options):
    rows = cues(path.parent,dict(srt=path.name))
    need(rows and path.suffix.lower()==".srt","需要有明确起止的歌词 SRT；不按字数猜演唱时码")
    by_id = {}
    end = 0
    for row in rows:
        a,b = (round(t*fps) for t in row["range"])
        text = row["quote"]
        need(end<=a<b<=n,"歌词时码重叠、越界或不足一帧："+row["id"])
        need(1<=len(text)<=100 and text.count("\n")<=1 and
             all(s.strip()==s and s.isprintable() and s for s in text.split("\n")),
             "歌词应为一至两行可见正文，不自动删改："+row["id"])
        by_id[row["id"]] = dict(id=row["id"],at=[a,b],text=text)
        end = b
    for field in ("section","mood","focus","sync","rest"):
        for item in getattr(options,field,[]):
            cid,_,value = item.partition(":")
            need(cid in by_id and field not in by_id[cid],"未找到歌词或重复指定："+item)
            line = by_id[cid]
            if field=="section":need(value in PARTS,"不支持的段落")
            if field=="mood":need(value in MOODS,"不支持的语气")
            if field=="focus":
                need(value and "\n" not in value and line["text"].count(value)==1,
                     "重点必须是本句中唯一的连续原文")
            if field=="sync":
                # Exact character boundary and absolute master time, never an estimated syllable.
                pos,seconds = value.split(":")
                index,frame = int(pos),round(float(seconds)*fps)
                need(0<index<len(line["text"]) and line["at"][0]<frame<line["at"][1] and
                     line["text"][:index].strip() and line["text"][index:].strip() and
                     ("\n" not in line["text"] or index==line["text"].index("\n")+1),
                     "词组落点越过本句或与原分行不符")
                value = [index,frame]
            if field=="rest":
                need(not value and not ("sync" in line or "focus" in line),"留白与指定强调或落点冲突")
                value = True
            line[field] = value
    return list(by_id.values())


def norm(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC",text).casefold() if ch.isalnum())


def phrase(line):
    return visual_text.parts(line,line["sync"][0] if "sync" in line else None)


def describe(lines,drive,pulses,fps):
    counts = Counter(norm(c["text"]) for c in lines)
    seen = Counter()
    anchor = None
    timeline = []
    last = 0
    for i,c in enumerate(lines):
        a,b = c["at"]
        if a>last:
            timeline.append(dict(at=[last,a],role="intro" if not i else
                                 ("interlude" if a-last>=fps*2 else "breath"),basis="无歌词时窗"))
        t = c["text"]
        tag = norm(t)
        seen[tag] += 1
        repeat = counts[tag] if tag else 1
        energy = round(float(drive[a:b].mean()),4)
        hits = [p for p in pulses if a<=p<b]
        anchor = c.get("section",anchor)
        if anchor:
            role,why = anchor,"人工分段"
        elif repeat>1 and energy>=.74 and seen[tag]>1:
            role,why = "peak","重复句回归且相对能量高"
        elif repeat>1:
            role,why = "chorus","重复句候选，不等于已识别副歌"
        elif i and a-last>fps*3 and energy<.38:
            role,why = "bridge","长间隔后低能量候选"
        elif i+1<len(lines) and counts[norm(lines[i+1]["text"])]>1 and energy>.48:
            role,why = "pre","重复句前蓄势候选"
        else:
            role,why = "verse","非重复叙述候选"
        mood = c.get("mood")
        basis = "人工语气"
        if not mood:
            if energy<.18 and (repeat>1 or i==0 or i==len(lines)-1 or a-last>fps):
                mood,basis = "quiet","低能量开合或轻声回扣"
            elif (len(t.strip("？?"))<=5 and energy<.5 and
                    (t.rstrip("？?").endswith(("吗","呢","么")) or t.endswith(("?","？")))):
                mood,basis = "quiet","短问且相对能量低"
            elif re.search(r"[？?！!]|别再|不要|为什么|\b(never|why|stop)\b",t,re.I):
                mood,basis = "tense","疑问、感叹或否定词"
            elif re.search(r"沉默|安静|轻轻|悄悄|无声|quiet|whisper",t,re.I):
                mood,basis = "quiet","轻声意象"
            elif role in ("chorus","peak") or energy>.73:
                mood,basis = "open","重复或动态抬升"
            else:
                mood,basis = "story","叙述"
        c.update(role=role,basis=why,mood=mood,mood_basis=basis,energy=energy,
                 onsets=hits,repeat=repeat,occurrence=seen[tag],parts=phrase(c))
        timeline.append(dict(id=c["id"],role=role,at=[a,b],basis=why))
        last = b
    if last<len(drive):
        timeline.append(dict(at=[last,len(drive)],role="outro",basis="无歌词时窗"))
    return timeline


def allocate(lengths,n,lines,pulses,drive,fps):
    windows = [c["at"] for c in lines]
    marks = [c["sync"][1] for c in lines if "sync" in c]
    cuts,events = edit_rhythm.allocate(lengths,n,windows,pulses,drive,fps,marks)
    return cuts,[dict(frame=e["frame"],onset=e["onset"],phrase=e["boundary"],word=e["mark"],
                      energy=e["energy"]) for e in events]
