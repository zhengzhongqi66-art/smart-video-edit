from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)




def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="bezier-source-converge-merge":
        s.grid()
        for j,(label,col) in enumerate(zip(items,[cyan,pink,gold,lime])):
            v=y+105*(j-1.5);p=go(t,.075*j,.58+.075*j)
            def at(r):
                return (w*(.27+.45*r),mix(v,y,ease(r)))
            pts=[at(r/100) for r in range(round(100*p)+1)]
            s.path(pts,col,2)
            s.dot(*at(p),7,col)
            s.rect(w*.07,v-26,w*.2,52,navy,11,col)
            s.txt(label,.17*w,v,21,col,720,w*.17)
        q=pop(t,.52,.86)
        s.glow(w*.78,y,142,cyan,.4*q)
        s.dot(w*.78,y,43+15*q,cyan)
        s.txt(items[-1],w*.78,y,23,ink,880,87)
    elif k=="oscilloscope-stream":
        s.grid(27,"#1d3535")
        for j in range(3):
            phase=11*min(t,.7)-j*.18
            pts=[]
            for m in range(520):
                z=m/520
                env=.06+.79*abs(cos(z*6+phase))**16+.14*sin(4*z+phase)**2
                pts.append((w*z,y+187*env*sin(92*z+phase*2)))
            s.path(pts,[lime,"#698347","#4d6136"][j],2 if not j else .7)
        s.line(x,68,x,h-68,heat,1)
        s.dot(x,68,5,heat)
    elif k=="unit-dot-swarm-regroup":
        s.bg(milk)
        for j in range(240):
            m=j%4
            p=ease(t,j*.00072,.42+j*.00072)
            r=ease(t,.48+.028*m,.9+.028*m)
            theta=2.4*(j//4)
            radius=sqrt(j//4)*min(10,w*.014)
            u=mix(x+(j%20-9.5)*w*.031,w*(.17+.22*m)+radius*cos(theta),p)
            v=mix(y+(j//20-5.5)*24,y+radius*sin(theta),p)
            u=mix(u,w*(.17+.22*m)+(j//4%6-2.5)*w*.024,r)
            v=mix(v,y+146-(j//24)*(13+7*m),r)
            s.dot(u,v,min(6,w*.009),[heat,blue,ink,"#21a978"][m])
    elif k=="axis-rescale-shock":
        q=ease(t,.54,.77)
        for j in range(9):
            v=y+136-j*36
            s.line(w*.15,v,w*.91,v,navy,1)
            if j%2==0:s.txt(str(round(j*10*(1+q))),w*.119,v,16,cyan,640)
        pts=[]
        for j in range(round(160*go(t,.02,.94))+1):
            p=j/160
            v=22+36*p+7*sin(16*p)+69*ease(p,.89,.96)
            pts.append((w*(.15+.76*p),y+136-3.6*v/(1+q)))
        s.path(pts,lime,4);s.dot(*pts[-1],10,heat,milk,2)
    elif k=="needle-sweep-selftest":
        s.bg("#192138")
        q=go(t,.02,.33)-.83*ease(t,.34,.76)+.15*pop(t,.71,.98)
        for j in range(61):
            angle=pi*(.84+1.32*j/60)
            col=(heat if j>48 else cyan) if j/60<=q else "#4b536b"
            r=174 if j%5 else 154
            s.line(x+r*cos(angle),y+27+r*sin(angle),x+193*cos(angle),y+27+193*sin(angle),col,4)
        theta=pi*(.84+1.32*q)
        s.line(x,y+27,x+149*cos(theta),y+27+149*sin(theta),heat,6)
        s.dot(x,y+27,16,milk,heat,5)
        s.txt(str(round(s.value*q)),x,y+113,60,milk,920)
    elif k in ("flyline-arc","orb-flyline-relay"):
        s.grid(49)
        relay=bool(items)
        for j in range(2 if relay else 4):
            col=[cyan,gold,pink,lime][j]
            q=go(t,.02+j*(.39 if relay else .115),.48+j*(.39 if relay else .115))
            def at(p):
                return (w*(.14+.36*(j+p) if relay else .12+.76*p),
                        y+57-(90 if relay else 80+j*63)*4*p*(1-p))
            s.path([at(z/96) for z in range(round(96*q)+1)],col,2)
            u,v=at(q)
            s.glow(u,v,64,col,.78)
            s.dot(u,v,8,milk)
            if relay:
                for m in (j,j+1):
                    u,v=at(m-j)
                    f=1+.32*sin(pi*span(t,.37*m,.37*m+.21))
                    s.rect(u-56*f,v-32*f,112*f,64*f,navy,13,col,2)
                    s.txt(items[m],u,v,21*f,milk,810,90)
    elif k=="countdown-arc-scatter":
        s.bg(milk)
        q=go(t,.09,.69);p=ease(t,.61,.96)
        s.arc(x,y+209,304,199,341,ink,1)
        for j in range(9):
            theta=(j-4)*.292+1.65*(1-q)
            u=x+(248+p*280)*sin(theta);v=y+209-248*cos(theta)
            v+=p*(39 if j==4 else 500+sin(j*11)*155)
            if j!=4:s.txt(str(9-j),u,v,37,ink)
            else:
                s.dot(u,v,34+77*p,heat)
                s.txt("5",u,v,38+83*p,milk,930)
        s.poly([(x-9,y-126),(x+9,y-126),(x,y-111)],heat)
    elif k=="timeline-travel":
        s.line(0,y+76,w,y+76,milk,2)
        u=sum(ease(t,.04+.26*j,.26+.26*j) for j in range(3))
        for j in range(-12,46):
            z=x+(j*.1-u)*w*.38
            s.line(z,y+79,z,y+86+(j%5==0)*17,cyan)
            if j in (0,10,20,30):
                f=max(0,1-abs(j/10-u))
                s.dot(z,y+76,8+6*f,lime)
                s.rect(z-w*.15,y-105-22*f,w*.3,126,blue if f>.5 else navy,16)
                s.txt(items[j//10],z,y-42-22*f,32,milk,880,w*.25)
                s.txt("0"+str(j//10+1),z,y+132,20,lime)
    elif k=="voice-waveform-live":
        s.bg("#e1ddec")
        s.rect(w*.085,y-94,w*.83,188,ink,94)
        for j in range(64):
            p=j/63
            f=sin(pi*p)**2
            r=3+f*72*(.52+.35*sin(43*p+t*21)+.13*cos(117*p-44*t))*sin(pi*t)
            u=w*(.17+.66*p)
            s.line(u,y-r,u,y+r,blend(cyan,pink,p),max(2,w*.006))
    else:raise ValueError(k)
