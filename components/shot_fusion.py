from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


from components.spatial import (project, plane, frame, wire, sparks, glint, trace, cloud,
    pieces, parchment, space, ice, brass, rose, midnight, chrome, tiles)

@lru_cache(1)
def inkfield():
    y,x=np.mgrid[0:360,0:640]
    f=1.04*np.hypot((x-250)/640,(y-155)/470)
    rng=np.random.default_rng(831)
    for v in (4,8,16,32,64,128,256):
        f+=cv2.resize(rng.normal(size=(v,2*v)),(640,360),interpolation=cv2.INTER_CUBIC)*.115/v**.42
    return (f-f.min())/(f.max()-f.min())

def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    s.bg(midnight)
    if k=="assemble-then-type-flyin":
        s.grid(36)
        for j in range(4):
            q=pop(t,.036*j,.335+.036*j)
            u=w*(.346 if j==0 else .715)+(1-q)*(-w if not j else w)
            v=y+(0 if not j else (j-2)*112)+(1-q)*(-1)**j*h*.56
            r=w*(.432 if not j else .264)
            if q>0:
                s.rect(u-r/2,v-(160 if not j else 46),r,320 if not j else 92,space,15,ice,1)
                if not j:s.card(a,u,v-29,r-14,246,10)
            label=txt if not j else items[j-1]
            gap=min(37,(r-21)/len(label))
            for m,char in enumerate(label):
                f=.33+.087*j+.106*m/len(label)
                p=go(t,f,f+.247)
                if p<.008 or not char.strip():continue
                g=word(char,2*gap,parchment if not j else ice,840)
                g=g.rotate((1-p)*114,Image.Resampling.BICUBIC,expand=True)
                stamp(s.im,g,2*(u+gap*(m-(len(label)-1)/2)+w*(1-p)*cos(m*2)),
                    2*(v+(125 if not j else 0)+(1-p)*h*.58*sin(m*2+1)),p)
    elif k=="scanline-assemble-flyin":
        s.grid(24)
        q=ease(t,.01,.71);bar=y-207+414*q
        for j,m in enumerate(pieces(a,3,3)):
            x0=x+w*.235*(j%3-1);y0=y+(j//3-1)*113
            s.rect(x0-w*.116,y0-54,w*.232,108,None,4,"#496c95")
            p=pop(t,.077+.165*(j//3)+.024*(j%3),.37+.165*(j//3)+.024*(j%3))
            if p<=.001:continue
            dx=w*(1-p)*(.82 if j%2 else -.82)
            if abs(dx)>20:
                s.card(m,x0+dx*1.14,y0,w*.23,108,3,.26)
            s.card(m,x0+dx,y0,w*.232,109,3)
        if q<1:
            s.line(w*.08,bar,w*.92,bar,cyan,3);s.glow(x,bar,141,ice,.47)
    elif k=="kanada-perspective-snap":
        q=pop(t,.04,.52)
        s.bg("#ff5337")
        for j in range(34):
            phi=tau*j/34
            r=201+40*sin(4*t+j)
            s.line(x+r*cos(phi),y+r*sin(phi),x+780*cos(phi),y+780*sin(phi),ink,2 if j%2 else 5)
        frame(s,a,x+(1-q)*w*.52,y-h*.26*(1-q),w*(1.1-.44*q),540-216*q,
              1.2*(1-q),-.69*(1-q),.63*(1-q),edge=milk)
    elif k=="impact-burst-kit":
        sparks(s)
        q=span(t,.23,.79);r=w*.64*q
        thumb=tiles(b,290)
        for j in range(10):
            angle=tau*j/10
            u=w*.315*cos(angle);v=165*sin(angle)
            dist=sqrt(u*u+v*v)
            delta=max(0,r-dist)
            shake=48*sin(delta*.049)*exp(-delta*.017)
            frame(s,thumb,x+u+shake*cos(angle),y+v+shake*sin(angle),
                  .153*w,79,roll=.003*shake*(-1)**j,edge=ice)
        if 0<q<1:
            s.dot(x,y,r,None,brass,5-4*q)
            s.dot(x,y,.93*r,None,rose,2)
        f=pop(t,.01,.38)
        if f>0:
            frame(s,a,x,y-h*(1-f),w*.29,142,roll=(1-f)*.6,edge=brass)
    elif k=="card-flock-tumble":
        sparks(s,100)
        p=ease(t,.51,.735)
        if p<1:
            for j in range(3):
                f=pop(t,j*.067,.346+j*.067)
                u=x+w*(j-1)*.241*(1-p)
                v=y+(1-j)*69*(1-p)-h*(1-f)
                if f>0:
                    frame(s,a if j!=1 else b,u,v,w*.32*(1-p),185*(1-p),
                          1.51*(1-f)+.21*sin(t*5),.2*(j-1),.15*(j-1)+p*pi,edge=ice)
        q=go(t,.69,.975)
        if q>0:
            s.card(b,x,y,w*q,h*q,34*(1-q))
            for m in range(12):
                pts=[]
                for j in range(150):
                    phi=tau*j/149
                    r=w*.62*q+sin(phi*5+m*.19+9*t)*16+9*sin(phi*11+7*t)+2*m
                    pts.append((x+r*cos(phi),y+r*sin(phi)))
                s.path(pts,blend(ice,space,m/12),1)
    elif k=="mosaic-reframe":
        thumbs=(tiles(a,340),tiles(b,340))
        for j in reversed(range(12)):
            p=ease(t,.08+j*.009,.36+j*.009);q=ease(t,.53+j*.008,.87+j*.008)
            start=((j%4-1.5)*.214,(j//4-1)*.251,.208,.242)
            if not j:mid=(-.222,0,.41,.684)
            elif j<=9:mid=(.078+((j-1)%3)*.14,((j-1)//3-1.5)*.172,.133,.166)
            else:mid=(.113+(j-10)*.21,.258,.203,.166)
            end=((j%4-1.5)*.245,(j//4-1)*.293+(j%4-1.5)*.091,.237,.282)
            u,v,r,d=[mix(mix(a0,a1,p),a2,q) for a0,a1,a2 in zip(start,mid,end)]
            s.card(thumbs[(j+j//4)%2],x+w*u,y+h*v,w*r,h*d,6)
    elif k=="ink-bleed-reveal":
        s.im.paste(a)
        f=ease(t,.05,.96)
        if f>=1:s.im.paste(b)
        elif f>0:
            field=inkfield()
            mask=np.uint8(255*np.clip((f*1.5-.25-field)*58,0,1))
            edge=np.uint8(255*np.clip((f*1.5-.234-field)*60,0,1))
            s.im.paste("#151225",(0,0,*s.im.size),c.re(Image.fromarray(edge),*a.size))
            s.im.paste(b,(0,0),c.re(Image.fromarray(mask),*a.size))
    elif k=="white-flash-logo-simplify-cut":
        if t<.53:
            s.glow(x,y,297,blue,.42)
            chrome(s,txt,x,y,134,w*.72,t)
        else:
            s.bg(parchment)
            s.txt(txt,x,y,134,midnight,940,w*.72)
        p=ease(t,.42,.53)*(1-ease(t,.53,.68))
        if p:s.im.paste(Image.blend(s.im,solid(s.im.size,"#fffdf2"),p))
    elif k=="blinds-slice":
        for j in range(12):
            p=ease(t,.04+j*.037,.52+j*.037)
            src=a if p<.5 else b
            l=round(j*w*2/12);r=round((j+1)*w*2/12)
            tile=src.crop((l,0,r,src.height))
            shade=abs(cos(pi*p))
            if 0<p<1:tile=tile.point(lambda z:round(z*(.33+.67*shade)))
            frame(s,tile,(j+.5)*w/12,y,w/12+.76,h,(p if p<.5 else p-1)*pi,
                  edge=ice if .15<p<.85 else None)
    else:raise ValueError(k)
