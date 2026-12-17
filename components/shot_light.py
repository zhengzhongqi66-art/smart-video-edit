"""Local light fields, composited in screen or card coordinates."""
from components.shotpaint import (D,F,L,R,B,V,c,span,zoom,brackets,stamp,word,fit,go,pop,blend,
                                  solid,np,Image,ImageOps,ImageDraw,pi,sin,cos,tau,hypot)


def light(size,x,y,r,soft=.38):
    w,h=size
    yy,xx=np.mgrid[:135,:240]
    d=np.hypot(xx*w/240-x,yy*h/135-y)
    return c.re(Image.fromarray(np.clip(255*(r-d)/max(1,soft*r),0,255).astype("uint8")),w,h)


def _aurora(im,t):
    y,x=np.mgrid[:100,:170]
    colors=np.array([[50,23,149],[18,164,187],[164,45,116]],dtype="float32")
    img=np.zeros((100,170,3),np.float32)+[8,12,30]
    for j,col in enumerate(colors):
        px=85+64*cos(j*2.2+t*tau);py=50+43*sin(j*1.8+t*tau)
        glow=np.exp(-((x-px)**2+(y-py)**2)*.00093)
        img+=glow[:,:,None]*col
    im.paste(c.re(Image.fromarray(np.clip(img,0,255).astype("uint8")),*im.size))


def draw(im,l,t,i,n,A,a,b):
    k=l["shot"];w,h=im.size;u=min(w,h);x=w/2;y=h/2
    if k=="brand-frame-snap":
        q=go(t,0,.16)
        im.paste(blend(D,A if t<.53 else V,q),(0,0,w,h))
        p=go(t,.11,.38)
        m=fit(a if t<.53 else b,w*.85,h*.75)
        c.place(im,m,x-m.width/2,y-m.height/2+76*(1-p),36,p)
    elif k=="reticle-lock-on":
        im.paste(a)
        px,py=l.get("anchor",[.5,.5]);xx=w*px;yy=h*py
        p=pop(t,.05,.56)
        r=u*.36
        brackets(im,xx,yy,r+(1-p)*w,r+(1-p)*h,A if p>.99 else F,10)
        if t>.48:
            c.circ(im,xx,yy,14,None,A,4)
            c.circ(im,xx,yy,4,A)
    elif k=="glow-orb-ambient":
        _aurora(im,t)
        m=fit(a,w*.59,h*.55)
        x0=x-m.width/2;y0=y-m.height/2
        for j in range(9,0,-1):
            c.box(im,x0-j,y0-j,m.width+j*2,m.height+j*2,30+j,None,
                  blend("#27366e",B,(1-j/10)**2*(.69+.29*sin(t*tau))),2)
        c.place(im,m,x0,y0,30)
    elif k=="attention-bounce":
        q=t*3;part=min(2,int(q));u1=q-part
        lift=sin(u1*pi)*(.1+.067*part)*u
        squash=(1-sin(pi*u1))**6
        side=u*(.34+.035*part)
        icon=c.fit(a,side*(1+.1*squash),side*(1-.16*squash))
        radius=u*.21-lift*.28
        ImageDraw.Draw(im).ellipse((x-radius,y+.245*u,x+radius,y+.265*u),fill=blend("#040815","#172037",lift/u*3))
        c.place(im,icon,x-icon.width/2,y+u*.22-lift-icon.height,round(icon.width*.18))
    elif k=="anime-impact":
        impact=round(.45*n)
        m=zoom(a,1+1.22*go(t,.26,.45,"smooth"),l.get("anchor",[.5,.5]))
        if impact<=i<impact+3:
            red,green,blue=ImageOps.invert(m).split()
            m=Image.merge("RGB",(red.transform(m.size,Image.Transform.AFFINE,(1,0,9,0,1,0)),green,
                                 blue.transform(m.size,Image.Transform.AFFINE,(1,0,-9,0,1,0))))
            for j in range(85):
                theta=j*2.4
                r=u*(.18+.003*((j*23)%94))
                c.line(m,x+r*cos(theta),y+r*sin(theta),x+w*cos(theta),y+h*sin(theta),D,2+j%7)
        im.paste(m)
    elif k=="spotlight-sweep":
        m=word(l["text"],u*.215,F,limit=w*.86)
        x0=round(x-m.width/2);y0=round(y-m.height/2)
        stamp(im,m,x,y,.12)
        center=m.width*(.5-.58*cos(t*5*pi))
        mask=light(m.size,center,m.height*.5,max(.26*m.width,m.height*.74),.69)
        m=m.copy()
        from PIL import ImageChops
        fade=go(t,.68,.87)
        m.putalpha(ImageChops.multiply(m.getchannel(3),Image.blend(mask,Image.new("L",m.size,255),fade)))
        im.paste(m,(x0,y0),m)
    elif k=="sheen-sweep":
        m=fit(a,w*.73,h*.66)
        yy,xx=np.mgrid[:120,:200]
        s=xx/200+.46*yy/120-(-.33+2.12*go(t,.07,.93,"smooth"))
        alpha=np.exp(-s*s*65)*94+np.exp(-s*s*1600)*76
        mask=c.re(Image.fromarray(alpha.astype("uint8")),*m.size)
        c.place(im,Image.composite(solid(m.size,F),m,mask),x-m.width/2,y-m.height/2,39)
    elif k=="misregistration-hit":
        im.paste("#f4eddb",(0,0,w,h))
        q=go(t,.02,.34,"smooth")
        m=word(l["text"],u*.16,D,limit=w*.58)
        z=1+.5*(1-q)
        off=span(t,.34,.58)
        d=44*cos(off*4*pi)*(1-off) if q==1 else 0
        for direction,col in [(-1,"#16a8ce"),(1,"#ee4568"),(0,D)]:
            piece=solid(m.size,col).convert("RGBA");piece.putalpha(m.getchannel(3))
            stamp(im,c.re(piece,m.width*z,m.height*z),x+d*direction,y+d*direction*.44,q)
    elif k=="scan-bracket-sweep":
        q=pop(t,0,.23)
        m=fit(a,w*(.6+.08*q),h*(.54+.09*q))
        mw,mh=m.size
        offset=go(t,.14,.38)
        brackets(im,x,y,mw+62,mh+62+148*(1-offset),A,7)
        y1=round(mh*(.5-.5*cos(5*pi*span(t,.22,.90))))
        if .22<t<.9:
            mask=np.exp(-((np.arange(mh)-y1)/(.058*mh))**2)*117
            m=Image.composite(solid(m.size,A),m,Image.fromarray(mask.astype("uint8")[:,None]).resize(m.size))
            c.line(m,0,y1,mw,y1,A,6)
        c.place(im,m,x-mw/2,y-mh/2,18)
    elif k=="corner-spotlight-reveal":
        r=hypot(w,h)*1.28*span(t,.04,.93)
        im.paste(a,(0,0),light(im.size,0,0,r,.19))
    else:raise ValueError(k)
