"""Batch diversity on source clocks, independent of output packaging and filenames."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from functools import lru_cache
import cv2
import numpy as np
from pipeline import need, digest, key, read, save


def signature(frame):
    """63 low AC sign bits. Skip uninformative flat patches."""
    gray = cv2.resize(frame, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    if gray.std() < 8:
        return None
    ac = cv2.dct(gray)[:8, :8].ravel()[1:]
    return int.from_bytes(np.packbits(ac > np.median(ac)).tobytes(), "big")


def observe(path, windows, cache):
    """Native half-open frame ranges, CFR only. One sequential decode per source."""
    sha = digest(path)
    need(all(0 <= a < b for a, b in windows) and windows, "空或越界的镜头")
    token = key([1, cv2.__version__, sha, windows])
    dst = cache / (token + ".json")
    need(dst.resolve() == dst, "视觉缓存不能重定向")
    if dst.exists():
        try:
            obj = read(dst)
            if isinstance(obj,dict) and obj.get("checksum") == key([token, obj.get("rows")]) and "rows" in obj:
                return obj["rows"]
        except ValueError:
            pass  # Interrupted or corrupt observations never stand in for decoding.
    wanted = [[a + (b-a)*(2*j+1)//10 for j in range(5)] for a,b in windows]
    frames = {f for row in wanted for f in row}
    data = {}
    cap = cv2.VideoCapture(str(path))
    try:
        for f in range(max(frames)+1):
            need(cap.grab(), "视觉窗口超出可解码帧")
            if f not in frames:
                continue
            ok, im = cap.retrieve()
            need(ok, "视觉抽样失败")
            g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            h,w = g.shape
            center = g[h//10:h-h//10,w//10:w-w//10]
            data[f] = [signature(v) for patch in (g, center) for v in (patch, cv2.flip(patch, 1))]
    finally:
        cap.release()
    rows = [[data[f] for f in row] for row in wanted]
    need(digest(path) == sha, "分析中素材发生变化")
    cache.mkdir(parents=True, exist_ok=True)
    save(dst, dict(rows=rows, checksum=key([token, rows])))
    return rows


def visual_match(left, right, distance=9):
    """Require a consistent transform over at least four of five samples."""
    need(len(left) == len(right) == 5, "需要五个时序样本")
    for reverse in (False, True):
        seq = right[::-1] if reverse else right
        for flip in (0, 1):
            for i, j in ((0,0), (2,2), (2,0), (0,2)):
                hits = sum(a[i] is not None and b[j+flip] is not None
                           and (a[i] ^ b[j+flip]).bit_count() <= distance
                           for a,b in zip(left, seq))
                if hits >= 4:
                    return dict(reverse=reverse, mirror=bool(flip), hits=hits)
    return None


@dataclass(frozen=True)
class Span:
    sha: str
    start: int
    stop: int
    role: str
    family: str

    def __post_init__(self):
        need(bool(self.sha and self.family and self.role) and
             type(self.start) == type(self.stop) == int and 0 <= self.start < self.stop,
             "素材或时钟无效")


def merge(rows):
    result = []
    for a,b in sorted(rows):
        if not result or a > result[-1][1]:
            result.append((a,b))
        else:
            result[-1] = (result[-1][0], max(result[-1][1],b))
    return result


class Track:
    """Rows in program order. One tick rate for both edits, 1x playback."""
    def __init__(self, rows):
        self.sources = defaultdict(list)
        self.union = {}
        self.roles = defaultdict(int)
        self.length = 0
        seq = []
        for row in rows:
            self.sources[row.sha].append((row.start, row.stop, self.length-row.start, row.role))
            self.roles[row.role] += row.stop-row.start
            self.length += row.stop-row.start
            if not seq or seq[-1] != row.family:
                seq.append(row.family)
        need(self.length, "不能比较空轨")
        for sha, intervals in self.sources.items():
            self.union[sha] = merge((a,b) for a,b,*_ in intervals)
        self.families = set(seq)
        self.pairs = set(zip(seq, seq[1:]))
        self.triples = set(zip(seq, seq[1:], seq[2:]))

    def compare(self, other):
        # Coverage is directional: count each tick of this edit at most once.
        covered = defaultdict(int)
        aligned = defaultdict(list)
        for sha in self.sources.keys() & other.sources.keys():
            for a,b,x,role in self.sources[sha]:
                for c,d in other.union[sha]:
                    covered[role] += max(0, min(b,d)-max(a,c))
                for c,d,y,_ in other.sources[sha]:
                    l,r = max(a,c),min(b,d)
                    if r > l:
                        aligned[x-y].append((l+x,r+x))
        longest = max((b-a for windows in aligned.values() for a,b in merge(windows)), default=0)
        def ratio(a,b):
            return len(a & b) / max(1,len(a))
        return dict(coverage=sum(covered.values())/self.length,
                    overlap_shorter=self.overlap_shorter(other),
                    by_role={r:covered[r]/v for r,v in self.roles.items()},
                    longest=longest, same_position=sum(b-a for a,b in merge(aligned.get(0,())))/self.length,
                    families=ratio(self.families,other.families), pairs=ratio(self.pairs,other.pairs),
                    triples=ratio(self.triples,other.triples))

    def overlap_shorter(self, other):
        """Symmetric, bounded even if an edit repeats a source interval."""
        shared = 0
        for source in self.union.keys() & other.union.keys():
            left, right = self.union[source], other.union[source]
            i = j = 0
            while i < len(left) and j < len(right):
                a,b = left[i]
                c,d = right[j]
                shared += max(0, min(b,d) - max(a,c))
                if b <= d:
                    i += 1
                else:
                    j += 1
        return shared / min(self.length, other.length)


def objective(left, right, rate):
    """Symmetric ranking cost, NOT a probability or a publication threshold."""
    need(rate > 0, "时基无效")
    def cost(a,b):
        v = a[0].compare(b[0])
        value = (4*v["coverage"] + max(v["by_role"].values())*.3 +
                 .9*v["families"] + 2*v["pairs"] + 3*v["triples"] +
                 2*v["same_position"] + v["longest"]/(10*rate))
        if len(a) == 2:
            s = a[1].compare(b[1])
            value += s["coverage"] + s["longest"]/(30*rate) + s["pairs"]
        return value
    need(len(left) == len(right) and len(left) in (1,2), "轨道数量不匹配")
    return max(cost(left,right),cost(right,left))


def choose(options, history, rate, passes=4):
    """Coordinate descent on sum of pair costs plus worst peer per new edit."""
    need(options and all(options) and passes >= 1 and rate > 0, "缺少可用候选或时基错误")
    @lru_cache(None)
    def penalty(a,b):
        return objective(a,b,rate)
    def score(batch):
        peers = [[penalty(x,h) for h in history] for x in batch]
        for i,j in combinations(range(len(batch)),2):
            value = penalty(batch[i],batch[j])
            peers[i].append(value)
            peers[j].append(value)
        return sum(max(p,default=0)+sum(p)/max(len(p),1) for p in peers)
    indices = [0]*len(options)
    batch = [row[0] for row in options]
    for _ in range(passes):
        changed = False
        for i,row in enumerate(options):
            best = score(batch)
            prior = indices[i]
            for j,item in enumerate(row):
                batch[i] = item
                value = score(batch)
                if value < best:
                    indices[i],best = j,value
            batch[i] = row[indices[i]]
            changed |= prior != indices[i]
        if not changed:
            break
    return indices
