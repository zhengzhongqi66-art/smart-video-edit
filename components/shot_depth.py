from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)




def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="multiplane":
        q=ease(t,.02,.95)
        if s.demo:
            yy,xx=np.mgrid[0:90,0:160]
            gradient(s.im,["#492457","#f57659","#ffd893"],yy/62)
            sun=x+w*(.18-.22*q)
            s.dot(sun,y-64,94,"#fff1b4")
            for j,col in enumerate(("#f89b64","#bf4f59","#753456","#361f46",ink)):
                pts=[]
                for i in range(-5,int(w)+10,4):
                    z=i+(j+1)**2*15*q
                    v=y-28+46*j+32*sin(z/75+j*2)+19*sin(z/33)+6*sin(z/9+j)+3*cos(z/4)
                    pts.append((i,v))
                s.poly(pts+[(w,h),(0,h)],col)
                if j==4:
                    for i,v in pts[::3]:
                        f=11+sin((i+375*q)/10)*10
                        s.poly([(i-9,v+10),(i,v-f*2),(i+9,v+10)],col)
            for j in range(7):
                u=x-208+j*38+110*q;v=y-121+18*sin(j*2+t)
                s.path([(u-9,v-5),(u,v+3*sin(t*17+j)),(u+9,v-5)],ink,2)
        else:
            # Three horizontal depth planes with feathered seams.
            for j,z in enumerate((1.08,1.2,1.36)):
                m=zoom(a,z,(q,.5))
                if not j:s.im.paste(m)
                else:
                    mask=np.clip(np.arange(a.height)-a.height*(.24+.23*j),0,60)*4.25
                    s.im.paste(m,(0,0),c.re(Image.fromarray(np.uint8(mask[:,None])),*a.size))
    elif k=="page-waterfall-wall":
        s.bg("#171730")
        for j in range(4):
            u=(j-1.5)*w*.269
            for m in range(-2,3):
                v=(m+(1 if j%2 else -1)*(.86*ease(t)-.43))*h*.44
                def P(xx,yy):
                    z=1+yy*.00064
                    return (x+xx*z,y+yy-.13*xx)
                r=w*.129;d=h*.21
                if abs(v)<h*.85:
                    warp(s.im,a if (m+j)%2 else b,[P(u-r,v-d),P(u+r,v-d),P(u+r,v+d),P(u-r,v+d)])
    elif k=="cloner-depth-echo":
        s.grid()
        q=pop(t,.03,.51)*(1-ease(t,.72,.98))
        r=w*.37
        for j in reversed(range(8)):
            z=1-.07*j*q
            u=x+(j-2.9)*w*.08*q;v=y-(j-2.9)*32*q
            s.card(a,u,v,r*z,234*z,9,1-j*.094)
            s.rect(u-r*z/2,v-117*z,r*z,234*z,None,9,cyan,.9)
    elif k=="card-flip-reveal":
        s.bg("#e8dcca")
        theta=pi*ease(t,.16,.8)
        r=.31*w*abs(cos(theta));d=155+22*sin(theta)
        z=44*sin(2*theta)
        s.rect(x-r+10,y-d+18,r*2,d*2,ink,3)
        warp(s.im,a if theta<pi/2 else b,[(x-r,y-d+z),(x+r,y-d-z),(x+r,y+d+z),(x-r,y+d-z)])
        if r<17:s.line(x,y-d,x,y+d,heat,6)
    elif k=="card-stack":
        s.bg("#ece6d8")
        for j in range(7):
            q=pop(t,.09*j,.09*j+.33)
            u=x+(j-3)*w*.063;v=y+22*cos(j)+(1-q)*h
            r=w*.19;d=122;z=19*(j-3)
            if q:
                warp(s.im,a if j%2 else b,[(u-r+z,v-d-z),(u+r+z,v-d+z),(u+r-z,v+d+z),(u-r-z,v+d-z)])
    elif k=="tilt-reveal":
        s.grid()
        q=pop(t,.06,.85)
        r=w*(.215+.14*q);f=w*.37
        z=y+162-320*q
        warp(s.im,a,[(x-r,z),(x+r,z),(x+f,y+162),(x-f,y+162)])
        s.line(x-f,y+163,x+f,y+163,cyan,3)
    elif k=="pull-back-isolation":
        q=ease(t,.02,.79)
        r=w*(1.25-1.01*q);d=h*(1.25-1.01*q)
        for j in range(-2,3):
            for m in range(-2,3):
                dist=abs(j)+abs(m)
                o=1-ease(t,.33+.06*dist,.67+.06*dist) if dist else 1
                if o:s.card(a,x+j*(r+12),y+m*(d+12),r,d,10,o)
        if q>.86:s.rect(x-r/2,y-d/2,r,d,None,10,gold,2)
    elif k=="comic-panel-split":
        s.im.paste(a)
        for j in (-1,1):
            q=go(t,.19+.12*j,.5+.12*j)
            edge=x+j*(w*.18+(1-q)*w*.48)
            mask=Image.new("L",a.size)
            points=[(edge+55,0),(edge-55,h),(x+j*w,h),(x+j*w,0)]
            ImageDraw.Draw(mask).polygon([c.rr((u*2,v*2)) for u,v in points],255)
            m=zoom(a,2+q,(.5+j*.23,.5))
            s.im.paste(m,(0,0),mask)
            s.line(edge+55,0,edge-55,h,ink,14)
            s.line(edge+55,0,edge-55,h,milk,5)
        for j in range(45):
            angle=j*2.4
            r=176+44*sin(t*6+j)
            s.line(x+r*1.9*cos(angle),y+r*sin(angle),x+900*cos(angle),y+600*sin(angle),ink,1)
    elif k=="quad-split-parallel-scenes":
        for j in range(4):
            u=x/2+x*(j%2);v=y/2+y*(j//2)
            q=ease(t,.06*j,.53+.06*j)
            if j==1:
                s.rect(x+2,0,x-2,y-2,blue)
                s.txt(txt[:round(len(txt)*q)],u,v,43,milk,900,x*.87)
            elif j==2:
                for m in range(9):s.arc(u,v,22+8*m,20*m,20*m+340*q,cyan if m%2 else gold,4)
            else:s.card(zoom(a if not j else b,1+q,(.4,.56)),u,v,x-4,y-4,0)
    elif k=="trailer-bumper":
        j=sum(t>u for u in (.12,.26,.34,.48,.59))
        if j<5:s.im.paste(zoom([a,b][j%2],1+j*.32+t*.42,(.5,.5)))
        else:
            s.bg(heat)
            s.txt(txt,x,y,108+150*(1-go(t,.59,.77)),ink,940,w*.86)
        z=h*(.11+.094*ease(t))
        s.rect(0,0,w,z,ink);s.rect(0,h-z,w,z,ink)
    else:raise ValueError(k)
