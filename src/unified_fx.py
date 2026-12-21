"""Transparent video for the non-native layers of a locked timeline."""
import subprocess as sp
from uuid import uuid4
from PIL import Image

import motion
from components.typefaces import fingerprints
from pipeline import ROOT, digest, key, need, probe, read, save


def split(project, calibrated=False):
    """Do not burn sidecar-only captions. Collapse repeated outline passes."""
    canvas = project["canvas"]
    if calibrated:
        need(canvas == [1080, 1920, 24], "竖屏标定只适用于 1080×1920 24fps")
    texts, effects, pos = [[], []], [], 0
    for scene in project["segments"]:
        n = scene["frames"]
        base, *layers = scene["layers"]
        need("scene" not in scene and base["kind"] == "media" and
             base.get("box", [0, 0, *canvas[:2]]) == [0, 0, *canvas[:2]] and
             base.get("at", [0,n]) == [0,n] and base.get("fit","cover") == "cover" and
             set(base) <= {"kind","src","box","at","fit","crop","start","speed","action"},
             f"{scene['id']} 不是单底片全屏剪辑，停止草稿转换")
        cues = {(c["text"], tuple(c["at"])) for c in scene.get("captions", [])}
        art, native = [], {}
        for layer in layers:
            need(layer["kind"] in ("vector","reveal") and not layer.get("motif")
                 and "src" not in layer and layer.get("intensity",1)==1,
                 f"{scene['id']} 不支持转透明层：{layer['kind']}")
            a,b = layer.get("at",[0,n])
            if layer["kind"] == "reveal" and not layer.get("rise") and not layer.get("fall"):
                x,y,w,h = layer["box"]
                subtitle = (layer["text"], (a,b)) in cues
                label = calibrated and layer["size"] == 47 and w == 534 and 1728 <= y <= 1740
                if subtitle or label:
                    native[int(not subtitle), a, b, layer["text"]] = layer
                    continue
            art.append(layer)
        for (track,a,b,text), layer in sorted(native.items()):
            rows = texts[track]
            style = {k:layer[k] for k in ("box","size","color","weight","align") if k in layer}
            if rows and rows[-1][1] == pos+a and rows[-1][2:] == [text,style]:
                rows[-1][1] = pos+b
            else:
                need(not rows or rows[-1][1] <= pos+a, "同轨文字重叠")
                rows.append([pos+a,pos+b,text,style])
        effects.append((n,art))
        pos += n
    return texts, effects


class Overlay:
    def __init__(self, size):
        self.size = size
        self.image = Image.new("RGBA", size)

    def paste(self, image, xy, mask):
        src = image.copy()
        src.putalpha(mask)
        self.image.alpha_composite(src, xy)


def encode(path, project, effects):
    w,h,fps = project["canvas"]
    cmd = motion.FF + ["-f","rawvideo","-pix_fmt","rgba","-s",f"{w}x{h}",
           "-r",str(fps),"-i","pipe:0","-c:v","prores_ks","-profile:v","4",
           "-threads","6","-pix_fmt","yuva444p10le",str(path)]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        prev = None
        for n,layers in effects:
            timed = [(*l.get("at",[0,n]), l) for l in layers]
            for i in range(n):
                active = [(l, i-a if l.get("rise") or l.get("fall") else 0,b-a)
                          for a,b,l in timed if a <= i < b]
                if prev != active:
                    frame = Overlay((w,h))
                    for layer,t,d in active:
                        motion.paint(frame,layer,t,d,project["accent"],None)
                    raw = frame.image.tobytes()
                    prev = active
                proc.stdin.write(raw)
        proc.stdin.close()
        need(proc.wait()==0, "透明包装编码失败")


def cached(root, project, effects):
    if not any(layers for _,layers in effects):
        return None
    fonts = fingerprints([l for _,layers in effects for l in layers])
    engine = [digest(ROOT/path) for path in ("src/unified_fx.py","src/motion.py","components/vector.py",
                                             "components/canvas.py","components/typefaces.py")]
    version = sp.check_output(["ffmpeg","-version"]).splitlines()[0].decode()
    code = key([engine,version,fonts,project["canvas"],project["accent"],effects])
    root.mkdir(parents=True,exist_ok=True)
    path = root/(code+".mov")
    receipt = path.with_suffix(".json")
    if path.exists() or receipt.exists():
        need(path.is_file() and receipt.is_file() and digest(path)==read(receipt)["sha256"],
             "包装缓存损坏，请隔离后重建，不覆盖已有草稿引用")
        return path, True
    tmp = root/(uuid4().hex+".mov")
    try:
        encode(tmp, project, effects)
        s = probe(tmp)["streams"][0]
        need(int(s["nb_frames"])==sum(n for n,_ in effects) and s["codec_name"]=="prores",
             "包装帧数或编码不符")
        pix = sp.check_output(["ffprobe","-v","error","-show_entries","stream=pix_fmt",
                               "-of","csv=p=0",str(tmp)])
        need(b"yuva" in pix,"透明通道丢失")
        import os
        if os.name == "nt":
            tmp.rename(path)  # Windows rename fails if the destination exists.
        else:
            os.link(tmp,path)
        save(receipt,dict(sha256=digest(path),frames=int(s["nb_frames"])))
    finally:
        tmp.unlink(missing_ok=True)
    return path, False
