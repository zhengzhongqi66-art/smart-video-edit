from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)




def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="autolayout-gap-dial":
        s.bg(milk)
        gap=7+33*ease(t,.06,.58)-19*ease(t,.64,.94)
        r=w*.157
        for j,label in enumerate(items):
            u=x+(j-1.5)*(r+gap)
            s.rect(u-r/2,y-36,r,72,blue,8)
            s.txt(label,u,y,22,milk,790,r*.84)
            if j<3:
                s.rect(u+r/2,y-36,gap,72,"#f7b8c3")
                s.line(u+r/2+gap/2,y+37,u+r/2+gap/2,y+60,heat,1)
        s.rect(x-2*r-1.5*gap-5,y-41,4*r+3*gap+10,82,None,0,blue,1)
        s.rect(x-56,y+69,112,51,ink,24)
        s.txt(str(round(gap*2))+" px",x,y+94,22,lime)
        s.arc(x,y-96,61,180,358,ink,2)
        s.dot(x+61*cos(pi+gap/40*pi),y-96+61*sin(pi+gap/40*pi),8,heat)
    elif k=="cast-ensemble":
        s.card(a,x,y,w*.64,329,20)
        for j,(label,col) in enumerate(zip(items,[cyan,pink,gold,lime,violet])):
            q=go(t,.08*j,.08*j+.46)
            u=x+(j-2)*w*.17*q+(1-q)*(-1)**j*w*.65+24*sin(7*t+j)
            v=y+(-1)**j*(86+33*sin(j*3+5*t))+(1-q)*h*.48
            s.poly([(u,v),(u+8,v+29),(u+14,v+16),(u+26,v+11)],col)
            s.rect(u+13,v+19,79,34,col,11)
            s.txt(label,u+52,v+36,16,ink,820,72)
    elif k in ("doc-park-left-pill-deal","document-typewriter-reveal"):
        park=k=="doc-park-left-pill-deal"
        s.bg("#2b2853");s.glow(x,y,388,violet,.55)
        r=w*.61
        u=x-w*.484*ease(t,.08,.51) if park else x
        s.rect(u-r/2,y-177,r,354,milk,13)
        z=u-r*.41
        for j,col in enumerate((heat,gold,"#54b382")):s.dot(z+j*16,y-151,5,col)
        s.line(u-r/2,y-127,u+r/2,y-127,"#a3a0a9",1)
        s.txt(txt,u,y-77,37,ink,900,r*.78)
        for j,label in enumerate(items):
            v=y-14+j*47
            if park:
                s.rect(z,v-7,r*(.78-j*.077),13,"#c2beaf",5)
                q=pop(t,.3+.112*j,.62+.112*j)
                right=x+w*.12+(1-q)*w*.61
                s.rect(right-w*.176,y-135+72*j,w*.352,57,[cyan,pink,lime,milk][j],29)
                s.txt(label,right,y-106+72*j,24,ink,840,w*.305)
            else:
                p=span(t,.05+.21*j,.24+.21*j)
                s.txt(label[:round(len(label)*p)],u,v,23,ink,530,r*.82)
                if 0<p<1:s.rect(z-6,v-14,3,26,heat)
    elif k=="glass-pill-dictation-typing":
        s.bg("#312d74");s.glow(x+w*.26*cos(5*t),y-107,349,pink,.72)
        s.glow(x-w*.26*cos(5*t),y+160,281,cyan,.68)
        q=pop(t,0,.33)
        r=w*.705*q
        if q>0:
            s.rect(x-r/2,y-55*q,r,110*q,None,55,milk,2)
            s.dot(x-r/2+53*q,y,25*q,heat)
            s.rect(x-r/2+47*q,y-10*q,12*q,20*q,milk,6)
            p=span(t,.24,.85)
            s.txt(txt[:round(len(txt)*p)]+("│" if t<.86 else ""),x+28,y,34,milk,770,max(1,r-115),o=q)
    elif k=="list-stack-press":
        s.bg(milk)
        count=sum(t>.1+j*.16 for j in range(5))
        s.txt(str(count).zfill(2),x,y-154,64,ink,920)
        for j,label in enumerate(items):
            q=pop(t,j*.16,.22+j*.16)
            if q<=0:continue
            r=w*(.42+j*.028)
            v=y-68+j*57+(1-q)*h*.62+9*sin(pi*span(t,.1+.16*(j+1),.23+.16*(j+1)))
            s.rect(x-r/2,v-34,r,68,[ink,blue,heat,navy,ink][j],14)
            s.txt(label,x,v-2,25,milk,700,r*.87)
    elif k=="product-card-progressive-assemble":
        s.bg("#ebe4ce")
        s.rect(w*.13,y-151,w*.74,302,"#fffdf2",23)
        fields=[(w*.315,y),(w*.665,y-81),(w*.665,y),(w*.665,y+79)]
        for j,(u,v) in enumerate(fields):
            q=go(t,.05+.2*j,.23+.2*j)
            if not j:s.card(a,u,v,w*.327,266,12,q)
            elif j==1:s.txt(txt,u,v,37,ink,930,w*.315,o=q)
            elif q:
                s.rect(u-w*.136,v-19,w*.272*q,39,ink if j==2 else heat,19)
                s.txt(items[j-2],u,v,20,milk,840,w*.245,o=q)
        u,v=fields[min(3,int(t*5))]
        if t<.86:s.dot(u+8,v+18,8,blue,milk,2)
    elif k=="radial-ripple-phone-chips":
        s.bg("#f7dfb7")
        for j in range(5):
            q=(t+j/5)%1
            s.dot(x,y,93+352*q,None,blend(heat,"#f7dfb7",q),2)
        s.rect(x-104,y-195,208,390,ink,32)
        s.card(a,x,y,192,374,26)
        s.rect(x-34,y-180,68,14,ink,8)
        for j,label in enumerate(items):
            q=pop(t,.12+.18*j,.46+.18*j)
            u=x+(-1)**j*w*.292*q;v=y+(j-1)*102
            if q>0:
                s.rect(u-66*q,v-26,132*q,52,milk,26)
                s.txt(label,u,v,21,ink,840,109,o=q)
    elif k=="research-card-stack-scroll":
        s.grid()
        for j,label in enumerate(items):
            q=pop(t,j*.21,.31+j*.21)
            if q<=0:continue
            u=x+(j-1.5)*w*.057+w*(1-q);v=y+(j-1.5)*56+237*(1-q)
            r=w*.5
            s.rect(u-r/2,v-107,r,214,navy,13,cyan,1)
            s.txt("0"+str(j+1),u-r*.4,v-77,16,cyan)
            s.txt(label,u,v-76,23,milk,780,r*.62)
            for m in range(4):s.rect(u-r*.4,v-26+28*m,r*(.8-.07*m),7,"#7485ac",3)
    elif k=="palette-theme-ripple":
        s.bg("#fde8df")
        for j,col in enumerate([heat,"#484dcb","#00a88e"]):
            q=ease(t,.2+.13*j,.61+.16*j)
            if q:s.dot(x,y,1.3*max(x,y)*q,col)
        q=pop(t,.03,.36)
        if q>0:
            r=w*.5*q
            s.rect(x-r/2,y-90*q,r,180*q,milk,19)
            s.txt(txt[:round(len(txt)*span(t,.13,.54))],x,y-24,36,ink,880,r*.8)
            for j,col in enumerate([heat,"#484dcb","#00a88e"]):
                s.dot(x+(j-1)*r*.196,y+34,19*q,col)
    else:raise ValueError(k)
