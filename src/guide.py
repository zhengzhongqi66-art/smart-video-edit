"""Compile task → action → evidence → next step. No app logic or user credentials."""
from explainer import _fields, _seconds, _text, _source, _sound, _file
from pipeline import digest, need, read, media_info, probe
from fractions import Fraction


def _evidence(spec, base, assets, sid, seconds):
    _fields(spec,"path confirmed redacted report crop start")
    ref,path=_source(assets,base,sid+"_screen",spec,True)
    proof=read(_file(base,spec["report"],{".json"}))
    info=media_info(path)
    streams=probe(path)["streams"]
    need(len(streams)==1 and streams[0]["codec_type"]=="video" and info["duration"]
         and streams[0].get("nb_frames") and int(streams[0]["nb_frames"])==proof["verified_frames"]
         and abs(float(Fraction(streams[0]["avg_frame_rate"]))-proof["canvas"][2])<.00001,
         "证据的实际轨道、帧数或时基不符")
    need(proof.get("schema")=="allowlist/v1" and proof.get("output_sha256")==digest(path)
         and info["dims"]==proof["canvas"][:2] and info["audio"] is None
         and proof["verified_frames"]==round(info["duration"]*proof["canvas"][2]),
         "实录只用已逐帧核验的无声遮挡副本")
    crop=spec["crop"]
    need(isinstance(crop,list) and len(crop)==4 and all(type(x) is int for x in crop),
         "请提供已确认的操作区域")
    start=_seconds(spec["start"])
    need(start+seconds<=info["duration"]+.0001,"摘录时长不够")
    return dict(kind="media",src=ref,start=start,fit="contain",crop=crop,
                box=[850,428,912,217],radius=12)


def compile_walkthrough(brief,base):
    _fields(brief,"approved format title goal steps outcome")
    need(brief.get("approved") is True,"未确认试剪范围")
    title=_text(brief["title"],23)
    goal=_text(brief["goal"],26)
    steps=brief["steps"]
    need(isinstance(steps,list) and 3<=len(steps)<=10,"操作教程需要 3–10 个完整动作")
    outcome=brief["outcome"]
    need(outcome in ("setup","result"),"要区分配置讲解与实测结果")
    fps=30
    accent="#8CF2C6"
    assets={}
    project=dict(schema=1,type="tutorial",title=title,goal=goal,canvas=[1920,1080,fps],
                 accent=accent,assets=assets,segments=[],parent=None,outcome=outcome,
                 review_needed=["操作顺序与实录是否相符","能否独立照做"])
    if outcome=="setup":
        project["review_needed"].append("仅配置与示意，不证明实际结果")
    for i,s in enumerate(steps,1):
        _fields(s,"action detail hint kind prompt context screen sound seconds")
        action=_text(s["action"],12)
        detail=_text(s["detail"],18)
        hint=_text(s["hint"],32)
        context=_text(s["context"],27)
        kind=s["kind"]
        need(kind in ("chat","file","code","proof"),"不支持的演示方式")
        need(("screen" in s)==(kind=="proof") and ("prompt" in s)==(kind!="proof"),
             "操作实录与文字示意必须分开")
        secs=_seconds(s["seconds"])
        need(3<=secs<=25,"保证实际阅读时间")
        n=round(secs*fps)
        sid=f"act{i:02}"
        layers=[]
        def text(name,value,box,size,color="#F4F8F6",at=0,style="reveal",rise=12,weight=680,align=0):
            layers.append(dict(kind=style,name=sid+"_"+name,text=value,size=size,color=color,
                         box=box,at=[at,n],weight=weight,rise=rise,align=align,min_size=26))
        def panel(skin,box,color,rise=0,**opts):
            layers.append(dict(kind="panel",skin=skin,box=box,color=color,rise=rise,**opts))
        seg=dict(id=sid,label=action,frames=n,bg="#0B151D",layers=layers)
        # Keep navigation and goal fixed. The current action and its evidence change together.
        panel("track",[104,73,1712,10],"#2B3F44",steps=len(steps),index=i)
        text("brand",title,[104,114,900,60],37,accent,rise=0)
        text("goal",goal,[969,114,846,60],33,"#B5C8CF",rise=0,align=1)
        text("index",f"{i:02}    /    {len(steps):02}",[106,306,474,68],44,accent,rise=0)
        text("action",action,[98,407,662,137],100,weight=840)
        text("detail",detail,[105,581,650,88],53,"#CFDFE3",at=6,weight=510)
        panel(kind,[799,257,1016,507],"#172731",rise=9)
        text("context",context,[848 if kind=="chat" else 964,282,795,62],36,
             accent,at=5,rise=9)
        picture=None
        if kind=="proof":
            picture=_evidence(s["screen"],base,assets,sid,n/fps)
            layers.append(picture)
            seg["clean_layers"]=[dict(picture)]
            text("source","录屏局部  /  已脱敏",[849,663,889,55],29,"#BDD1D7",at=8,weight=500)
        else:
            prompt=_text(s["prompt"],36)
            isfile=kind=="file"
            left=1001 if isfile else 850
            dur=min(round(n*.44),max(12,len(prompt)*3))
            text("prompt",prompt,[left,423,1758-left,107],62,at=13,style="reveal" if isfile else "type",
                 rise=16 if isfile else dur,weight=680)
            desc={"chat":"对话示意","file":"文件示意","code":"填写示意  /  圆点代表隐藏内容"}
            text("source",desc[kind],[851,642,773,70],31,"#AFC5CB",at=13,weight=530)
        panel("rail",[104,854,1712,131],"#132B2A",edge="#284941")
        text("hint",hint,[190,872,1588,90],51,accent,at=14,rise=16,weight=620)
        if "sound" in s:
            seg["sound"]=_sound(s["sound"],base,assets,sid,picture,fps)
        project["segments"].append(seg)
    if outcome=="result":
        need(steps[-1]["kind"]=="proof","没有结果实录，不能当完成演示")
    return project
