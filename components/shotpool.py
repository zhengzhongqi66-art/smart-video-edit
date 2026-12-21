"""Content-addressed technical observations and deterministic source-time allocation."""
from collections import Counter, defaultdict
from itertools import combinations
import math
from pathlib import Path

from pipeline import ROOT, digest, ident, key, need, read, save


def private(*parts):
    p=ROOT/".local"/"shot-pools"
    for part in parts:
        p=p/ident(part)
    need(p.resolve()==p,"镜头库不能重定向")
    return p


def regular(path):
    need(path.resolve()==path and not path.is_symlink(),"镜头记录不能重定向")
    return path


class Measurements:
    """Never restore paths, authority, roles, user decisions or incomplete probes."""
    exclude={"path","aliases","confirmed","id","sha256","bytes"}

    def __init__(self,source,full):
        import cv2, numpy, PIL
        self.folder=private("measurements")
        need(not self.folder.is_relative_to(source),"技术缓存不能写入扫描目录")
        self.folder.mkdir(parents=True,exist_ok=True)
        self.version=[digest(ROOT/"src"/"inventory.py"),digest(ROOT/"src"/"references.py"),
                      cv2.__version__,numpy.__version__,PIL.__version__,full]

    def token(self,sha,kind,tools):
        versions=[]
        if kind in ("video","audio"):
            for name,path in sorted(tools.items()):
                info=Path(path).stat()
                versions.append([name,info.st_size,info.st_mtime_ns])
        return key([self.version,sha,kind,versions])

    def restore(self,token,item):
        path=regular(self.folder/(token+".json"))
        if not path.exists():
            return False
        try:
            data=read(path)
            body=data["body"]
            if (not isinstance(body,dict) or self.exclude.intersection(body)
                    or data["checksum"]!=key([token,body]) or body["issues"]):
                return False
            item.update(body)
            return True
        except (KeyError,TypeError,ValueError):
            return False

    def store(self,token,item):
        body={k:v for k,v in item.items() if k not in self.exclude}
        save(regular(self.folder/(token+".json")),dict(body=body,checksum=key([token,body])))


def subtract(span,excluded):
    left,end=span
    for start,stop in sorted(excluded):
        if start>=end:
            break
        if start>left:
            yield left,start
        left=max(left,stop)
    if left<end:
        yield left,end


def shots(item,bans):
    """No candidate crosses a detected cut or unsampled gap."""
    covered=[]
    for a,b in sorted(item["decode_ranges"]):
        if covered and a<=covered[-1][1]:
            covered[-1][1]=max(b,covered[-1][1])
        else:
            covered.append([a,b])
    for a,b in covered:
        bounds=[a,*sorted(set(x for x in item["cuts"] if a<x<b)),b]
        for pair in zip(bounds,bounds[1:]):
            yield from subtract(pair,bans)


def candidates(pool,role,frames,fps):
    # Each candidate uses the source clock; output duration is always integral frames.
    result={}
    for mid,item in pool["assets"].items():
        if item["kind"]!="video" or not item["usable"]:
            continue
        sha=item["sha256"]
        marks=pool["marks"].get(sha,[])
        bans=[m["span"] for m in marks if m["role"]=="!"]
        for m in marks:
            if m["role"]!=role or m["whole"]!=(frames is None):
                continue
            l,r=m["span"]
            if frames is None:
                if list(subtract((l,r),bans))!=[(l,r)]:
                    continue
                count=round((r-l)*fps)
                if abs(count/fps-(r-l))>1e-6 or count<1:
                    continue
                result[mid,l,count]=dict(src=mid,sha=sha,start=l,frames=count,whole=True)
                continue
            protected=[v["span"] for v in marks if v["whole"]]
            for a,b in shots(item,bans+protected):
                a,b=max(l,a),min(r,b)
                length=frames/fps
                if b-a+1e-9<length:
                    continue
                count=math.floor((b-a+1e-9)/length)
                need(count<=20000,"单区间候选过多，请缩小范围")
                for start in [*(a+j*length for j in range(count)),b-length]:
                    start=max(a,round(start,9))
                    result[mid,start,frames]=dict(src=mid,sha=sha,start=start,frames=frames,whole=False)
            need(len(result)<=30000,"候选过多，请缩小角色范围")
    for row in result.values():
        start = row["start"]
        end = start + row["frames"]/fps
        families = {m["family"] for m in pool["marks"][row["sha"]]
                    if m.get("family") and m["span"][0] <= start+1e-8 and end <= m["span"][1]+1e-8}
        need(len(families)<=1,"同一源区间的镜头组标注冲突")
        if families:
            row["family"] = families.pop()
    return list(result.values())


