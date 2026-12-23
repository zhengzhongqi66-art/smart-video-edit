"""Filter real files first; group popularity only compares peers. No network access."""
import argparse
import json
from math import ceil
from uuid import uuid4
from . import typefaces as tf
from .font_ranking import CATEGORIES, SUBSETS

ROLES = ("title", "lyric", "caption", "body", "number", "credit")
SCRIPTS = {"sc": "简中", "tc": "繁中", "hk": "港式", "latin": "拉丁", "jp": "日文"}
TYPES = {"sans": "无衬线", "serif": "衬线", "handwriting": "手写", "display": "装饰", "mono": "等宽"}


def select(text, *, script=None, category=None, role=None, faces=None, weight=None,
           thin=False, top=None, size=52, box=None, vertical=False, tracking=0,
           prefer=None, pair_with=None, relation="echo", strict_role=False):
    from . import canvas
    if not (0 < len(text) <= 100 and text.strip() and text.isprintable()):
        raise ValueError("请输入 1–100 个可见字符")
    if not 12 <= size <= 128 or (box and min(box) <= 0):
        raise ValueError("字号范围 12–128，文字框宽高须为正数")
    if top is not None and top < 1:
        raise ValueError("同类名次从 1 开始")
    if tracking and (not vertical or not 0<=tracking<=size*2):
        raise ValueError("字距仅用于直排，取值为 0 到两倍字号")
    if weight is not None and (thin or not 1 <= weight <= 1000):
        raise ValueError("指定真实字重 1–1000，不能与细体筛选混用")
    library = tf.catalogue()
    if strict_role and not role:raise ValueError("严格用途须明确指定用途")
    if role and role not in ROLES:raise ValueError("未知文字用途")
    if relation not in ("echo","contrast") or (relation=="contrast" and not pair_with):
        raise ValueError("对比搭配须指定主字")
    if faces and set(faces) - library.keys():
        raise ValueError("未知字体 ID：" + ", ".join(sorted(set(faces) - library.keys())))
    rows, excluded = [], {}
    for face in dict.fromkeys(faces or library):
        item = library[face]
        if not faces and not tf.configured(face):continue
        rank = item.get("ranking")
        if script == "zh" and item["script"] not in ("sc","tc","hk"):
            continue
        if script not in (None, "zh", item["script"]) or category not in (None, item["category"]):
            continue
        if strict_role and role not in item["roles"]:
            continue
        if top and (not rank or rank["rank"] > top):
            continue
        lo, hi = item["weights"]
        chosen = weight if weight is not None else min(hi, max(lo, 200 if thin else 400))
        if not lo <= chosen <= hi or (thin and chosen > 300):
            excluded[face] = f"没有指定字重，原件为 {lo}–{hi}"
            continue
        try:
            # A second request in a warm process must still reject a replaced file or license.
            tf.checked(face)
            absent = tf.missing(face, text)
            if absent:
                excluded[face] = "缺字：" + absent
                continue
            settings = dict(font=face, weight=chosen, size=size)
            if vertical:
                from .vertical import measure
                settings.update(kind="column",tracking=tracking)
                bounds = list(measure(dict(settings,text=text))[:2])
            else:
                font = canvas.font(size, chosen, face)
                l,t,r,b = font.getbbox(text)
                # Native one-line reveal: glyph padding, cursor reserve and 90% line height.
                bounds = [r-l+4+10,ceil((b-t+4)/.9)]
            if box and (bounds[0]>box[0] or bounds[1]>box[1]):
                excluded[face] = f"原字号需要 {bounds[0]}×{bounds[1]} px"
                continue
        except (ValueError, OSError) as exc:
            excluded[face] = str(exc)
            continue
        rows.append(dict(id=face, name=item["name"], script=item["script"], category=item["category"],
                         roles=item["roles"], style=item["style"], weight=chosen, size=size,
                         weights=item["weights"], bounds=bounds, settings=settings,
                         ranking=rank, license=item["license"]))
    if not faces:
        rows.sort(key=lambda x:(list(SUBSETS).index(x["script"]), list(TYPES).index(x["category"]),
                                (x["ranking"] or {}).get("rank", 10**6),x["id"]))
    from .font_affinity import rank
    rank(rows,text,prefer,role,pair_with,relation)
    return dict(text=text, vertical=vertical, available=rows, excluded=excluded)


def group_label(row):
    rank = row["ranking"]
    place = f'{rank["rank"]}/{rank["total"]}' if rank else "补充"
    return f'{SCRIPTS[row["script"]]} · {TYPES[row["category"]]}   {place}'


