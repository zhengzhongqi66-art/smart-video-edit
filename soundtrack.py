"""Local, sample-indexed four-stem soundtrack. The project owns authorizations.

prepare() accepts rows from pipeline.plan and assets from pipeline.get_assets.
Source offsets refer to the first decoded audio sample, not the video stream.
All locks apply to 48 kHz stereo PCM *before* the lossy AAC export.
"""
from contextlib import ExitStack, closing, contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess as sp
import wave

import numpy as np

RATE = 48000
TRACKS = ("voice", "original", "music", "sfx")
FILES = tuple(name + ".wav" for name in ("mix", *TRACKS)) + ("audio.json",)
DUCK_DB = -12
FULL = 1 << 31
_FIELDS = {"track", "src", "start", "at", "sample_at", "gain_db", "locked"}
_LOCAL = ["-protocol_whitelist", "file,pipe"]


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _asset(assets, ref):
    _need(isinstance(ref, str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", ref)
          and ref in assets, "声音引用了未绑定的素材")
    item = assets[ref]
    # get_assets has already enforced role/confirmed against sources.lock.json.
    _need(item.get("role", "source") == "source" and item.get("confirmed", True) is True,
          f"{ref} 不是已确认的本地素材")
    _need(isinstance(item.get("sha256"), str) and re.fullmatch("[0-9a-fA-F]{64}", item["sha256"]),
          f"{ref} 缺少素材摘要")
    _need(_number(item.get("audio")) and item["audio"] > 0, f"{ref} 缺少音轨或时长")
    return item


def _check_picture(seg, ref, start, a, b, step):
    """A locked in-camera track must correspond to the same unretimed shot."""
    linked = [layer for layer in seg.get("layers", []) if layer.get("kind") == "media"
              and not layer.get("decor") and layer.get("src") == ref]
    if not linked:
        return  # Independently supplied audio may have no matching picture layer.
    for layer in linked:
        left, right = layer.get("at", [0, seg["frames"]])
        if (left <= a < b <= right and layer.get("speed", 1) == 1 and "still" not in layer
                and round(layer.get("start", 0) * RATE) + (a - left) * step == start):
            return
    raise ValueError(f"{ref} 锁原声要求对应画面连续原速、入点一致")


def prepare(rows, assets, fps):
    """Return a JSON-safe, path-free cache key with half-open sample ranges."""
    _need(type(fps) is int and fps in (24, 25, 30) and rows, "四轨需要有效的帧率和段落")
    step = RATE // fps
    base, frames, clips = rows[0]["offset"], 0, []
    for row in rows:
        seg = row["seg"]
        n = seg["frames"]
        _need(type(n) is int and n > 0 and row["offset"] - base == frames, "声音时间轴不连续")
        cues = seg.get("sound", [])
        _need(isinstance(cues, list), "sound 应为列表")
        for cue in cues:
            _need(isinstance(cue, dict) and cue.keys() <= _FIELDS, "声音字段错误，不支持隐式变速或裁切")
            track, ref = cue.get("track"), cue.get("src")
            _need(track in TRACKS, "未知声音轨道")
            item = _asset(assets, ref)
            # at is in local video frames. sample_at uses exact local 48 kHz
            # samples instead, even when this is a single-segment preview.
            precise = "sample_at" in cue
            _need(not precise or ("at" not in cue and cue.get("locked", False) is False),
                  "sample_at 不可与 at 或锁原声混用")
            at = cue["sample_at"] if precise else cue.get("at", [0, n])
            unit = 1 if precise else step
            _need(isinstance(at, list) and len(at) == 2 and all(type(t) is int for t in at)
                  and 0 <= at[0] < at[1] <= n * step // unit, f"{ref} 段内声音区间越界")
            u, v = at[0] * unit, at[1] * unit
            start = cue.get("start", 0)
            gain, locked = cue.get("gain_db", 0), cue.get("locked", False)
            _need(_number(start) and 0 <= start <= item["audio"], f"{ref} 源声音入点无效")
            _need(_number(gain) and -96 <= gain <= 24, f"{ref} 音量须为 -96 至 +24 dB")
            _need(type(locked) is bool and (not locked or (track == "original" and gain == 0)),
                  "仅原声可锁定，锁定时增益必须为 0 dB")
            start = round(start * RATE)
            _need(start + (v - u) <= round(item["audio"] * RATE), f"{ref} 音轨长度不足，不自动补静音")
            if locked:
                _check_picture(seg, ref, start, at[0], at[1], step)
            clips.append(dict(src=ref, sha256=item["sha256"], track=track, locked=locked,
                              source_sample=start, begin=frames * step + u, end=frames * step + v,
                              gain_db=float(gain)))
        frames += n
    _need(clips, "没有声音片段，请按无音轨交付")
    clips.sort(key=lambda c: (c["begin"], c["track"]))
    active = {}
    for c in clips:
        active = {k: v for k, v in active.items() if v["end"] > c["begin"]}
        _need(not active or not (c["locked"] or any(v["locked"] for v in active.values())),
              "锁原声区间不能叠加任何声音")
        _need(c["track"] not in active, f'{c["track"]} 同轨声音区间重叠')
        active[c["track"]] = c
    return dict(rate=RATE, fps=fps, channels=2, samples=frames * step, duck_db=DUCK_DB, clips=clips)


def _inputs(spec, assets):
    """Verify the current bytes once per used asset, not once per cue."""
    sources = {}
    for clip in spec["clips"]:
        ref = clip["src"]
        item = _asset(assets, ref)
        _need(item["sha256"] == clip["sha256"], f"{ref} 素材与声音计划不符")
        if ref in sources:
            continue
        raw = str(item["path"])
        _need(not raw.startswith(("//", "\\\\")) and ":" not in re.sub(r"^[a-zA-Z]:[/\\]", "", raw),
              "仅支持本地音频文件")
        path = Path(raw).resolve()
        _need(not str(path).startswith(("//", "\\\\")) and path.is_file(), f"{ref} 本地素材不可用")
        with path.open("rb") as f:
            _need(hashlib.file_digest(f, "sha256").hexdigest() == clip["sha256"], f"{ref} 素材内容已变化")
        cmd = ["ffprobe", "-v", "error", *_LOCAL, "-select_streams", "a:0", "-show_entries",
               "stream=channels,sample_rate", "-of", "json", str(path)]
        streams = json.loads(sp.check_output(cmd))["streams"]
        _need(streams and streams[0].get("channels") in (1, 2), f"{ref} 需单声道或双声道，不自动降混")
        sources[ref] = (path, streams[0]["channels"], int(streams[0]["sample_rate"]))
    return sources


@contextmanager
def _decoder(clip, source):
    # Trim after conversion, not by inexact keyframe seeks. Read bounded blocks.
    path, channels, _ = source
    start = clip["source_sample"]
    stop = start + clip["end"] - clip["begin"]
    filters = f"aresample={RATE}:osf=s32,atrim=start_sample={start}:end_sample={stop}"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *_LOCAL, "-threads", "1",
           "-i", str(path), "-map", "0:a:0", "-af", filters, "-c:a", "pcm_s32le", "-f", "s32le", "pipe:1"]
    ref = clip["src"]
    with sp.Popen(cmd, stdout=sp.PIPE, bufsize=1 << 20) as proc:
        try:
            def read(n):
                data = proc.stdout.read(n * channels * 4)
                _need(len(data) == n * channels * 4, f"{ref} 实际解码不足，未补音")
                x = np.frombuffer(data, dtype="<i4").reshape(n, channels)
                return np.repeat(x, 2, axis=1) if channels == 1 else x

            yield read
            _need(not proc.stdout.read(1) and proc.wait() == 0, f"{ref} 解码长度错误或解码失败")
        finally:
            if proc.poll() is None:
                proc.kill()


def _blocks(spec, sources):
    """At most one decoder per stem. Start/stop on exact sample boundaries."""
    clips = spec["clips"]
    boundaries = sorted({0, spec["samples"]} | {c[k] for c in clips for k in ("begin", "end")})
    cursor, active = 0, {}
    with ExitStack() as stack:
        for left, right in zip(boundaries, boundaries[1:]):
            while cursor < len(clips) and clips[cursor]["begin"] == left:
                c = clips[cursor]
                group = stack.enter_context(ExitStack())
                reader = group.enter_context(_decoder(c, sources[c["src"]]))
                active[c["track"]] = (c, group, reader)
                cursor += 1
            for pos in range(left, right, RATE):
                size = min(RATE, right - pos)
                yield pos, size, pos == left, {k: (c, read(size)) for k, (c, _, read) in active.items()}
            for name, (c, group, _) in list(active.items()):
                if c["end"] == right:
                    group.close()
                    del active[name]


def _music_curve(pos, size, intervals):
    """Ease down before narration, release afterwards; mute across original audio."""
    env = np.ones(size)
    for begin, end, level, attack, release in intervals:
        a, b = max(begin - attack, pos), min(end + release, pos + size)
        if b <= a:
            continue
        t = np.arange(a, b)
        ramp = np.maximum((begin - t) / attack, (t - end + 1) / release).clip(0, 1)
        part = env[a - pos:b - pos]
        np.minimum(part, level + (1 - level) * ramp, out=part)
    return env[:, None]


def _db(value):
    return round(20 * math.log10(value / FULL), 3) if value else None


def _locked_checks(folder, clips, hashes):
    checks = []
    with wave.open(str(folder / "mix.wav"), "rb") as wav:
        for c in clips:
            if not c["locked"]:
                continue
            begin, end = c["begin"], c["end"]
            expected = hashes[begin].hexdigest()
            actual = hashlib.sha256()
            wav.setpos(begin)
            for pos in range(begin, end, RATE):
                actual.update(wav.readframes(min(RATE, end - pos)))
            _need(actual.hexdigest() == expected, "锁原声与混音 PCM 样本不符")
            checks.append(dict(begin=begin, end=end, src=c["src"], source_sample=c["source_sample"],
                               source_pcm_sha256=expected, mix_pcm_sha256=actual.hexdigest(), exact=True))
    return checks


def mix(spec, assets, folder):
    """Write the five WAVs and, last, audio.json in an empty staging directory."""
    folder = Path(folder)
    _need(folder.is_dir() and not any(folder.iterdir()), "四轨输出需要已建好的空目录")
    sources = _inputs(spec, assets)
    clips, frames = spec["clips"], spec["samples"]
    curves = [(c["begin"], c["end"], 0 if c["track"] == "original" else 10 ** (spec["duck_db"] / 20),
               RATE // 50, RATE // 10) for c in clips if c["track"] in ("voice", "original")]
    hashes = {c["begin"]: hashlib.sha256() for c in clips if c["locked"]}
    names = (*TRACKS, "mix")
    peaks = dict.fromkeys(names, 0)
    energy = dict.fromkeys(names, 0.0)
    warnings, cuts, silent = set(), [], {(c["track"], c["begin"]) for c in clips}
    previous = None
    muted = {"voice": 0, "music": 0}
    ducked = 0
    with ExitStack() as stack:
        files = {}
        for name in names:
            wav = stack.enter_context(wave.open(str(folder / (name + ".wav")), "wb"))
            wav.setparams((2, 4, RATE, frames, "NONE", "not compressed"))
            files[name] = wav
        blocks = stack.enter_context(closing(_blocks(spec, sources)))
        for pos, n, boundary, active in blocks:
            stems = {}
            for name in TRACKS:
                if name not in active:
                    stems[name] = np.zeros((n, 2), dtype=np.int64)
                    continue
                c, raw = active[name]
                if raw.any():
                    silent.discard((name, c["begin"]))
                if c["locked"]:
                    hashes[c["begin"]].update(raw)
                if name in muted and "original" in active:
                    muted[name] += n
                    stems[name] = np.zeros((n, 2), dtype=np.int64)
                    continue
                gain = 10 ** (c["gain_db"] / 20)
                if name == "music":
                    gain *= _music_curve(pos, n, curves)
                    if "voice" in active:
                        ducked += n
                stems[name] = np.rint(raw * gain).astype(np.int64)
            if "music" in active and "voice" in active and "original" not in active:
                voice = np.linalg.norm(stems["voice"])
                if voice and np.linalg.norm(stems["music"]) > voice * 0.5:
                    warnings.add("配乐与旁白电平差不足约 6 dB，请听审是否掩盖台词")
            stems["mix"] = sum(stems.values())
            if boundary and previous is not None and np.abs(stems["mix"][0] - previous).max() > FULL * 0.15:
                cuts.append(pos)
                warnings.add("切口电平突变，请听审是否有爆音")
            previous = stems["mix"][-1].copy()
            for name, samples in stems.items():
                low, high = int(samples.min()), int(samples.max())
                _need(-FULL <= low and high < FULL, f"{name} 在 {pos / RATE:.3f} 秒起的区间会削波，请降低未锁音轨增益")
                peaks[name] = max(peaks[name], -low, high)
                energy[name] += float(np.sum(np.square(samples, dtype=np.float64)))
                files[name].writeframesraw(samples.astype("<i4").tobytes())
    for name, begin in silent:
        warnings.add(f"{name} 在 {begin / RATE:.3f} 秒起的源声音片段全静音")
    for name, count in muted.items():
        if count:
            warnings.add(f"原声展示覆盖 {name} 共 {count / RATE:.3f} 秒，已静音该重叠部分")
    if not peaks["mix"]:
        warnings.add("混音结果全静音")
    if peaks["mix"] >= FULL * 0.99:
        warnings.add("混音接近满幅，请复查源削波及 AAC 转码后的峰值")
    tracks = {}
    for name in names:
        file = folder / (name + ".wav")
        with wave.open(str(file), "rb") as wav:
            _need(wav.getparams()[:4] == (2, 4, RATE, frames), f"{name} 输出格式或采样数错误")
        with file.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        tracks[name] = dict(file=file.name, sha256=sha, peak_dbfs=_db(peaks[name]),
                            rms_dbfs=_db(math.sqrt(energy[name] / (frames * 2))))
    report = dict(rate=RATE, channels=2, format="PCM_32", samples=frames, duration_s=frames / RATE,
                  tracks=tracks, duck_db=spec["duck_db"], ducked_samples=ducked,
                  muted_samples=muted, cut_jump_samples=cuts, warnings=sorted(warnings),
                  locked=_locked_checks(folder, clips, hashes), clips=clips,
                  source_rates={ref: src[2] for ref, src in sources.items()},
                  scope="48k stereo signed PCM32, before AAC; level checks are not a listening review")
    with (folder / "audio.json").open("x", encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False, allow_nan=False, indent=2)
    return report