def overlap(a,b,fps):
    if a["sha"]!=b["sha"]:
        return 0
    end=min(x["start"]+x["frames"]/fps for x in (a,b))
    return round(max(0,end-max(a["start"],b["start"])),8)


def visual_track(rows,fps):
    from .sequence_guard import Span,Track
    need(48000%fps==0,"镜头时基不支持")
    spans=[]
    for row in rows:
        start=round(row["start"]*48000)
        spans.append(Span(row["sha"],start,start+row["frames"]*(48000//fps),
                          row.get("role","video"),row.get("family",row["sha"]+":"+str(start))))
    return Track(spans)


def metrics(versions,fps):
    def seconds(v):
        return sum(x["frames"] for x in v)/fps
    tracks=[visual_track(v,fps) for v in versions]
    ratios=[a.overlap_shorter(b) for a,b in combinations(tracks,2)]
    return dict(pair_count=len(ratios),mean_overlap=round(sum(ratios)/len(ratios),6) if ratios else None,
                max_overlap=round(max(ratios),6) if ratios else None,
                unique_windows=len({(x["sha"],x["start"],x["frames"]) for v in versions for x in v}),
                distinct_edits=len({key(v) for v in versions}),
                seconds=[round(seconds(v),6) for v in versions])


def allocate(pool,pattern,count,prior=(),seed=0):
    """Most constrained slots first. Balance accumulated overlap across all cuts."""
    fps=pattern["canvas"][2]
    slots=pattern["slots"]
    need(1<=count<=100 and 1<=len(slots)<=200,"版本或镜头数量越界")
    choices={}
    for role,n in slots:
        if (role,n) not in choices:
            options=candidates(pool,role,n,fps)
            need(options,f"{role} 没有足够长的已标注镜头，检查禁用区间、采样覆盖或完整段帧界")
            choices[role,n]=options
    order=sorted(range(len(slots)),key=lambda i:len(choices[tuple(slots[i])]))
    used=defaultdict(list)
    freq=Counter()
    for previous in prior:
        for row in previous:
            used[row["sha"]].append(row)
            freq[row["sha"]]+=1
    versions=[]
    for version in range(count):
        assigned={}
        attempts=0
        def place(step):
            nonlocal attempts
            if step==len(slots):
                return True
            idx=order[step]
            role,frames=slots[idx]
            def rank(x):
                history=used[x["sha"]]
                shared=sum(overlap(x,y,fps) for y in history)
                # Rotating ties avoids returning the same sequence on every pass.
                return (round(shared*fps/x["frames"],6),freq[x["sha"]],
                        sum(y["sha"]==x["sha"] for y in assigned.values()),
                        key([version+seed*count,idx,x["sha"],x["start"]]))
            for x in sorted(choices[role,frames],key=rank):
                attempts+=1
                need(attempts<=100000,"组合搜索达到上限，请缩小范围或补充素材")
                if any(overlap(x,y,fps)>0 or (x.get("family") and x["family"]==y.get("family"))
                       for y in assigned.values()):
                    continue
                assigned[idx]=dict(x,role=role)
                if place(step+1):
                    return True
                del assigned[idx]
            return False
        need(place(0),f"第 {version+1} 版无法避免单版重叠，停止分配，不截断演绎")
        version_rows=[assigned[i] for i in range(len(slots))]
        versions.append(version_rows)
        for row in version_rows:
            used[row["sha"]].append(row)
            freq[row["sha"]]+=1
    return versions
