from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


from components.spatial import (project, plane, frame, wire, sparks, glint, trace, cloud,
    pieces, parchment, space, ice, brass, rose, midnight, chrome, tiles)


def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    s.bg(midnight)
    if k=="carousel-3d":
        sparks(s,98,ice)
        imgs=(tiles(a,520),tiles(b,520))
        q=t*8
        phi=(int(q)+.38*(q%1)+.62*ease(q%1))*tau/8
        poses=[(cos(phi+j*tau/8),j,phi+j*tau/8) for j in range(8)]
        for depth,j,angle in sorted(poses):
            z=1/(1.27-.41*depth)
            u=x+.395*w*sin(angle)*z;v=y+96*depth
            frame(s,imgs[j%2],u,v,.273*w*z,144*z,.89*sin(angle),0,0,
                  edge=ice if depth>.81 else space)
    elif k=="deck-deal-flyin":
        s.grid(38,space)
        arr=[tiles(a,360),tiles(b,360)]
        p=ease(t,.09,.79)
        for j in reversed(range(12)):
            q=go(t,.05+j*.048,.41+j*.048)
            u=mix(.29*w,.21*w+.193*w*(j%4),q)
            v=mix(y+63-j*4,y+(j//4-1)*123,q)-98*sin(pi*q)
            z=1-.39*q
            frame(s,arr[j%2],u,v,w*.293*z,178*z,.4*(1-q),.68*(1-p),-.28*(1-q)+sin(pi*q)*.73,
                  edge=parchment)
    elif k=="integration-hub-map":
        q=ease(t,.02,.38)
        if q<.5:
            frame(s,a,x,y,w*.65,315,pi*q,edge=brass)
            return
        s.grid()
        for j,(label,col) in enumerate(zip(items,(ice,gold,pink,cyan,violet))):
            theta=tau*j/5-pi/2
            r=pop(t,.2,.51)
            u=x+w*.328*r*cos(theta);v=y+173*r*sin(theta)
            pts=[]
            for m in range(71):
                f=m/70
                pts.append((mix(u,x,f)-42*sin(pi*f)*sin(theta),mix(v,y,f)+42*sin(pi*f)*cos(theta)))
            trace(s,pts,go(t,.34,.67),col,3)
            if t>.52:
                px,py=pts[round(69*((t*2.87+j*.179)%1))]
                s.glow(px,py,34,col);s.dot(px,py,5,milk)
            s.rect(u-57,v-29,114,58,navy,15,col,2)
            s.txt(label,u,v,22,col,800,97)
        s.dot(x,y,64,parchment)
        s.txt(txt,x,y,32,ink,900,104)
    elif k in ("neon-frame-forerun","neon-frame-orbit-drop"):
        orbit=k.endswith("drop")
        s.grid(49)
        q=ease(t,.13,.93)
        yaw=(.78-1.53*q) if orbit else .89*(1-q)
        pitch=-.21*sin(t*pi)
        pts=project(x,y,w*.7,343,yaw,pitch)
        for route in ([pts[0],pts[1],pts[2]],[pts[0],pts[3],pts[2]]):
            tip=trace(s,route,go(t,0,.36),ice,3)
            if tip and t<.34:s.glow(*tip,85,cyan)
        blocks=pieces(a,3,2)
        def pt(u,v):
            return tuple(mix(mix(pts[0][j],pts[1][j],u),mix(pts[3][j],pts[2][j],u),v) for j in (0,1))
        for j,block in enumerate(blocks):
            delay=.07*j if not orbit else .12
            f=pop(t,.17+delay,.54+delay)
            if f<=0:continue
            u=j%3;v=j//3
            corners=[pt((u+dx)/3,(v+dy)/2) for dx,dy in ((0,0),(1,0),(1,1),(0,1))]
            corners=[(xx+(1-f)*73,yy-(1-f)*h*.72) for xx,yy in corners]
            plane(s,block,corners)
        wire(s,pts,ice,go(t,0,.41),2)
    elif k=="row-embed":
        s.bg("#dfdde5")
        for j,label in enumerate(items):
            v=y+(j-1.5)*89
            s.rect(w*.19,v-37,w*.62,74,"#c9c6d1",9)
            q=pop(t,j*.147,.42+j*.147)
            if q<=0:continue
            m=solid((990,124),space)
            c.text(m,str(j+1).zfill(2),46,62,33,ice)
            c.text(m,label,470,62,43,parchment,780,.5,limit=620)
            c.circ(m,927,62,12,ice)
            frame(s,m,x,v-(1-q)*h*.64,w*.62,74,0,1.46*(1-q))
            f=span(t,.19+j*.147,.44+j*.147)
            if 0<f<1:s.line(w*.19,v+37,w*.81,v+37,cyan,6*sin(pi*f)+.6)
    elif k=="wireframe-draw-on":
        s.grid(28)
        r=w*.73
        for j in range(12):
            u=x-r/2+(j%4)*r/4;v=y-165+(j//4)*110
            wire(s,[(u,v),(u+r/4-6,v),(u+r/4-6,v+104),(u,v+104)],ice,go(t,.018*j,.27+.018*j),1)
            for n in range(4):s.line(u+8,v+16+18*n,u+8+(r*.21-15)*go(t,.12,.36+n*.06),v+16+18*n,space,3)
        q=ease(t,.31,.91)
        z=x+r*(q-.5)
        if q>0:
            m=c.re(a,2*r,660)
            s.im.paste(m.crop((0,0,round(q*m.width),660)),c.rr((2*x-r,2*y-330)))
        if 0<q<1:
            s.glow(z,y,121,brass,.65)
            s.line(z,y-186,z,y+186,brass,3)
    elif k=="panel-to-canvas":
        s.bg("#eae6dc")
        for j,label in enumerate(items):
            f=pop(t,.29+j*.116,.72+j*.116)
            v=y+(j-1)*94
            s.rect(w*.12,v-32,w*.36,64,None,11,"#d2cab8",2)
            u=w*(.30+.39*f)
            v-=89*sin(pi*f)
            r=w*(.36-.086*f)
            col=blend(milk,[gold,ice,pink][j],sat(f))
            s.rect(u-r/2,v-32-7*f,r,64+14*f,col,10,ink,1)
            s.txt(label,u+13,v,24,ink,820,r*.62)
            z=u-r*.39
            s.dot(z,v,10,ink)
            if t>.07*j+.03:s.path([(z-5,v),(z,v+5),(z+6,v-5)],milk,2)
        s.dot(x,y+171,19,blue)
        s.path([(x-7,y+171),(x+6,y+171),(x,y+165)],milk,2)
    elif k=="diagram-cascade":
        s.bg("#eeebdf")
        for j in range(6):
            u=x+w*((j-.5)*.418 if j<2 else (j-3.5)*.209)
            v=y+(-8 if j<2 else 133)
            start=.16+.27*(j>=2)
            left=x if j<2 else x+w*((j//2-1.5)*.418)
            trace(s,[(left,v-117),(left,v-75),(u,v-75),(u,v)],ease(t,start,start+.2),ink,1.5)
        for j,label in enumerate([txt]+items):
            level=0 if not j else 1 if j<3 else 2
            r=w*(.38,.245,.19)[level]
            u=x if not j else x+w*((j-1.5)*.418 if j<3 else (j-4.5)*.209)
            v=y+(-149,-8,133)[level]
            p=pop(t,level*.27,.24+level*.27)
            if p<=0:continue
            s.rect(u-r*p/2,v-33*p,r*p,66*p,(ink,blue,"#d7cdb8")[level],14)
            z=label if j else label[:round(len(label)*span(t,0,.19))]
            s.txt(z,u,v,26,ink if level==2 else milk,830,r*.85,o=p)
    elif k=="type-and-filter":
        s.bg("#ebeaf2")
        s.rect(w*.22,y-184,w*.56,58,milk,26,ink)
        s.txt(txt[:round(len(txt)*span(t,.01,.31))],x,y-155,25,ink,780,w*.5)
        q=ease(t,.26,.59);p=ease(t,.59,.94)
        imgs=(tiles(a),tiles(b))
        for j in (0,1,2,3,5,4):
            if j!=4:
                s.card(imgs[j%2],x+w*.24*(j%3-1),y-39+j//3*137,w*.223,121,9,1-q)
            else:
                s.card(a,x,y+(98-61*q)*(1-p),w*(.222+.276*q+.502*p),121+148*q+(h-269)*p,11*(1-p))
        if .3<t<.73:
            u=x+71*(1-q);v=y+44
            s.poly([(u,v),(u+8,v+42),(u+17,v+22),(u+38,v+14)],ice)
            s.dot(u,v,47*span(t,.52,.73),None,milk,2)
    else:raise ValueError(k)