def column_sheet(page, text):
    from PIL import Image, ImageDraw
    from . import canvas as c, vertical
    ink,paper,gold = "#12272C","#F5F0E5","#F5C076"
    cell=max(248,2*max(row["bounds"][0] for row in page)+64)
    w,h=cell*len(page),max(row["bounds"][1] for row in page)+80
    sheet=Image.new("RGB",(w,190+h),ink)
    pen=ImageDraw.Draw(sheet)
    c.text(sheet,"直排对照   /   "+str(page[0]["size"])+" px",20,38,22,gold,550)
    for i,row in enumerate(page):
        left=i*cell
        pen.rectangle((left+cell//2,80,left+cell-1,79+h),fill=paper)
        for j,col in enumerate((paper,ink)):
            layer=dict(row["settings"],text=text,color=col,box=[left+j*(cell//2),80,cell//2,h])
            vertical.paint(sheet,layer,0,gold,1)
        c.text(sheet,row["name"],left+16,h+117,21,paper,580,limit=cell-32)
        c.text(sheet,row["id"]+"   W"+str(row["weight"]),left+16,h+157,16,gold,450,limit=cell-32)
    return sheet


def specimens(report):
    """Both polarities, cropped to the same native size. Page breaks never split a row."""
    from PIL import Image, ImageDraw
    from . import canvas as c
    folder = tf.ROOT/"work"/"typeproofs"
    if folder.resolve() != folder:
        raise ValueError("字样目录不能重定向")
    folder.mkdir(parents=True,exist_ok=True)
    rows = report["available"]
    token = uuid4().hex
    paths = []
    if report["vertical"]:
        for first in range(0,len(rows),6):
            sheet=column_sheet(rows[first:first+6],report["text"])
            dest=folder/f"{token}-{first//6+1:02d}.png"
            with dest.open("xb") as fp:
                sheet.save(fp,"PNG")
            paths.append(str(dest))
        return paths
    for first in range(0,len(rows),8):
        page = rows[first:first+8]
        size = page[0]["size"]
        height = max(128, max(r["bounds"][1] for r in page)+36)
        width, label, half = 1728, 368, 680
        ink, paper, gold = "#12272C", "#F5F0E5", "#F5C076"
        sheet = Image.new("RGB",(width,110+height*len(page)+58),ink)
        pen = ImageDraw.Draw(sheet)
        c.text(sheet,"字体对照",30,39,34,paper,700)
        c.text(sheet,"FONT PROOF    /    "+str(first//8+1).zfill(2),32,82,16,gold,500)
        c.text(sheet,"暗底  /  浅色字",label+22,58,23,paper,450)
        c.text(sheet,"亮底  /  深色字",label+half+22,58,23,paper,450)
        c.text(sheet,f"{size} px",width-32,58,27,gold,570,1)
        for i,row in enumerate(page):
            y=110+i*height
            mid=y+height/2
            pen.rectangle((label+half,y,width-1,y+height-1),fill=paper)
            pen.rectangle((0,y,label-1,y+height-1),fill="#18343A")
            c.text(sheet,row["name"],30,mid-33,23,paper,600,limit=label-54)
            c.text(sheet,row["id"],31,mid,17,"#ABC5C3",430,limit=label-54)
            c.text(sheet,group_label(row),30,mid+34,17,gold,440,limit=230)
            scaled=row["bounds"][0]-10>half-42
            c.text(sheet,("缩略  " if scaled else "")+"W"+str(row["weight"]),label-22,mid+34,17,gold,560,1)
            for j,col in enumerate((paper,ink)):
                c.text(sheet,report["text"],label+half*j+22,mid,size,col,row["weight"],
                       limit=half-42,face=row["id"])
            c.line(sheet,0,y,width-1,y,"#486267",1)
        c.text(sheet,"名次仅在同语种、同类别内比较    /    W 为实际字重    /    过长样字标为「缩略」",30,sheet.height-29,17,"#BCD2CC",440)
        dest=folder/f"{token}-{first//8+1:02d}.png"
        with dest.open("xb") as fp:
            sheet.save(fp,"PNG")
        paths.append(str(dest))
    return paths


def cli(args):
    p = argparse.ArgumentParser(description="本机选字、缺字与真实字重核对",allow_abbrev=False)
    p.add_argument("--text",default="等你下课")
    p.add_argument("--script",choices=[*SUBSETS,"zh"])
    p.add_argument("--category",choices=list(CATEGORIES.values()))
    p.add_argument("--role",choices=ROLES,help="优先推荐用途，不排除其他字体")
    p.add_argument("--strict-role",action="store_true",help="仅在明确要求时严格限制原清单角色")
    p.add_argument("--prefer",action="append",help="气质、用途或笔形；可重复或逗号分隔，只调排序")
    p.add_argument("--pair-with",help="主字 ID；评估当前文案的可用搭配")
    p.add_argument("--relation",choices=("echo","contrast"),default="echo")
    p.add_argument("--face",dest="faces",action="append",help="指定一个清单 ID，可重复")
    p.add_argument("--size",type=int,default=52)
    p.add_argument("--box",nargs=2,type=int,metavar=("WIDTH","HEIGHT"),help="原字号单行或单列可用像素")
    p.add_argument("--vertical",action="store_true",help="按直排文字层实际排布测量")
    p.add_argument("--tracking",type=int,default=0,help="直排字距（像素）")
    p.add_argument("--top",type=int,help="只取同组前 N 名，不用补充款凑数")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--thin",action="store_true",help="原件支持 ≤300，优先试 200")
    g.add_argument("--weight",type=int)
    p.add_argument("--specimen",action="store_true")
    p.add_argument("--json",action="store_true")
    options = vars(p.parse_args(args))
    make, structured=options.pop("specimen"),options.pop("json")
    report=select(**options)
    report["sheets"]=specimens(report) if make and report["available"] else []
    if structured:
        print(json.dumps(report,ensure_ascii=False))
    else:
        for row in report["available"]:
            print(row["id"],row["name"],row["style"],group_label(row),row["license"],
                  f'W{row["weight"]}',"覆盖完整", " ".join(row["affinity"]["matched"]))
        for face,reason in report["excluded"].items():
            print(face,reason)
        for path in report["sheets"]:
            print(path)
        if not report["available"]:
            print("没有同时满足条件的字体，未自动替换。")
    return 0 if report["available"] else 1
