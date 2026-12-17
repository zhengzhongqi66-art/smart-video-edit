"""Local waveform conform. Only named source ranges may be returned, never reference audio."""
from pathlib import Path
import math
import numpy as np

from conform import RATE, Correlator, audio
from pipeline import need, probe, local, digest

WINDOW = round(.36 * RATE)
HOP = WINDOW // 3
BIN = round(.02 * RATE)
FLOOR = 1e-4  # minimum RMS on normalized float audio


def _decode(path, reference=False):
    streams = probe(path)["streams"]
    stream = next((s for s in streams if s["codec_type"] == "audio"), None)
    if stream is None:
        return np.empty(0, dtype=np.float32), 0
    x = audio(path)
    # Discard AAC padding outside the declared stream. Source timing is decoded
    # audio sample time; only reference positions are in the video program clock.
    if stream.get("duration") is not None:
        x = x[:math.floor(float(stream["duration"]) * RATE + 1e-6)]
    origin = 0
    if reference:
        start = float(stream.get("start_time", 0))
        video = next((s for s in streams if s["codec_type"] == "video"), {})
        origin = round((start - float(video.get("start_time", start))) * RATE)
    need(np.isfinite(x).all(), "音频采样异常")
    return x, origin


def _corr(x, y):
    """Cosine similarity at one fixed lag. Do not independently maximize small windows."""
    if len(x) != len(y) or not len(x):
        return 0.
    xx, yy = float(x @ x), float(y @ y)
    if min(xx, yy) <= len(x) * FLOOR**2:
        return 0.
    return min(1., float(x @ y) / math.sqrt(xx * yy))


def _anchors(ref, tracks):
    """FFT search only when the previous offset is no longer independently supported."""
    n = min(WINDOW, len(ref))
    if n < round(.25*RATE):
        return {}
    engines = {k: Correlator(x, 1) for k, x in tracks.items() if len(x) >= n}
    known = {}
    last = None
    for i in sorted({*range(0, len(ref)-n+1, HOP), len(ref)-n}):
        window = ref[i:i+n]
        if float(window @ window) < n * FLOOR**2 or np.std(window) < FLOOR:
            continue
        found = None
        if last is not None:
            k, offset = last
            j = i + offset
            if j >= 0 and _corr(window, tracks[k][j:j+n]) >= .76:
                found = last
        if found is None:
            choices = []
            for k, engine in engines.items():
                t, score = engine.find(window)
                if t is not None and score >= .57:
                    choices.append((score, k, round(t * RATE)-i))
            choices.sort(reverse=True, key=lambda c: c[0])
            if not choices or choices[0][0] < .64 or (
                    len(choices) > 1 and choices[0][0] - choices[1][0] < .035):
                last = None
                continue
            _, k, offset = choices[0]
            found = k, offset
        j = i + offset
        x = tracks[k][j:j+n]
        half = n//2
        # A short shared transient is not evidence for a different playback rate.
        if min(_corr(window[:half], x[:half]), _corr(window[half:], x[half:])) < .44:
            last = None
            continue
        last = found
        blocks = known.setdefault(found, [])
        if blocks and i <= blocks[-1][1] + HOP:
            blocks[-1][1] = i+n
        else:
            blocks.append([i, i+n])
    return known


def _scores(x, y, positions):
    """Centered short-window correlation, ignoring unsupported or silent samples."""
    lo = np.maximum(positions - 2*BIN, 0)
    hi = np.minimum(positions + 2*BIN, len(x))

    def rolling(values):
        sums = np.r_[0., np.cumsum(values, dtype=np.float64)]
        return sums[hi] - sums[lo]

    xx, yy, xy = rolling(x*x), rolling(y*y), rolling(x*y)
    active = np.minimum(xx, yy) > np.maximum(hi-lo, 1) * FLOOR**2
    return np.where(active, np.clip(xy / np.sqrt(np.maximum(xx*yy, 1e-18)), 0., 1.), 0.)


