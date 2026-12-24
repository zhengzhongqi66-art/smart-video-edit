"""Offline local Jianying library. No GUI or client launch."""
import configparser
import csv
import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from pipeline import need

INDEX = "root_meta_info.json"
BACKUP = "home-before.json"


def library():
    data = Path(os.environ.get("LOCALAPPDATA", Path.home()/"AppData/Local"))/"JianyingPro/User Data"
    settings = data/"Config/globalSetting"
    root = data/"Projects/com.lveditor.draft"
    if settings.exists():
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read_string(settings.read_text(encoding="utf-8-sig"))
        except configparser.Error as exc:
            raise ValueError("剪映草稿配置无法识别") from exc
        raw = cfg.get("General","currentCustomDraftPath",fallback="").strip().strip('"')
        if raw:
            need(re.match(r"^[A-Za-z]:[\\/]",raw) and not raw.startswith("@"),"无法识别本地草稿路径")
            raw = re.sub(r"\\x([a-fA-F0-9]{4})",lambda m: chr(int(m[1],16)),raw.replace(chr(92)*2,"/"))
            root = Path(raw)
            if not (root/INDEX).exists() and (root/"com.lveditor.draft"/INDEX).is_file():
                root /= "com.lveditor.draft"
    need(root.is_absolute() and root.is_dir() and root.resolve()==root,"剪映草稿目录不存在或被重定向")
    return root


def closed():
    exe = Path(os.environ["SystemRoot"])/"System32/tasklist.exe"
    data = subprocess.check_output([str(exe),"/FO","CSV","/NH"],timeout=15)
    names = {row[0].lower() for row in csv.reader(data.decode("latin1").splitlines()) if row}
    need("tasklist.exe" in names and not names.intersection({"jianyingpro.exe","jianying.exe"}),
         "请完全退出剪映后再导入；未确认关闭时禁止写索引")


def parse(root, raw):
    obj = json.loads(raw)
    need(isinstance(obj,dict) and isinstance(obj.get("root_path"),str)
         and Path(obj["root_path"])==root and type(obj.get("draft_ids")) is int
         and isinstance(obj.get("all_draft_store"),list)
         and all(isinstance(r,dict) and isinstance(r.get("draft_fold_path"),str)
                 and isinstance(r.get("draft_id"),str) for r in obj["all_draft_store"]),
         "剪映首页索引格式或根路径不匹配")
    return obj


def snapshot(root):
    f = root/INDEX
    need(f.is_file() and f.resolve()==f and f.stat().st_nlink==1,"首页索引缺失或重定向")
    raw = f.read_bytes()
    return raw,parse(root,raw)


def entry(meta):
    p = Path(meta["draft_fold_path"])
    row = {k:v for k,v in meta.items() if k not in ("draft_materials","draft_materials_size")}
    row.update(draft_cover=str(p/"draft_cover.jpg"),draft_json_file=str(p/"draft_content.json"),
               draft_timeline_materials_size=meta["draft_materials_size"])
    return row


def append(root,raw,meta):
    obj = parse(root,raw)
    row = entry(meta)
    rows = obj["all_draft_store"]
    need(not any(r["draft_id"]==row["draft_id"] or Path(r["draft_fold_path"])==Path(row["draft_fold_path"])
                 for r in rows),"首页已有同路径或同 ID 草稿")
    rows.insert(0,row)
    obj["draft_ids"] += 1
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()


def indexed(p,meta):
    rows = snapshot(p.parent)[1]["all_draft_store"]
    return any(r["draft_id"]==meta["draft_id"] and Path(r["draft_fold_path"])==p
               and r.get("draft_name")==p.name and not r.get("draft_is_invisible")
               and not r.get("tm_draft_removed") and Path(r.get("draft_json_file",""))==p/"draft_content.json"
               for r in rows)


@contextmanager
def locked(root):
    closed()
    lock = root/".smart-video-edit.lock"
    handle = lock.open("xb")
    try:
        yield
    finally:
        handle.close()
        lock.unlink()


def replace(root,before,after):
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
        tmp = Path(f.name)
        f.write(after)
        f.flush()
        os.fsync(f.fileno())
    try:
        closed()
        need(library()==root and snapshot(root)[0]==before,"草稿设置或首页已变化，停止写入")
        os.replace(tmp,root/INDEX)
        need(snapshot(root)[0]==after,"首页回读不一致，请检查备份")
    finally:
        tmp.unlink(missing_ok=True)


def rollback(out,info):
    root = library()
    p = Path(info["path"])
    backup = out/BACKUP
    need(p.parent==root and p.resolve()==p and backup.resolve()==backup,"回滚路径异常")
    raw = backup.read_bytes()
    need(hashlib.sha256(raw).hexdigest()==info["backup_sha256"],"备份已改变")
    staged = out/"staged/draft_meta_info.json"
    need(staged.resolve()==staged and hashlib.sha256(staged.read_bytes()).hexdigest()==
         info["staged_sha256"][staged.name],"留存元数据已变化")
    meta = json.loads(staged.read_bytes())
    need(Path(meta["draft_fold_path"])==p,"草稿路径不匹配")
    with locked(root):
        replace(root,append(root,raw,meta),raw)
    return dict(index_restored=True,draft_preserved=str(p))
