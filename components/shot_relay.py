from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


def flyover(s):
    x,y,t,w,h=s.x,s.y,s.t,s.w,s.h
    centers=[(.5,.5),(.28,.31),(.72,.31),(.72,.69),(.28,.69),(.5,.5)]
    src=s.a
    if s.demo:
        page=solid(src.size,"#e8e8e4")
        for j,(u,v) in enumerate(centers[1:5]):
            col=[ink,blue,"#ffcc78",milk][j]
            left=2*w*(u-.21);top=2*h*(v-.18)
            c.box(page,left,top,w*.84,h*.72,26,col)
            if j==0:
                for f in range(27):
                    r=14+104*(.5+.5*sin(f*.53+4*t))**2
                    m=2*w*u+(f-13)*w*.024
                    c.line(page,m,2*h*v-r,m,2*h*v+r,cyan,10)
            elif j==1:
                for z in range(7):c.circ(page,2*w*u,2*h*v,25+z*18,None,milk,5)
            elif j==2:
                for z in range(6):
                    r=(90+z*31)
                    c.box(page,2*w*u+(z-2.8)*w*.104,2*h*v+125-r,w*.072,r,11,ink)
            else:
                for z in range(4):
                    c.box(page,2*w*u-w*.32,2*h*v-114+z*65,w*(.58-.058*z),30,12,[ink,heat,blue,ink][z])
            if t>=.15+.197*j:
                c.circ(page,left+34,top+34,15,lime,ink,3)
        src=page
    j=min(4,int(t*5));p=t*5-j
    def pos(z):
        return [mix(a,b,z) for a,b in zip(centers[j],centers[j+1])]
    q=ease(p,.05,.71)
    u,v=pos(q);tx,ty=pos(ease(p,0,.49))
    mag=1+1.03*(q if j==0 else 1-q if j==4 else 1-.68*sin(q*pi))
    mag=max(mag,.5/min(u,v,1-u,1-v))
    target=src.crop(c.rr((2*w*u-w/mag,2*h*v-h/mag,2*w*u+w/mag,2*h*v+h/mag)))
    s.im.paste(c.re(target,*s.im.size))
    u=x+w*(tx-u)*mag;v=y+h*(ty-v)*mag
    if j<4:
        r=span(p,.55,1)
        if 0<r<1:s.dot(u,v,45*r,None,lime,5*(1-r)+1)
    s.poly([(u,v),(u+12,v+42),(u+19,v+24),(u+39,v+18)],ink)
    s.poly([(u+4,v+5),(u+12,v+34),(u+18,v+21),(u+31,v+18)],milk)

def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="avatar-bracket-carousel":
        s.bg("#ecedec")
        z=146
        q=sum(ease(t,j*.29+.08,j*.29+.32) for j in range(3))
        for j in range(4):
            u=x+(j-q)*179;v=y-38
            s.card([a,b][j%2],u,v,z,z,55,max(.12,1-abs(j-q)))
        for m in (-1,1):
            for j in (-1,1):
                u=x+87*m;v=y-38+j*87
                s.path([(u-m*32,v),(u,v),(u,v-j*32)],blue,4)
        s.txt(txt,x,y+119,46,ink,920,w*.8)
    elif k in ("beat-step-list-theme-cycle","picker-carousel-feature-cycle","brake-reticle-lock"):
        brake=k=="brake-reticle-lock";wheel=k=="picker-carousel-feature-cycle"
        bg=milk if wheel else ink
        s.bg(bg)
        q=5*pop(t,.09,.86) if brake else sum(ease(t,j*.205+.05,j*.205+.213) for j in range(4))
        pal=[cyan,gold,lime,pink,violet,heat]
        col=blue if wheel else lime if brake else pal[round(q)]
        if not wheel:s.grid()
        if brake:
            s.line(w*.15,y+42,w*.85,y+42,cyan,2)
            for j in (-1,1):
                u=x+j*w*.30
                s.path([(u-j*23,y-35),(u,y-35),(u,y+34),(u-23*j,y+34)],lime,3)
        else:s.rect(x-w*.275,y-41,w*.55,82,col,41)
        for j,label in enumerate(items):
            d=j-q;v=y+88*d
            if abs(d)>2.42:continue
            focus=abs(d)<.48
            color=(milk if wheel else ink) if focus and not brake else (col if focus else ink if wheel else milk)
            size=48*max(.62,1-.14*abs(d))
            s.txt(label,x,v,size,color,900,w*.46,o=1-.32*abs(d))
    elif k in ("pill-chip-slot-cycle-handled","vertical-word-roll-blur-cycle","text-column-converge"):
        roll=k=="vertical-word-roll-blur-cycle";join=k=="text-column-converge"
        s.bg(ink if roll else milk)
        q=ease(t,.18,.41)+ease(t,.51,.76)
        j=round(q)
        u=w*(.25+.11*ease(t,.66,.92) if join else .293)
        s.txt(txt,u,y,68,milk if roll else ink,900,w*.4)
        v=w-u
        if not (roll or join):
            s.rect(v-w*.187,y-58,w*.374,116,ink,58)
        if join:s.txt(items[j],v,y,69,heat,890,w*.33)
        else:
            for n,label in enumerate(items):
                d=n-q
                if abs(d)>=1:continue
                m=word(label,130,cyan if roll else lime,900,w*.62)
                if roll and abs(d)>.08:m=m.filter(ImageFilter.GaussianBlur(13*sin(pi*abs(d))))
                stamp(s.im,m,2*v,2*(y+81*d),max(0,1-abs(d)*1.48))
    elif k=="segmented-thumb-hero":
        s.bg("#c3dad9")
        q=pop(t,.13,.42)+pop(t,.53,.87)
        r=w*.255
        s.rect(x-1.5*r-8,y-62,r*3+16,124,ink,62)
        s.rect(x+(q-1.5)*r,y-53,r,106,cyan,53)
        for j,label in enumerate(items):
            s.txt(label,x+(j-1)*r,y,34,ink if abs(j-q)<.5 else milk,850,r*.82)
        u=x+(round(2*ease(t,0,.65))-1)*r
        s.dot(u,y+94,8,ink)
    elif k=="karaoke-fill-sync":
        s.bg("#231843")
        widths=[max(1,len(z)) for z in items]
        total=sum(widths)
        unit=w*.76/total;u=w*.09
        p=span(t,.04,.93)*total
        for label,count in zip(items,widths):
            q=sat(p/count)
            m=word(label,min(162,unit*1.83),milk,900,count*unit*2)
            inside=solid(m.size,"#665386")
            inside.paste(lime,(0,0,round(m.width*q),m.height))
            s.im.paste(inside,c.rr((u*2,y*2-m.height/2)),m.getchannel(3))
            if 0<q<1:s.line(u,y+61,u+unit*count*q,y+61,pink,6)
            u+=unit*count+w*.02;p-=count
    elif k=="word-relay-filmstrip":
        s.bg(milk)
        q=ease(t,.12,.36)+ease(t,.54,.78)
        s.rect(0,0,w*.42,h,ink)
        for j in range(-1,4):
            v=y+(j-q)*187
            if -100<v<h+100:
                s.card([a,b][j%2],w*.21,v,w*.354,169,4,max(.18,1-abs(j-q)))
        for j in range(-2,26):
            v=(j-q)*24
            for u in (.009,.399):s.rect(w*u,v,w*.012,11,milk,2)
        s.txt(items[round(q)],w*.714,y,86,ink,920,w*.49)
        s.line(w*.52,y+81,w*(.52+.38*t),y+81,heat,4)
    elif k=="cursor-flyover":
        flyover(s)
    else:raise ValueError(k)
