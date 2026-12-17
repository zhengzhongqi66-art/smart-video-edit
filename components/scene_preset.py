"""Reusable kinetic title. Generate only the local stationery; motion lives in scene data."""
import argparse
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from components import canvas as c
from components.scene import FX, KINDS, POSE, CURVES
import pipeline as p


INK, PAPER, HOT = "#18201f", "#f4f0e5", "#ff491f"


def disc():
    y,x = np.mgrid[-450:450,-450:450].astype(np.float32)
    r = np.hypot(y,x)
    a = np.arctan2(y,x)
    sheen = np.maximum(0,np.cos(2*a+1.1))
    grain = np.random.default_rng(27).normal(0,2,r.shape)
    value = 18+sheen**5*29+sheen**32*12+grain+5*np.sin(r*1.55)
    im = Image.fromarray(np.uint8(np.clip(value[...,None]+[0,5,6],0,255)))
    d = ImageDraw.Draw(im)
    for rad in (448,444,437,430,425,370,367,310,307,255,252,201,193):
        d.ellipse((450-rad,450-rad,450+rad,450+rad),outline="#080c0f",width=3)
        d.arc((451-rad,451-rad,449+rad,449+rad),280,360,fill="#a1a5a4",width=1)
    for j in range(120):
        angle = math.pi*j/60
        co,si = math.cos(angle),math.sin(angle)
        rad = 405 if j%5==0 else 416
        d.line([450+420*co,450+420*si,450+rad*co,450+rad*si],PAPER if j%5==0 else "#808380",2)
    c.circ(im,450,450,177,HOT)
    c.circ(im,450,450,163,None,INK,2)
    for j in range(12):
        x0 = 330+j*12
        d.line((x0,404,x0+62,306),INK,5)
    c.text(im,"S  /  01",450,530,38,INK,900,.5)
    c.circ(im,450,450,15,INK)
    c.circ(im,450,450,8,PAPER)
    c.circ(im,450,84,25,HOT)
    return im


def paper(w,h):
    rng = np.random.default_rng(4)
    grain = rng.normal(0,2,(h,w,1))
    im = Image.fromarray(np.uint8(np.clip(grain+[244,240,229],0,255)))
    for x in (62,w-62):
        for y in (62,h-62):
            c.line(im,x-10,y,x+10,y,INK,2)
            c.line(im,x,y-10,x,y+10,INK,2)
    return im


def title_segment(title, subtitle, portrait=False):
    """All motion, including the stacked effects, is portable plain project data."""
    w,h = (1080,1920) if portrait else (1920,1080)
    x,y = (140,1150) if portrait else (138,288)
    cx,cy = (540,550) if portrait else (1370,536)
    pulse = [[0,0,"hold"]]
    for i in (25,50,66,90,114):
        pulse.extend([[i-4,0,"quick"],[i,1,"smooth"],[i+10,0,"hold"]])
    drive = dict(beat=pulse, arrive=[[0,0,"quick"],[24,1]],
                 turn=[[0,-97,"settle"],[25,12],[89,152,"quick"],[114,310],[143,360]])

    def link(key, mul=1, add=0):
        return dict(bind=key,mul=mul,add=add)

    layers = [dict(kind="media",name="paper",src="paper")]
    nodes = {}
    groups = dict(
        deck=dict(pivot=[cx,cy],x=link("arrive",-360,360),scale=link("beat",.055,1),
                  effects=[dict(kind="shadow",color=INK,radius=24,y=30,amount=.38)]),
        rotor=dict(parent="deck",pivot=[cx,cy],rotate=link("turn")),
        copy=dict(pivot=[x,y+160],y=link("arrive",-80,80)))
    def add(name, layer, **props):
        layers.append(dict(layer,name=name))
        nodes[name]=props

    add("vinyl",dict(kind="media",src="disc",decor=True,radius=405,
                     box=[cx-405,cy-405,810,810]),parent="rotor")
    add("pin",dict(kind="media",src="hot",decor=True,radius=20,
                   box=[cx-20,cy-421,40,40]),parent="rotor",
        y=link("beat",-30),scale=link("beat",.42,1),
        effects=[dict(kind="tint",color=PAPER,amount=link("beat")),
                 dict(kind="glow",color=HOT,amount=link("beat",3),radius=14)])

    def label(text,box,size,weight=800,color=INK,rise=0):
        return dict(kind="reveal",box=box,text=text,size=size,weight=weight,color=color,rise=rise)

    add("edition",label("S T U D I O     /     0 1", [x+6,y-90,660,54],32,740),parent="copy",
        x=link("arrive",80,-80))
    add("headline",label(title,[x-8,y,775,342],355,940),parent="copy",
        scale=link("beat",.038,1),pivot=[x,y+175],
        effects=[dict(kind="blur",radius=link("arrive",-10,10)),
                 dict(kind="tint",color=HOT,amount=link("beat",.92))])
    add("caption",label(subtitle,[x+3,y+355,770,78],54,680,rise=21),parent="copy")
    add("rule",dict(kind="media",src="ink",decor=True,box=[x+4,y+475,740,3]),
        parent="copy",pivot=[x+4,y+475],sx=link("arrive",.995,.005))
    for j,k in enumerate((.24,.58,.9,.5,.8,.4,.63,.2,.76,.95,.5,.38,.9,.3,.8,.48)):
        left = x+4+j*23
        add("bar"+str(j),dict(kind="media",src="hot",decor=True,box=[left,y+507,14,86]),
            parent="copy",pivot=[left,y+550],sy=link("beat",k*.84,.14+k*.18))
    add("tag",label("MOTION    STUDIES",[x+402,y+522,348,52],33,780),parent="copy",
        opacity=link("arrive"))
    return dict(id="signal",label=title,frames=144,layers=layers,
                scene=dict(controls=drive,groups=groups,nodes=nodes))


