"""Source comparisons, interface choreography and neutral abstract patterns."""
from components.shotpaint import (D,F,L,R,B,V,T,c,sat,span,fit,go,pop,blend,word,stamp,solid,
                                  np,Image,ImageDraw,ImageFilter,pi,sin,cos,hypot)


def draw(im,l,t,i,n,A,a,b):
    k=l["shot"];w,h=im.size;x=w/2;y=h/2;u=min(w,h)
    items=l.get("items",[])
    if k=="before-after-slider-scrub":
        p=1-.96*go(t,.07,.27,"smooth")+.81*go(t,.32,.87,"smooth")
        dx=round(p*w)
        im.paste(a)
        if dx<w:im.paste(b.crop((dx,0,w,h)),(dx,0))
        if 0<dx<w:
            c.line(im,dx,0,dx,h,F,6)
            c.circ(im,dx,y,49,F)
            for side in (1,-1):
                for offset in (1,-1):
                    c.line(im,dx+side*27,y,dx+side*10,y+offset*16,D,6)
    elif k=="chip-grid-single-select-blackout":
        chosen=l.get("selected",2)
        cw=min(375,w*.27);ch=cw*.46
        for j,label in enumerate(items):
            start=.055*j
            q=go(t,start,start+.22)
            cx=x+(j-1 if j<3 else j-3.5)*(cw+26)
            cy=y+(-1 if j<3 else 1)*(ch*.5+12)+44*(1-q)
            active=j==chosen and t>=.53
            z=1+.05*sin(pi*span(t,.54,.7)) if active else 1
            fill=("#8b9099" if i==round(.53*(n-1)) else "#020307") if active else "#303b53"
            c.box(im,cx-cw*z/2,cy-ch*z/2,cw*z,ch*z,33,blend(D,fill,q),A if active else None,4)
            c.text(im,label,cx,cy,round(ch*.36),F,730,.5,q,limit=cw*.84)
    elif k=="contact-shadow-lift":
        rise=go(t,.12,.64,"smooth")
        m=fit(a,w*(.52+.074*rise),h*(.44+.071*rise))
        im.paste("#d9d3c9",(0,0,w,h))
        sw=m.width*(1+rise*.08);sh=m.height*(.85+.11*rise)
        shadow=Image.new("L",(w,h))
        c.box(shadow,x-sw/2,y-sh/2+106,sw,sh,42,round(204-95*rise))
        im.paste(solid(im.size,D),(0,0),shadow.filter(ImageFilter.GaussianBlur(8+38*rise)))
        c.place(im,m,x-m.width/2,y-m.height/2+72-145*rise,38)
    elif k=="tape-scroll-fixed-pointer":
        goal=l["value"];q=.12*go(t,0,.24,"smooth")+.88*pop(t,.25,.87)
        v=goal*q
        c.text(im,str(round(v)),x,y-u*.15,round(.196*u),A,850,.5)
        tick=max(1,round(goal/52));gap=u*.037
        center=int(v/tick)
        for j in range(max(0,center-30),center+31):
            xx=x+(j-v/tick)*gap
            big=j%5==0
            c.line(im,xx,y+60,xx,y+(134 if big else 96),F if big else T,4 if big else 2)
            if big:c.text(im,str(j*tick),xx,y+177,30,F,570,.5,limit=gap*4.5)
        ImageDraw.Draw(im).polygon([(x-20,y+23),(x+20,y+23),(x,y+53)],A)
        c.line(im,x,y+53,x,y+143,A,6)
    elif k=="hashtag-to-pill-materialize":
        s="#"+l["text"];m=word(s,132,F,limit=w*.72)
        if t<.44:
            length=round(len(s)*go(t,0,.37))
            left=x-m.width/2
            dx=m.width if length==len(s) else round(m.width*c.font(132,840).getlength(s[:length])/c.font(132,840).getlength(s))
            if dx:stamp(im,m.crop((0,0,dx,m.height)),left+dx/2,y)
            c.line(im,left+dx+6,y-m.height*.55,left+dx+6,y+m.height*.55,R,12)
        else:
            q=go(t,.63,.91,"smooth");z=1-.56*q
            if q:
                for j in range(3):
                    linew=w*(.8-.12*j)
                    c.box(im,w*.1,h*.5+91*j,linew,23,10,blend(D,"#48576f",q))
            sw=(m.width+125)*z;sh=(m.height+81)*z
            cx=(1-q)*x+q*(.1*w+sw/2);cy=(1-q)*y+q*h*.34
            c.box(im,cx-sw/2,cy-sh/2,sw,sh,sh/2,V)
            c.text(im,s,cx,cy,round(132*z),D,840,.5,limit=m.width*z)
    elif k in ("list-reveal","changelog-scroll-brake"):
        cw=round(min(1050,.81*w));rh=round(min(129,h*.118))
        rolling=k=="changelog-scroll-brake"
        if rolling:
            # A clipped viewport: the final row is the stop, not synthetic duplicate data.
            viewport=solid((cw,rh*4),D)
            off=lambda time: 2*rh*(1-(1-span(time,.06,.84))**3)
            dist=off(t);blur=min(6,abs(off(t-1/n)-dist)*.17)
            for j,label in enumerate(items):
                pos=(j+.5)*rh-dist
                active=j==5 and t>.74
                c.box(viewport,9,pos-rh*.43,cw-18,rh*.86,22,A if active else "#1f2c42")
                c.text(viewport,f"{j+1:02d}",55,pos,38,D if active else B,720)
                c.text(viewport,label,178,pos,54,D if active else F,760,limit=cw-230)
            im.paste(viewport.filter(ImageFilter.GaussianBlur(blur)),(round(x-cw/2),round(y-rh*2)))
            c.line(im,x-cw/2,y-rh*2,x+cw/2,y-rh*2,B,3)
        else:
            for j,label in enumerate(items):
                q=pop(t,j*.101,j*.101+.29)
                if q<=0:continue
                cy=y+(j-2.5)*rh+(1-q)*30+(1-2*t)*29
                z=.8+.2*q
                c.box(im,x-cw*z/2,cy-rh*.415*z,cw*z,rh*.83*z,21,blend(D,"#223146",q))
                c.text(im,f"{j+1:02d}",x-cw*z/2+42,cy,34,A,800,0,q)
                c.text(im,label,x-cw*z/2+146,cy,round(55*z),F,720,0,q,limit=cw*z-178)
    elif k=="radial-wave":
        cols,rows=(17,9) if w>h else (9,17)
        cell=min(w/(cols+2),h/(rows+3))
        for j in range(cols):
            for r in range(rows):
                dx=j-cols//2;dy=r-rows//2
                d=hypot(dx,dy)/hypot(cols//2,rows//2)
                phase=span(t,.38*d,.38*d+.18)
                glow=sin(pi*span(t,.56+.28*(1-d),.72+.28*(1-d)))
                z=.15+.78*phase+.66*sin(pi*phase)+.51*glow
                ink=blend(D,A,phase)
                c.circ(im,x+dx*cell,y+dy*cell,cell*.267*z,blend("#%02x%02x%02x"%ink,"#309dff",glow))
    elif k=="value-stagger-gradient":
        gap=w*.79/16
        for j in range(16):
            f=j/15;p=pop(t,.31*f,.36+.31*f)
            delay=.13*abs(2*f-1)
            q=sin(pi*span(t,.63+delay,.865+delay))
            bh=round(u*(.13+.426*f)*p*(1+.34*q))
            if bh<3:continue
            bw=round(gap*.69)
            pad=22
            bar=Image.new("RGBA",(bw+pad*2,bh+pad*2))
            c.box(bar,pad,pad,bw,bh,bw//2,blend(V,A,f))
            blur=8*(1-sat(p))*(1-f*.7)
            if blur>.05:bar=bar.filter(ImageFilter.GaussianBlur(blur))
            stamp(im,bar,x+(j-7.5)*gap,y+.293*u-bh*.5+(1-p)*53)
    else:raise ValueError(k)
