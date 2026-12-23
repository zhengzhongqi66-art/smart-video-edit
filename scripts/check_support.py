"""Read-only bootstrap probe; no third-party imports needed to start it."""
import importlib.metadata as meta
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    required = {}
    def record(name, ok, actual):
        required[name] = {"ok": bool(ok), "actual": actual}

    record("platform", sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"),
           [sys.platform, platform.machine()])
    record("python", sys.version_info[:2] == (3, 13), platform.python_version())
    for line in (ROOT / "requirements.txt").read_text("utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        pkg, pin = line.split("==")
        try:
            actual = meta.version(pkg)
        except meta.PackageNotFoundError:
            actual = "missing"
        record(line, pin == actual, actual)
    for name in ["node", "ffmpeg", "ffprobe"]:
        exe = shutil.which(name)
        try:
            if not exe:
                raise FileNotFoundError(name)
            version = sp.check_output([exe, "--version" if name == "node" else "-version"],
                                      timeout=15, stderr=sp.STDOUT)
            record(name, True, version.decode("utf8", "replace").splitlines()[0])
            if name == "ffmpeg":
                enc = sp.check_output([exe, "-hide_banner", "-encoders"], timeout=15)
                for code in ("aac", "libx264"):
                    record(code, re.search(r"\s"+code+r"\s", enc.decode("utf8", "replace")), "ffmpeg -encoders")
        except (OSError, sp.SubprocessError, IndexError) as exc:
            record(name, False, type(exc).__name__)
    font = Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")
    if not font.is_file():
        font = ROOT/"library/fonts/notosanssc/NotoSansSC-VF.ttf"
    record("font", font.is_file(), font.name)
    record("global_entry", (ROOT/"SKILL.md").is_file(), "SKILL.md")
    try:
        import hashlib
        library = ROOT/"library"
        specs = json.loads((library/"fonts.json").read_text("utf8"))
        for face, info in specs.items():
            folder = library/"fonts"/face
            if info.get("optional") and not folder.exists():
                continue
            for name, key in ((info["file"],"sha256"), ("OFL.txt","license_sha256")):
                path=folder/name
                record(face+"/"+name, path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==info[key],name)
    except (OSError, ValueError, KeyError) as exc:
        record("fonts",False,str(exc))
    for name in ["SKILL.md", "agents/openai.yaml", "scripts/workflow.py"]:
        record(name, (ROOT / ".agents/skills/smart-video-edit" / name).is_file(), name)
    try:
        sp.run([sys.executable, "-B", "-c",
                "import numpy,cv2,PIL.Image,PIL.ImageFont,psutil,soundfile,fontTools,cffi,pycparser,typing_extensions;"
                "assert 'WAV' in soundfile.available_formats()"], cwd=ROOT, check=True,
               capture_output=True, timeout=30)
        record("imports", True, "including libsndfile")
    except (OSError, sp.SubprocessError) as exc:
        record("imports", False, type(exc).__name__)
    ok = all(v["ok"] for v in required.values())
    print(json.dumps(dict(version=(ROOT / "VERSION").read_text("utf8").strip(),
                          supported_profile=ok, checks=required,
                          optional_serif=font.with_name("NotoSerifSC-VF.ttf").is_file()), indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
