"""Camera and transition recipes on frame-aligned input windows."""
from components.shotpaint import (F,D,R,c,go,pop,span,zoom,fit,circle_mask,
                                  Image,ImageDraw,solid,hypot,pi,sin)


def draw(im,l,t,i,n,A,a,b):
    key=l["shot"]
    w,h=im.size; u=min(im.size)
    anchor=l.get("anchor",[.5,.5])
    x,y=w*anchor[0],h*anchor[1]
    if key=="crane-rise-reveal":
        q=go(t,.07,.89,"settle")
        px,py=l.get("anchor",[.5,.84])
        im.paste(zoom(a,1+2.4*(1-q),(px,py*(1-q)+.32*q)))
    elif key=="crash-zoom-punch":
        q=pop(t,.23,.23+min(.42,10/(n-1)))
        im.paste(zoom(a,1+1.68*q,anchor))
    elif key=="jump-cut-punch-in":
        im.paste(zoom(a,(1,1.28,1.72,2.42)[sum(t>=k for k in (.22,.43,.64))],anchor))
    elif key=="sakuga-timing-shift":
        # Quantize the motion, not the source decoder or the program clock.
        phase=(i-i%3)/(n-1) if t<.57 else t
        p=go(phase,0,.56,"smooth")*.46+pop(phase,.57,.92)*.54
        card=fit(a,.53*w,.56*h)
        dx=(.28+.43*p)*w
        dy=(.64-.25*p-.16*sin(p*pi))*h
        m=card.rotate(14-24*p,Image.Resampling.BICUBIC,expand=True,fillcolor=D)
        im.paste(D,(0,0,w,h));c.place(im,m,dx-m.width/2,dy-m.height/2)
    elif key=="freeze-annotate":
        im.paste(a)
        start,end=round(n*.32),round(n*.63)
        if start<=i<end:
            q=(i-start)/(end-start)
            r=round(u*.158)
            d=ImageDraw.Draw(im)
            d.arc((x-r,y-r,x+r,y+r),-50,-50+360*go(q,0,.53),A,9)
            side=-1 if x>w/2 else 1
            xx=x+side*r*.76;yy=y-r*.65 if y>h*.46 else y+r*.65
            ex=max(220,min(w-220,xx+side*u*.24))
            ey=max(156,min(h-156,yy+(-u*.18 if y>h*.46 else u*.18)))
            p=go(q,.2,.53)
            c.line(im,xx,yy,xx+(ex-xx)*p,yy+(ey-yy)*p,A,5)
            if p>.8:
                c.box(im,ex-176,ey-49,352,98,48,A)
                c.text(im,l["text"],ex,ey,47,D,820,.5,limit=318)
    elif key=="paparazzi-flash":
        hits=[round((n-1)*z) for z in (.13,.4,.67)]
        count=sum(j<=i for j in hits)
        im.paste(zoom(a,[1,1.14,1.72,2.57][count],anchor))
        if count:
            dt=i-hits[count-1]
            if dt<6:
                im.paste(Image.blend(im,solid(im.size,F),.44*(1-dt/6)**2))
    elif key=="bottom-push-stack-wipe":
        dy=round(h*go(t,.18,.8,"smooth"))
        im.paste(a,(0,-dy)); im.paste(b,(0,h-dy))
    elif key=="circle-match-iris":
        p=go(t,.14,.84,"smooth")
        r=hypot(max(x,w-x),max(y,h-y))*p
        im.paste(a)
        if p:im.paste(b,(0,0),circle_mask(im.size,x,y,r+1))
        if 0<p<1:c.circ(im,x,y,r,None,A,6)
    elif key=="barn-door-split":
        z=go(t,.17,.8,"smooth")
        im.paste(zoom(b,1.16-.16*z,anchor))
        dx=round(w*.5*z)
        im.paste(a.crop((0,0,w//2,h)),(-dx,0))
        im.paste(a.crop((w//2,0,w,h)),(w//2+dx,0))
    elif key=="flash-cut":
        m=zoom(a,1+.35*go(t,.15,.5,"smooth"),anchor) if i<n//2 else b
        v=abs(i-n//2)
        im.paste(Image.blend(m,solid(im.size,F),.84*(1-v/5)**2) if v<5 else m)
    else:raise ValueError(key)
