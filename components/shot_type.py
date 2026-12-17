"""Independent kinetic type studies: glyph, word, line, label and phrase clocks."""
from components.shotpaint import (D,F,L,R,B,V,T,c,go,span,sat,pop,word,stamp,blend,solid,
                                  fit,np,Image,ImageFilter,ImageDraw,sin,pi)


def _run(im,s,x,y,size,limit,t,mode,accent,foreground=None):
    units = s.split() if foreground is None and mode!="split" and len(s.split())>1 else list(s)
    gap=round(size*(.16 if len(units)<len(s) else .014))
    gs=[word(v,size,accent if mode=="paper" and j==len(units)-1 else (foreground or (D if mode=="paper" else F)))
        for j,v in enumerate(units)]
    scale=min(1,limit/(sum(g.width for g in gs)+gap*(len(gs)-1)))
    gs=[c.re(g,g.width*scale,g.height*scale) for g in gs]
    gap*=scale
    total=sum(g.width for g in gs)+gap*(len(gs)-1)
    pos=x-total/2
    if mode=="split":
        c.line(im,pos,y+.74*size*scale,pos+total*go(t,.05,.68),y+.74*size*scale,accent,5)
    for j,g in enumerate(gs):
        start=.36*j/max(1,len(gs)-1)
        p=go(t,start,start+.27)
        center=pos+g.width/2
        if p>0:
            if mode=="blur":
                delta=round((1-p)*size*.105*scale)
                if delta:
                    pad=delta*3
                    m=Image.new("RGBA",(g.width+2*pad,g.height+2*pad))
                    m.paste(g,(pad,pad))
                    g2=m.filter(ImageFilter.GaussianBlur(delta))
                else:g2=g
                stamp(im,g2,center,y+(1-p)*g.height*.42,p)
            elif mode=="paper":
                z=1+.26*(1-p)
                if j==len(gs)-1:
                    g2=Image.new("RGBA",(g.width+round(g.height*.22),g.height))
                    g2.paste(g,(0,0))
                    g2=g2.transform(g2.size,Image.Transform.AFFINE,(1,.15,-.15*g.height,0,1,0),Image.Resampling.BICUBIC)
                else:g2=g
                stamp(im,c.re(g2,g2.width*z,g2.height*z),center,y,p)
            else:
                dh=round(g.height*1.12*(1-pop(t,start,start+.33)))
                crop=g.crop((0,max(0,-dh),g.width,min(g.height,g.height-dh))) if abs(dh)<g.height else None
                if crop:stamp(im,crop,center,y+dh/2)
        pos+=g.width+gap
    if mode=="paper":
        c.line(im,x-total*.5,y+size*.68,x-total*.5+total*.36*go(t,.59,.82),y+size*.68,foreground or D,8)