def _coarse_runs(ref, tracks, anchors):
    hypotheses = list(anchors)
    centers = np.minimum(np.arange(0, len(ref), BIN) + BIN//2, len(ref)-1)
    best, second = np.zeros(len(centers)), np.zeros(len(centers))
    labels = np.full(len(centers), -1, dtype=np.int32)
    for h, ((k, offset), blocks) in enumerate(anchors.items()):
        source = tracks[k]
        for a, b in blocks:
            lo = max(a-WINDOW, 0, -offset)
            hi = min(b+WINDOW, len(ref), len(source)-offset)
            left, right = np.searchsorted(centers, [lo, hi])
            if right <= left:
                continue
            s = slice(left, right)
            scores = _scores(ref[lo:hi], source[lo+offset:hi+offset], centers[s]-lo)
            prior = np.where(labels[s] == h, second[s], best[s])
            second[s] = np.maximum(second[s], np.minimum(scores, prior))
            labels[s] = np.where(scores > best[s], h, labels[s])
            best[s] = np.maximum(best[s], scores)
    labels[(best < .57) | (best-second < .04)] = -1

    def edges():
        return np.r_[0, 1+np.flatnonzero(labels[1:] != labels[:-1]), len(labels)]

    boundaries = edges()
    for a, b in zip(boundaries, boundaries[1:]):
        if b-a < 4:
            labels[a:b] = -1
    boundaries = edges()
    return [(int(a*BIN), min(len(ref), int(b*BIN)), None if labels[a] < 0 else hypotheses[labels[a]])
            for a, b in zip(boundaries, boundaries[1:]) if a < b]


def _edge(ref, tracks, previous, current):
    """Refine a change point by maximizing cumulative aligned energy on each side."""
    a, middle, lkey = previous
    _, b, rkey = current
    left = max((a+middle)//2, middle-4*BIN)
    right = min((middle+b)//2, middle+4*BIN)
    x = ref[left:right].astype(np.float64)

    def evidence(key):
        if key is None:
            return np.zeros_like(x)
        k, offset = key
        y = np.zeros_like(x)
        i, j = max(left, -offset), min(right, len(tracks[k])-offset)
        if i < j:
            y[i-left:j-left] = tracks[k][i+offset:j+offset]
        scale = np.linalg.norm(x) / max(np.linalg.norm(y), 1e-9)
        y *= scale
        return 2*x*y - .58*(x*x + y*y) - FLOOR**2

    gains = np.r_[0., np.cumsum(evidence(lkey)-evidence(rkey))]
    # Flat ties on silence must not transfer unverified time to either clip.
    maxima = np.flatnonzero(gains == gains.max())
    return left + int(maxima[-1] if lkey is None else maxima[0])


def _resolve_transition(ref, tracks, runs, boundaries):
    # A centered window straddling a hard splice can reject both sides. Only
    # reclaim such a gap if the adjoining sources explain the samples inside it.
    for i in range(1, len(runs)-1):
        if runs[i][2] is not None or runs[i][1]-runs[i][0] > 4*BIN:
            continue
        lo, hi = boundaries[i:i+2]
        lkey, rkey = runs[i-1][2], runs[i+1][2]
        mid = (lo+hi)//2
        cut = _edge(ref, tracks, (boundaries[i-1], mid, lkey), (mid, boundaries[i+2], rkey))
        if not lo <= cut <= hi:
            continue
        valid = True
        for (k, offset), a, b in ((lkey, lo, cut), (rkey, cut, hi)):
            if a+offset < 0 or b+offset > len(tracks[k]):
                valid = False
                break
            for j in range(a, b, BIN//4):
                end = min(b, j+BIN//4)
                if _corr(ref[j:end], tracks[k][j+offset:end+offset]) < .94:
                    valid = False
                    break
        if valid:
            boundaries[i:i+2] = [cut, cut]


def _without_drift(spans):
    """Repeated tiny monotone jumps are clock drift, not independent hard cuts."""
    keep = []
    i = 0
    while i < len(spans):
        end, direction = i+1, None
        while end < len(spans):
            a, b = spans[end-1:end+1]
            gap = b["program"][0]-a["program"][1]
            delta = round((b["source"][0]-a["source"][1]-gap)*RATE)
            if (a["src"] != b["src"] or gap > HOP/RATE or not 0 < abs(delta) <= BIN//4
                    or direction is not None and (delta > 0) != direction):
                break
            direction = delta > 0
            end += 1
        if end-i < 4:
            keep.extend(spans[i:end])
        i = end
    return keep


def _align(ref, tracks, duration, origin=0):
    limit = math.floor(duration * RATE + 1e-6)
    ref = ref[:max(0, limit-origin)]
    if origin < 0:
        ref = ref[-origin:]
        origin = 0
    anchors = _anchors(ref, tracks) if len(ref) and tracks else {}
    runs = _coarse_runs(ref, tracks, anchors) if anchors else []
    boundaries = [0] + [_edge(ref, tracks, a, b) for a,b in zip(runs, runs[1:])] + [len(ref)]
    _resolve_transition(ref, tracks, runs, boundaries)
    spans = []
    for (_, _, key), a, b in zip(runs, boundaries, boundaries[1:]):
        if key is None:
            continue
        k, offset = key
        source = tracks[k]
        a, b = max(a, -offset), min(b, len(source)-offset)
        score = _corr(ref[a:b], source[a+offset:b+offset])
        if b-a < 4*BIN or score < .60:
            continue
        start, source_start = (a+origin)/RATE, (a+offset)/RATE
        if spans and spans[-1]["src"] == k and spans[-1]["program"][1] == start and spans[-1]["source"][1] == source_start:
            spans[-1]["program"][1] = (b+origin)/RATE
            spans[-1]["source"][1] = (b+offset)/RATE
            spans[-1]["confidence"] = min(spans[-1]["confidence"], round(score, 6))
        else:
            spans.append(dict(src=k, program=[start, (b+origin)/RATE],
                              source=[source_start, (b+offset)/RATE], confidence=round(score, 6)))
    spans = _without_drift(spans)
    gaps = []
    cursor = 0.
    for span in spans:
        a, b = span["program"]
        if cursor < a:
            gaps.append([cursor, a])
        cursor = b
    if cursor < duration:
        gaps.append([cursor, duration])
    gap_stats = []
    for a, b in gaps:
        samples = ref[max(0, round(a*RATE)-origin):max(0, round(b*RATE)-origin)]
        gap_stats.append(dict(program=[a,b], measured_s=len(samples)/RATE,
                              peak=round(float(np.max(np.abs(samples))), 7) if len(samples) else None,
                              rms=round(float(np.sqrt(np.mean(samples*samples))), 7) if len(samples) else None))
    return dict(spans=spans, gaps=gaps, gap_stats=gap_stats, rate=RATE, duration=duration,
                matched_s=round(sum(b-a for a,b in (s["program"] for s in spans)), 6),
                method="waveform_fixed_offset", review="仅本地波形匹配；空缺无替代音频，内容未经听审")


def match_sound(reference: Path, sources: dict, duration: float) -> dict:
    """Match at 1× only. Caller supplies authorized candidates; this never creates audio."""
    need(type(duration) in (int, float) and math.isfinite(duration) and duration > 0, "节目时长无效")
    reference = local(Path.cwd(), str(reference))
    ref, origin = _decode(reference, reference=True)
    tracks = {}
    for k, path in sources.items():
        src = local(Path.cwd(), str(path))
        need(not src.samefile(reference) and (src.stat().st_size != reference.stat().st_size
             or digest(src) != digest(reference)), "参考音轨不能作为可用素材")
        x, _ = _decode(src)
        if len(x):
            tracks[k] = x
    return _align(ref, tracks, duration, origin)
