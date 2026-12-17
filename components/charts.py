"""Self-contained chart layers. Reveal the scale, never invent intermediate readings."""
import csv
from io import StringIO
import hashlib
import math
from pathlib import Path

from PIL import Image
from components import canvas as c
from pipeline import key, need


def dataset(rows, origin):
    data = dict(rows=rows, origin=origin)
    return dict(data, fingerprint=key(data))


def from_csv(name):
    from pipeline import local
    path = local(Path.cwd(), name)
    need(path.suffix.lower()==".csv" and path.stat().st_size<=65536, "仅限小型本地 CSV")
    raw = path.read_bytes()
    try:
        items = list(csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True))
    except csv.Error as err:
        raise ValueError("CSV 引号或分隔符有误") from err
    need(items and items[0]==["label","value"] and all(len(r)==2 for r in items), "表头须为 label,value")
    return dataset([[label.strip(),float(v)] for label,v in items[1:]],
                   dict(file=path.name, sha256=hashlib.sha256(raw).hexdigest()))


def comparison(project, versions):
    from director import project_folder
    from delivery import verify
    from receipt import describe
    from pipeline import digest
    folder = project_folder(project)
    need(len(versions)==2 and versions[0]!=versions[1], "需要两个不同的明确版本")
    rows, sources = [], []
    for label,ver in zip(["首次","复测"],versions):
        audit = verify(folder,ver)
        report = describe(folder,ver)
        need(report["usage_detail"]["status"]=="measured","缺少可核实的本机计时记录")
        signature = [digest(folder/"versions"/ver/"project.json"), report["variant"],
                     report["only"],report["frames"],report["canvas"],report["motion_mode"]]
        if rows:
            need(signature==first, "项目快照、时钟或渲染范围不同，不作同口径对比")
        first = signature
        need(not report["reused"] and report["redrawn"],"不混用缓存命中和重绘耗时")
        rows.append([label,report["usage"]["elapsed_s"]])
        sources.append(dict(version=ver,sha256=audit["sha256"]))
    return dataset(rows,dict(project=project,versions=sources,scope=first,metric="elapsed_s"))


def validate(layer):
    data = layer["data"]
    rows = data["rows"]
    need(isinstance(rows,list) and 2<=len(rows)<=6 and data["origin"] and
         data["fingerprint"]==key(dict(rows=rows,origin=data["origin"])), "数据条数或快照指纹异常")
    need(layer.get("style","bars") in ("bars","line"),"图表类型不支持")
    def short(s,n):
        return isinstance(s,str) and s.strip() and s.isprintable() and len(s)<=n
    need(short(layer["title"],18) and short(layer["unit"],4) and short(layer["note"],32), "标题、单位或数据说明无效")
    for label,v in rows:
        need(short(label,8) and type(v) in (int,float) and 0<=v<=1e9 and math.isfinite(v),
             "图表需要短标签和非负有限值")
    need(len({label for label,v in rows})==len(rows),"数据标签重复")
    need(type(layer.get("digits",2)) is int and 0<=layer.get("digits",2)<=4,"小数位越界")


def state(layer,i,n):
    rows=layer["data"]["rows"]
    peak=max(v for _,v in rows)
    points=[]
    for j,(label,value) in enumerate(rows):
        t=c.sat((i/max(n-1,1)-.05-j*.4/(len(rows)-1))/.25)
        if layer.get("style")=="line":
            t=c.sat((i/max(n-1,1)-.05)*len(rows)/.68-j)
        fill=1-(1-t)**3
        points.append(dict(label=label,value=value,ratio=value/(peak or 1),
                           reveal=fill,display=(f"{value:.{layer.get('digits',2)}f}"+layer["unit"]) if t==1 else None))
    return dict(title=layer["title"],data=layer["data"]["fingerprint"],origin=layer["data"]["origin"],
                points=points,unit=layer["unit"],maximum=peak)


def raster(layer,i,n,w,h,accent):
    ink, muted, base, grid = "#112d37","#47666c","#f4f2e9","#d7e0d9"
    im=Image.new("RGB",(w,h),base)
    info=state(layer,i,n)
    pts=info["points"]
    size=min(w/1.55,h)
    def text(s,x,y,fs,col=ink,weight=700,ax=0,limit=.83):
        c.text(im,s,w*x,h*y,max(5,round(fs*size)),col,weight,ax,limit=max(1,round(limit*w)))
    def line(x,y,u,v,color,stroke=.002):
        c.line(im,x*w,y*h,u*w,v*h,color,max(1,round(stroke*size)))
    text("DATA   /   "+str(len(pts)).zfill(2),.07,.085,.031,muted,800)
    text("单位   "+layer["unit"],.93,.085,.031,muted,700,1,.4)
    line(.07,.14,.93,.14,ink)
    text(layer["title"],.067,.235,.078)
    line(.07,.87,.93,.87,grid)
    text(layer["note"],.07,.923,.031,muted,540)
    if layer.get("style","bars")=="bars":
        step=.5/len(pts)
        for j,p in enumerate(pts):
            y=.34+step*(j+.5)
            text(p["label"],.07,y,min(.05,step*.46),limit=.145)
            x=.24
            width=.465
            for length,col in [(1,grid),(p["ratio"]*p["reveal"],accent if j==len(pts)-1 else ink)]:
                if length:
                    ht=step*.45
                    c.box(im,x*w,(y-ht/2)*h,length*width*w,ht*h,0,col)
            text(p["display"],.93,y,min(.054,step*.51),ink,800,1,.2)
    else:
        last=None
        step=.73/(len(pts)-1)
        for y in (.42,.57,.72):
            line(.135,y,.865,y,grid)
        for j,p in enumerate(pts):
            x=.135+j*step
            y=.72-.3*p["ratio"]
            text(p["label"],x,.79,.032,muted,640,.5,min(.2,step*.9))
            t=p["reveal"]
            if last and t:
                u,v=last
                line(u,v,u+(x-u)*t,v+(y-v)*t,ink,.006)
            if t==1:
                c.circ(im,x*w,y*h,max(2,size*.014),accent)
                text(p["display"],x,y-.055,.04,ink,800,.5,min(.2,step*.9))
            last=x,y
    return im