def braces(im,s,x,y,size,limit,t,fg,accent,margin=58):
    m=word(s,size,fg,limit=limit)
    e=pop(t,.08,.56);dx=round((m.width*.5+32*margin/58)*e)
    if dx>0:
        crop=m.crop((max(0,m.width//2-dx),0,min(m.width,m.width//2+dx),m.height))
        stamp(im,crop,x,y)
    for sign,ch in [(-1,"{"),(1,"}")]:
        stamp(im,word(ch,size*(.52+.86*e),accent),x+sign*(dx+margin),y)


def draw(im,l,t,i,n,A,a,b):
    k=l["shot"];s=l.get("text","");items=l.get("items",[])
    w,h=im.size;u=min(w,h);x,y=w/2,h/2
    size=round(u*.18);limit=w*.82
    if k=="blur-slide":
        _run(im,s,x,y,size,limit,t,"blur",A)
    elif k=="split-text-stagger":
        _run(im,s,x,y,size,limit,t,"split",A)
    elif k=="paper-title-card":
        im.paste("#f1ead6",(0,0,w,h))
        for j in range(0,h,52):c.line(im,0,j,w,j,"#e1dbc9",1)
        _run(im,s,x,y,size,limit,t,"paper","#bc402c")
    elif k=="brace-expand":
        braces(im,s,x,y,size,w*.65,t,F,A)
    elif k=="glitch-cycle":
        phase=min(t*4,3.999);s=items[int(phase)];z=phase%1
        amount=1-min(go(z,0,.27),1-go(z,.82,1)) if int(phase)<3 else 1-go(z,0,.27)
        cell=min(size,limit/len(s))
        for j,ch in enumerate(s):
            pos=x+cell*(j-(len(s)-1)/2)
            if ((j*31+i*17)%97)/97<amount:
                ch="X$@#/01?"[(i+j*5)%8]
                for sign,col in [(-1,R),(1,B)]:
                    c.text(im,ch,pos+sign*13,y+sign*7,cell*.92,col,850,.5)
            c.text(im,ch,pos,y,cell*.92,F,850,.5)
        if amount>.35:
            sy=round(y+cell*((i%7)/8-.42))
            im.paste(im.crop((0,sy,w,sy+10)),(24,sy))
    elif k=="gradient-word-sweep":
        m=word(s,size,F,limit=limit);mw,mh=m.size
        v=np.arange(mw)/mw
        head=span(t,.08,.76)*1.4-.1
        cols=np.array([[85,207,255],[166,113,255],[255,92,155],[255,214,124]])
        gradient=np.stack([np.interp(v,np.linspace(0,1,4),row) for row in cols.T],axis=1)
        energy=np.clip((head-v)*25,0,1)[:,None]
        gleam=np.exp(-((head-v)/.066)**2)[:,None]
        rgb=26+energy*(gradient-26)*(.95+.05*sin(20*t))+gleam*115
        ray=Image.fromarray(np.clip(rgb,0,255).astype("uint8")[None,:,:]).resize(m.size)
        ray.putalpha(m.getchannel(3))
        glow=Image.new("RGBA",(mw+130,mh+130));glow.paste(ray,(65,65))
        stamp(im,glow.filter(ImageFilter.GaussianBlur(19)),x,y,.82)
        stamp(im,ray,x,y)
    elif k=="marker-underline-title":
        im.paste("#fff5dd",(0,0,w,h))
        m=word(s,size,D,limit=limit)
        stamp(im,m,x,y-28+90*(1-pop(t,0,.3)),go(t,0,.16))
        p=go(t,.29,.68)
        for j in range(round(215*p)):
            q=j/215
            xx=x+m.width*(q-.5)
            yy=y+m.height*.55+22-28*q+sin(j*.4)*2
            c.line(im,xx,yy,xx+8,yy+18+8*sin(q*pi)+j%5,R,round(m.width/205)+4)
    elif k=="pill-slot-cycle":
        fs=min(146,w/(len(s)+max(map(len,items))+2))
        stem=word(s,fs);mw=max(word(v,fs).width for v in items)+64
        height=round(fs*1.38)
        left=round(x+(stem.width+24-mw)/2)
        stamp(im,stem,left-24-stem.width/2,y)
        c.box(im,left,y-height/2,mw,height,height/2,A)
        phase=t*3;idx=min(int(phase),2);q=go(phase-idx,.63,.99) if idx<2 else 0
        strip=solid((mw-36,height-12),A)
        for j in range(idx,min(idx+2,3)):
            g=word(items[j],fs,D);offset=j-idx-q
            if abs(offset)<1:
                stamp(strip,g.filter(ImageFilter.GaussianBlur(4*sin(q*pi))),strip.width/2,strip.height*(.5+offset),1-abs(offset))
        mask=c.mask(*strip.size,height//2)
        im.paste(strip,(left+18,round(y-strip.height/2)),mask)
    elif k=="title-demote-to-label":
        u1=go(t,.3,.67,"smooth");q=go(t,.44,.83)
        if q:
            card=fit(a,w*.86,h*.63);c.place(im,card,x-card.width/2,h*.57-card.height/2+80*(1-q),30,q)
        m=word(s,size*(1-.69*u1),F,limit=limit*(1-.54*u1))
        stamp(im,m,x*(1-u1)+(w*.07+m.width/2)*u1,y*(1-u1)+h*.154*u1,go(t,0,.14))
    elif k=="font-weight-pump":
        f=t*4.0;power=(1-f%1)**3 if t<.99 else 0
        m=word(s,size,F if power<.68 else A,round(340+555*power),limit*.9)
        stamp(im,c.re(m,m.width*(1+.08*power),m.height),x,y)
    elif k=="error-retype":
        old=items[0]
        if t<.52:s=old[:round(len(old)*(go(t,0,.25)-go(t,.37,.51)))]
        else:s=s[:round(len(s)*go(t,.53,.8))]
        m=word(s,size*.82,F,limit=limit) if s else None
        dx=m.width*.5 if m else 0
        if m:stamp(im,m,x,y)
        if i%16<11 or t<.84:c.box(im,x+dx+12,y-size*.4,10,size*.8,2,R)
    else:raise ValueError(k)
