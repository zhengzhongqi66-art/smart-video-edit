from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)




def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="aurora-bloom-bg-flip":
        yy,xx=np.mgrid[-1:1:120j,-1:1:210j]
        q=ease(t,.4,.58)
        z=1.3-.95*sin(t*pi)
        f=np.exp(-((xx-.48*cos(6*t))**2+(yy-z)**2)*2)
        g=np.exp(-((xx+.48*cos(6*t))**2+(yy-z+.23)**2)*3)
        base=mix(np.array([242,241,242]),np.array([12,14,26]),q)
        arr=base+(np.array([255,90,32])-base)*f[:,:,None]+(np.array([150,96,255])-base)*g[:,:,None]
        s.im.paste(c.re(Image.fromarray(np.uint8(np.clip(arr,0,255))),*s.im.size))
        s.txt(items[int(t>=.5)],x,y-25+50*(1-q),88,milk if t>.5 else ink,920,w*.8,o=abs(q*2-1))
    elif k=="draw-svg-trace":
        s.bg(milk);s.card(a,x,y,w*.58,269,22)
        pts=[]
        for j in range(160):
            angle=j*tau/143
            pts.append((x+w*.37*cos(angle),y+172*sin(angle)-32*cos(angle)+6*sin(angle*3)))
        shown=pts[:1+int(159*ease(t,.09,.89))]
        s.path(shown,blue,6);s.dot(*shown[-1],9,ink)
    elif k=="icon-field-colorize":
        for j in range(15):
            for m in range(9):
                u=w*(j+.5)/15;v=y+48*(m-4)
                r=pop(t,(j+m)*.012,.19+(j+m)*.012)*min(17,w*.023)
                if r<1:continue
                col=blend("#475166",[pink,lime,violet,gold,cyan][(m+j//3)%5],ease(t,.38+j*.025,.52+j*.025))
                style=(j+3*m)%5
                if style==0:s.dot(u,v,r,None,col,5)
                if style==1:s.poly([(u-r,v+r),(u,v-r),(u+r,v+r)],col)
                if style==2:s.rect(u-r,v-r,r*2,r*2,col,r*.33)
                if style==3:
                    s.line(u-r,v,u+r,v,col,6);s.line(u,v-r,u,v+r,col,6)
                if style==4:s.poly([(u-r,v),(u,v-r),(u+r,v),(u,v+r)],col)
    elif k=="hit-counter":
        s.bg("#281644")
        for j in range(3):
            u=x+w*.278*(j-1);q=pop(t,.04+j*.24,.26+.24*j)
            if q<=0:continue
            v=y+(1-q)*h
            col=[lime,cyan,pink][j]
            s.rect(u-w*.122,v-74,w*.244,148,col,14)
            s.txt(items[j],u,v,47,ink,950,w*.214)
            s.txt("×"+str(j+1),u,v-146*q,41,col,960)
            p=span(t,.18+.24*j,.43+.24*j)
            if 0<p<1:s.dot(u,v,158*p,None,milk,6*(1-p)+1)
    elif k=="score-slam":
        s.bg(heat)
        q=pop(t,.05,.31);z=1+1.5*(1-q)
        for j in range(42):
            theta=tau*j/42
            r=95+j%4*25+55*ease(t,.27,.9)
            s.line(x+r*cos(theta),y+r*sin(theta),x+870*cos(theta),y+870*sin(theta),ink,j%5+1)
        s.dot(x,y,z*159,ink,milk,6)
        s.txt(str(s.value),x,y,z*137,lime,980,251*z)
    elif k=="glow-wake-sleep-panel":
        u=w*(-.31+t*1.62)
        s.card(a,x,y,w*.78,h*.63,18)
        row=np.arange(round(w*2))
        f=1-.95*np.exp(-((row-2*u)/(w*.4))**2)
        mask=c.re(Image.fromarray(np.uint8(255*f)[None,:]),*s.im.size)
        s.im.paste("#090d18",(0,0,*s.im.size),mask)
        s.glow(u,y-h*.31,145,cyan,.75)
        s.line(u,y-h*.31,u,y+h*.31,cyan,2)
    elif k=="slide-spotlight-pan":
        u=x+.09*w*cos(t*pi)
        s.card(a,u,y,w*.63,301,14)
        s.rect(u-w*.315,y-150,w*.63,301,None,14,violet,2)
        r=go(t,0,.42);q=ease(t,.29,.95)
        v=y+136-281*r;z=u-w*.315+w*.63*q
        s.glow(z,v,265,"#ab59ff",.79)
        s.glow(z,v,83,milk,.96)
        s.line(z-61,v,z+61,v,milk,1)
    elif k=="icon-flip-bloom":
        s.bg("#f0e4c9")
        q=ease(t,.22,.7);z=sin(q*pi)
        for j in range(12):
            angle=j*tau/12+q
            r=140*pop(t,.38,.8)
            if r>0:s.dot(x+r*cos(angle),y+r*sin(angle),26,[heat,pink,blue][j%3])
        u=abs(cos(pi*q))
        if u>.005:
            card=c.re(c.fit(a,420,420),420*u,420)
            c.place(s.im,card,2*x-card.width/2+22*sin(29*t)*(1-q),2*y-210,92)
        s.glow(x,y,211,milk,z*.7)
    elif k=="bento-light-up":
        s.bg("#16171c")
        for j,label in enumerate(items):
            u=x+(j%3-1)*w*.27;v=y+(j//3-.5)*153
            p=ease(t,.12*j,.12*j+.25)
            col=blend(navy,gold,p)
            s.rect(u-w*.124,v-68,w*.248,136,blend(ink,"#543016",p),18,col,2)
            s.txt(label,u,v,29,blend("#545869",milk,p),810,w*.216)
            if 0<p<1:
                z=u+(p-.5)*w*.22
                s.glow(z,v-65,103,gold,.9);s.dot(z,v-65,5,milk)
    elif k=="scanline-annotate-focus":
        s.card(a,w*.345,y,w*.49,362,16)
        v=y-187+374*ease(t,.04,.93)
        for j,label in enumerate(items):
            r=y+(j-1)*108
            if v>=r:
                u=w*(.24+.071*j)
                s.dot(u,r,7,lime,ink,2)
                s.line(u,r,w*.7,r,lime,2)
                s.txt(label,w*.799,r,28,milk,820,w*.18)
        s.line(w*.08,v,w*.612,v,cyan,3)
        s.glow(w*.57,v,64,cyan,.6)
    else:raise ValueError(k)
