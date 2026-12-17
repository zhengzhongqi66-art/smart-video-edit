"""Minimal local numeric bridge. Inputs in seconds, boxes in pixels. See SOURCES.md."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from decimal import Decimal

_ROOT = Path(__file__).resolve().parent


# Cut as Code, projectlib.py:1816-1817 and 2062-2083, MIT.
def _rounded_time(value):
    return round(float(value), 6)


def source_to_program(timeline, source_s):
    source_s = float(source_s)
    for clip in timeline["clips"]:
        source_range = clip["source_range"]
        if source_range["start_s"] <= source_s < source_range["end_s"]:
            return _rounded_time(
                clip["program_range"]["start_s"]
                + (source_s - source_range["start_s"]) / clip["speed"]
            )
    return None


def program_to_source(timeline, program_s):
    program_s = float(program_s)
    for clip in timeline["clips"]:
        program_range = clip["program_range"]
        if program_range["start_s"] <= program_s < program_range["end_s"]:
            return _rounded_time(
                clip["source_range"]["start_s"]
                + (program_s - program_range["start_s"]) * clip["speed"]
            )
    return None


def _finite(x):
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("Expected a finite number")
    return v


def _timeline(clips):
    result = []
    for row in clips:
        a, b, start, speed = map(_finite, row)
        if not (a < b and speed > 0):
            raise ValueError("Clips must have positive duration and speed")
        # Avoid spurious extra frames at decimal end times like 0.1 + 0.2.
        da, db, ds, dk = (Decimal(str(v)) for v in (a, b, start, speed))
        end = _finite(ds + (db - da) / dk)
        result.append({"source_range": {"start_s": a, "end_s": b},
                       "program_range": {"start_s": start, "end_s": end},
                       "speed": speed})
    return {"clips": result}


def map_to_program(clips, t):
    """Source seconds to program seconds, None for discarded positions."""
    return source_to_program(_timeline(clips), _finite(t))


def map_to_source(clips, t):
    """Program seconds to source seconds, None for gaps or final boundary."""
    return program_to_source(_timeline(clips), _finite(t))


def _batch(**data):
    exe = shutil.which("node")
    if not exe:
        raise FileNotFoundError("Local Node.js not found")
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}}
    run = subprocess.run([str(Path(exe).resolve()), str(_ROOT / "numeric.cjs")],
                         cwd=_ROOT, env=env, capture_output=True, check=True,
                         input=json.dumps(data, allow_nan=False).encode("ascii"),
                         timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(run.stdout)


CURVES = ("smooth", "quick", "settle", "ticks")


def easing(n, curve="smooth"):
    """One local Node call for all n samples including endpoints."""
    if not isinstance(n, int) or n < 2:
        raise ValueError("Easing requires at least two samples")
    if curve not in CURVES:
        raise ValueError("Unknown animation curve")
    return [float(v) for v in _batch(mode="easing", n=n, curve=curve)]


def crop_boxes(keys, times):
    """Interpolate (source_s, x, y, width, height) keyframes in one batch."""
    path = []
    for row in keys:
        t, x, y, w, h = map(_finite, row)
        if w <= 0 or h <= 0 or (path and path[-1][0] >= t):
            raise ValueError("Expected increasing times and positive crop sizes")
        path.append((t, x, y, w, h))
    if not path:
        raise ValueError("Missing keyframes")
    boxes = _batch(mode="boxes", keys=path, times=list(map(_finite, times)))
    return [tuple(map(_finite, row)) for row in boxes]
