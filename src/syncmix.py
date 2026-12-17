"""Cache four-stem mixes separately from video; do not re-mix unchanged audio on a retitle."""
from pathlib import Path
from uuid import uuid4
import subprocess as sp
import re
import shutil
from pipeline import cache_entry, cache_write, read, save, digest, key, need, ROOT, clock
from meter import event
import motion
import soundtrack

def stem_folder(folder,record):
    name=record["folder"]
    need(re.fullmatch(r"mix-[a-f0-9]{32}",name),"无效分轨位置")
    base=folder/"cache"/name
    need(base.resolve().parent==(folder/"cache").resolve(),"分轨指向外部")
    need(set(record["sha"])==set(soundtrack.FILES),"分轨清单不完整")
    for fname,sha in record["sha"].items():
        f=base/fname
        need(f.is_file() and digest(f)==sha,f"分轨丢失或内容已变化：{fname}")
    return base

def prepare(folder,rows,assets,fps,ffversion):
    spec=soundtrack.prepare(rows,assets,fps)
    name=key(["mix",spec,digest(ROOT/"src"/"soundtrack.py"),digest(ROOT/"src"/"syncmix.py"),ffversion])
    record=folder/"cache"/("stems-"+name+".json")
    current=None
    if record.is_file():
        try:
            meta=read(record)
            stem_folder(folder,meta)
            need(meta["key"]==name,"混音键错误")
            current=meta
        except (OSError,ValueError,KeyError,TypeError):pass
    audio=cache_entry(folder,name,"m4a")
    audio.update(spec=spec,index=record,stems=current,hit=audio["hit"] and current is not None)
    return audio

def materialize(folder,audio,assets):
    if audio["stems"] is None:
        base=folder/"cache"/("mix-"+uuid4().hex)
        base.mkdir(parents=True)
        soundtrack.mix(audio["spec"],assets,base)
        audio["stems"]=dict(folder=base.name,key=audio["key"],sha={n:digest(base/n) for n in soundtrack.FILES})
        save(audio["index"],audio["stems"])
    else:
        base=stem_folder(folder,audio["stems"])
    if not audio["hit"]:
        cache_write(audio,lambda out:sp.run(motion.FF+["-protocol_whitelist","file,pipe","-i",str(base/"mix.wav"),
          "-map","0:a:0","-map_metadata","-1","-c:a","aac","-b:a","256k",str(out)],check=True))
    return read(base/"audio.json")

def listen(folder,version,omit):
    """Produce an independent audition without the named stems, preserving all locked regions."""
    base=folder/"versions"/version
    r=read(base/"result.json")
    need(r.get("stems"),"没有可拆分的原始混音分轨")
    stems=stem_folder(folder,r["stems"])
    report=read(stems/"audio.json")
    need(set(omit)<=set(soundtrack.TRACKS) and 0<len(set(omit))<4,"请指定要移除的试听轨")
    need("original" not in omit or not report["locked"],"不可去掉已锁定原声")
    inputs=[];keep=[t for t in soundtrack.TRACKS if t not in omit]
    for t in keep:inputs+=["-i",str(stems/(t+".wav"))]
    out=base/("listen-"+clock()+".wav")
    sp.run(motion.FF+inputs+["-filter_complex",f"amix=inputs={len(keep)}:normalize=0:duration=first",
                            "-c:a","pcm_f32le",str(out)],check=True)
    return str(out)