def build(project,title,subtitle,portrait,preset="signal"):
    from director import project_folder
    folder = project_folder(project)
    p.need(not folder.exists(),"只建立新场景，不覆盖旧工程")
    canvas = [1080,1920,24] if portrait else [1920,1080,24]
    if preset=="amber":
        from components.amber_preset import build as amber
        seg,art=amber(title,subtitle,portrait)
    elif preset=="orbit":
        from components.orbit_preset import build as orbital
        seg,art=orbital(title,subtitle,portrait)
    else:
        seg=title_segment(title,subtitle,portrait)
        art=dict(paper=paper(*canvas[:2]),disc=disc(),hot=Image.new("RGB",(32,32),HOT),
                 ink=Image.new("RGB",(32,32),INK))
    folder.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        stage = Path(temp)/"draft"
        stage.mkdir()
        assets = {}
        for name,im in art.items():
            file = stage/(name+".png")
            im.save(file)
            assets[name]=dict(path=file.name,role="source",confirmed=True)
        proj = dict(schema=1,type="intro",title=title,assets=assets,canvas=canvas,accent=HOT,
                    segments=[seg],audio=None,visual_only=True)
        p.save(stage/"project.json",proj)
        p.bind(stage,proj)
        p.plan(stage,proj)
        p.plan(stage,proj,clean=True)
        p.need(not folder.exists() and p.read(stage/"project.json")==proj,"场景预检冲突")
        stage.rename(folder)
    return dict(project=project,segment=seg["id"],frames=seg["frames"],canvas=canvas,
                controls=list(seg["scene"]["controls"]),rendered=False,visual_only=True)


def cli(argv):
    ap = argparse.ArgumentParser(prog="director.cmd skill scene",allow_abbrev=False)
    ap.add_argument("--project",type=p.ident)
    ap.add_argument("--preset",choices=("signal","orbit","amber"),default="signal")
    ap.add_argument("--title")
    ap.add_argument("--subtitle")
    ap.add_argument("--portrait",action="store_true")
    a = ap.parse_args(argv)
    if a.project:
        title,sub=("逐光","穿过夜色，抵达晨光。") if a.preset=="orbit" else ("同频","一个信号，整组联动。")
        if a.preset=="amber":
            title,sub="暮金","琥珀入夜，木香渐深。"
        result=build(a.project,a.title if a.title is not None else title,
                     a.subtitle if a.subtitle is not None else sub,a.portrait,a.preset)
    else:
        p.need(not argv,"建档需要新的项目 ID")
        from components.scene_fx import BLENDS,MASKS
        result=dict(layers=sorted(KINDS), properties=list(POSE), curves=["linear","hold",*CURVES],
                    presets=["signal","orbit","amber"],controls=["keyframes","spring"],blend=BLENDS,
                    optics=["camera","plane","shutter"],emitters=["dust","jet","burst"],
                    mask=MASKS,animation=["follow","draw","morph","letters"],
                    effects={k:list(v) for k,v in FX.items()},preset="signal",clock="segment_frame")
    print(json.dumps(result,ensure_ascii=False))
    return 0
