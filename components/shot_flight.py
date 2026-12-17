from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


from components.spatial import (project, plane, frame, wire, sparks, glint, trace, cloud,
    pieces, parchment, space, ice, brass, rose, midnight, chrome, tiles)


def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    s.bg(midnight)
    if k=="basic-3d-scene":
        sparks(s,175,ice)
        locs=[(-.27,-.18,-.45,.16),(.24,-.16,.39,-.15),(.02,.24,-.28,.09),(0,0,0,0)]
        j=min(2,int(t*3));f=ease(t*3-j,.25,.86)
        xx,yy,rot,roll=[mix(m,n,f) for m,n in zip(locs[j],locs[j+1])]
        mag=2.27-1.35*sin(pi*f) if j<2 else mix(2.27,.95,f)
        for m,(u,v,r,z) in enumerate(locs[:3]):
            frame(s,b if m==1 else a,x+(u-xx)*mag*w,y+(v-yy)*mag*h,
                  w*.32*mag,157*mag,r-rot,0,z-roll,edge=ice)
    elif k=="graze-face-tour":
        q=ease(t,.04,.95)
        u=x+(q-.5)*w*.82;v=y+57*cos(pi*q)
        pts=frame(s,a,u,v,w*1.93,h*1.28,.36-.7*q,.98-.35*q,-.26+.49*q,edge=brass)
        for j in range(3):
            p=span(t,.05+j*.24,.37+j*.24)
            f=pts[j];g=pts[(j+1)%4]
            if 0<p<1:glint(s,mix(f[0],g[0],p),mix(f[1],g[1],p),73,brass)
    elif k in ("overhead-tabletop-drop","drone-dive-landing"):
        dive=k.startswith("drone")
        p=ease(t,.22,.66) if not dive else ease(t,.16,.6)
        q=pop(t,.45,.93) if not dive else pop(t,.27,.85)
        r=w*mix(.215 if dive else .32,.88,q)
        d=h*r/w
        tilt=(.18 if dive else .98)*(1-q)
        shift=(1-p)*w*(.22 if dive else .61)
        imgs=(tiles(a,416),tiles(b,416))
        for v in range(-2,3):
            for u in range(-3,4):
                xx=x+u*(r+12)+shift;yy=y+v*(d+12)*cos(tilt)-(1-p)*h*.16
                if abs(xx-x)>x+r or abs(yy-y)>y+d:continue
                main=not (u or v)
                frame(s,a if main else imgs[(u+v)%2],xx,yy,r,d,.12*(1-p),tilt,
                      (1-p)*.32 if dive else 0,-v*54*(1-q),edge=brass if main else None)
        if dive:
            for j in range(4):
                phi=(j+.5)*pi/2
                r=97+113*ease(t,.03,.74)
                s.arc(x,y,r,phi*180/pi-9,phi*180/pi+9,brass,2)
    elif k=="exploded-view":
        q=ease(t,.01,.32)*(1-ease(t,.67,.98))
        s.grid(45,space)
        cut=pieces(a,3,3)
        for j in range(9):
            u=j%3-1;v=j//3-1
            p=ease(t,.12+j*.026,.39+j*.026)*(1-ease(t,.64-j*.012,.96-j*.012))
            dx=(.115*u+.045*v)*p
            dy=(64*v-19*u)*p
            xx=x+w*(u*.207+dx);yy=y+95*v+dy
            if p>.1:s.line(x+w*u*.207,y+95*v,xx,yy,ice,.8)
            frame(s,cut[j],xx,yy,w*.207+1,96,.63*q,-.53*q,.04*q,
                  p*(1-j%3)*124,edge=ice if p>.1 else None)
    elif k=="steep-tilt-glide":
        p=ease(t,.04,.93)
        s.grid()
        for m in (2,1,0):
            u=x+(p-.5)*w*.69-m*14
            if m and (p<.08 or p>.92):continue
            src=a if m==0 else tiles(a,332).point(lambda z:z//(m+2))
            pts=frame(s,src,u,y,w*1.06,348,-.92,.08,-.092,edge=ice if not m else violet)
        glint(s,*pts[1],28,ice)
    elif k=="bullet-time-freeze-orbit":
        # Pause the chart clock only. Camera and rim lights continue to move.
        p=min(.5,t/.6)+max(0,t-.7)/.6
        q=sin(pi*span(t,.3,.7))**2
        src=solid((1120,610),space)
        for j in range(7):c.line(src,50,65+75*j,1070,65+75*j,"#45455d",2)
        for j in range(12):
            f=span(p,.02*j,.66+.02*j)
            v=(174+282*((j*7)%13)/13)*f
            c.box(src,76+j*82,514-v,54,max(1,v),8,ice if j%3 else brass)
        pts=frame(s,src,x,y,w*.7,297,-q*.94,q*.21,-q*.09,edge=cyan)
        if q>.1:
            for j in range(3):
                wire(s,[(u+12*j*q,v-9*j*q) for u,v in pts],violet,1,1)
            glint(s,*pts[1],61*q,ice)
    elif k=="terminal-3d":
        sparks(s,140,ice)
        f=min(2,int(t*3))
        r=t*3-f
        move=ease(r,.61,.99) if f<2 else 0
        ix=f+move
        for j in range(3):
            gap=j-ix
            if abs(gap)>1.28:continue
            card=solid((960,514),"#171d2e")
            c.box(card,0,0,960,65,1,"#283048")
            for m,col in enumerate((rose,brass,ice)):c.circ(card,33+m*31,33,8,col)
            local=t*3-j
            cmd=items[j*2]
            c.text(card,"> "+cmd[:round(len(cmd)*span(local,0,.31))],60,172,49,ice,660,limit=836)
            c.text(card,items[j*2+1],61,275,44,parchment,720,o=go(local,.3,.49),limit=825)
            c.box(card,64,412,830*max(.002,go(local,.14,.56)),7,2,violet)
            mag=1-.45*abs(sin(pi*ix))
            frame(s,card,x+w*.71*gap*mag,y+gap*93,w*.65*mag,306*mag,.68*gap,.1*gap,-.16*gap,edge=ice)
    else:raise ValueError(k)
