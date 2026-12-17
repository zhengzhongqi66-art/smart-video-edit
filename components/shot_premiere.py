from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


from components.spatial import (project, plane, frame, wire, sparks, glint, trace, cloud,
    pieces, parchment, space, ice, brass, rose, midnight, chrome, tiles)


def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    s.bg(midnight)
    if k=="dataviz-landscape-open":
        sparks(s,90,ice)
        for j in range(67):
            p=j/66
            pts=[]
            for m in range(130):
                u=m/129
                r=1-u
                v=y+49+98*r*r+132*(p-.5)*cos(8*u+4*t)+38*sin(9*u+3*t+1.7*p)
                v+=65*sin(u*5+8*p+t*2)*r
                pts.append((w*u,v))
            col=blend("#193495",ice,.45+.45*sin(j*.12+t*6))
            s.path(pts,col,1.5 if j%7==0 else .5)
            if j%5==0:
                u,v=pts[int(129*((.089*j+.91*t)%1))]
                s.dot(u,v,3,brass)
                if s.demo and j%3==0:s.txt(f"T / {j:02}",u,v-15,10,ice,630)
        s.txt(txt,x,y-107,69,parchment,860,w*.72,o=go(t,.14,.58))
        s.line(x-w*.21*ease(t,.2,.7),y-52,x+w*.21*ease(t,.2,.7),y-52,ice,1)
    elif k=="fracture":
        sparks(s)
        for j,m in enumerate(pieces(a,5,5)):
            u=j%5-2;v=j//5-2;r=sqrt(u*u+v*v)
            f=1-go(t,.048*r,.34+.048*r)+ease(t,.65+.027*r,.91+.027*r)
            phi=j*2.4
            z=.88+.09*cos(t*pi)
            frame(s,m,x+u*w*z/5+f*(u*120+210*sin(phi)),y+v*h*z/5+f*(v*126+280*cos(phi)),
                  w*z/5+1,h*z/5+1,f*2.2,f*sin(phi),f*phi*.14,z=f*(j%5)*37,
                  edge=ice if f>.09 else None)
    elif k=="magician-card-flourish":
        sparks(s,155,ice)
        q=go(t,.12,.81);f=sin(pi*q)
        u=x+w*.245*sin(tau*q);v=y-99*f
        s.glow(u,v,260,"#6649ff",.55)
        if q>0:
            frame(s,a,u,v,w*.57*q,311*q,sin(4*pi*q)*1.19,.2*f,4*pi*q-.08*q,edge=brass)
        glint(s,x,y,195*sin(pi*span(t,0,.38)),ice,t*4)
        glint(s,x+w*.27,y-158,68*sin(pi*span(t,.68,1)),brass,.3)
    elif k=="orbit-ring-title-open":
        sparks(s,160)
        imgs=[tiles(a),tiles(b)]
        r=w*.335
        for v,j,u in sorted((sin(tau*(j/8+t*.23)),j,cos(tau*(j/8+t*.23))) for j in range(8)):
            size=w*.177*(1+v*.16)
            s.card(imgs[j%2],x+r*u,y+155*v,size,size*.58,7)
        s.txt(txt,x,y,78*max(.01,pop(t,.07,.54)),brass,880,w*.41)
    elif k=="spotlight-hero-card":
        s.grid(52,space)
        p=ease(t,.02,.48)
        u=x+(p-1)*w*.58
        s.poly([(x+153,0),(x+180,0),(u+213,y+141),(u-161,y+141)],"#2c2230")
        s.glow(u,y,266,brass,.74)
        q=pop(t,.26,.68)*(1-ease(t,.82,1))
        pts=frame(s,a,x,y-41*q,w*(.34+.18*q),186+81*q,.66*(1-p)-q*.19,-.16*q,-.042*q,edge=brass)
        tip=wire(s,pts,parchment,(2*span(t,.25,.94))%1,3)
        if tip:glint(s,*tip,43)
        s.txt(txt,x,y+143,36,parchment,730,w*.64,o=p)
    elif k=="stroke-segment-build":
        s.bg("#efe9d8")
        m=word(txt,316,midnight,960,w*1.6)
        arr=np.asarray(m.getchannel(3))
        h0,w0=arr.shape
        layer=Image.new("L",m.size,0)
        for j in range(48):
            start=((j*31)%48)/80
            q=go(t,start,start+.235)
            if q<=0:continue
            u=j%12;v=j//12
            box=c.rr((u*w0/12,v*h0/4,(u+1)*w0/12,(v+1)*h0/4))
            f=Image.fromarray(arr[box[1]:box[3],box[0]:box[2]])
            layer.paste(f,(box[0],box[1]+round((1-q)*sin(j*2)*122)),f)
        left,top=c.rr((w-w0/2,h-h0/2))
        s.im.paste(midnight,(left,top,left+w0,top+h0),layer)
        s.dot(x+w*.394,y-99,11*go(t,.62,.86),rose)
    elif k=="flying-words":
        sparks(s,230,ice)
        for r,j in sorted((((j/22+t*1.32)%1),j) for j in range(22)):
            ang=j*2.399
            z=1/(1.13-r)
            u=x+cos(ang)*w*.19*z
            v=y+sin(ang)*102*z
            s.txt(items[j%6],u,v,max(5,17*z),brass if j%3 else ice,840,w*.35,
                  o=sin(pi*r)**.6*(1-ease(t,.62,.85)))
        s.txt(txt,x,y,102,parchment,920,w*.7,o=ease(t,.58,.84))
    elif k=="word-relay-geometry":
        j=min(2,int(3*t));f=t*3-j
        if j==0:
            for m in range(68):
                a0=360*m/68+90*go(f)
                s.arc(x,y,166,a0,a0+2,ice,2)
            angle=300*go(f)-112
            s.arc(x,y,161,angle-86,angle,brass,5)
            glint(s,x+161*cos(angle*pi/180),y+161*sin(angle*pi/180),33)
        elif j==1:
            for m,col in enumerate((ice,pink,gold)):
                theta=tau*m/3
                u=x+cos(theta)*(80-33*go(f));v=y+sin(theta)*(80-33*go(f))
                s.arc(u,v,118,0,360*go(f,.09*m,.64+.09*m),col,3)
        else:
            for m in range(34):
                r=114+2.3*m
                start=13*m+155*f
                s.arc(x,y,r,start,start+152,blend(violet,cyan,m/34),1)
        s.txt(items[j],x,y+25*(1-go(f,0,.36)),67,parchment,930,224)
    else:raise ValueError(k)
