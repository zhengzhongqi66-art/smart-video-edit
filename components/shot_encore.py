from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


from components.spatial import (project, plane, frame, wire, sparks, glint, trace, cloud,
    pieces, parchment, space, ice, brass, rose, midnight, chrome, tiles)

@lru_cache(8)
def dots(text,size,limit,seed):
    tile=word(text,size,ice,930,limit)
    rows,cols=np.nonzero(np.asarray(tile.getchannel(3))>99)
    if len(rows)==0:raise ValueError("文案未产生可见字形")
    ids=np.random.default_rng(seed).choice(len(rows),12500)
    return np.column_stack((cols[ids]-tile.width/2,rows[ids]-tile.height/2))

def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    s.bg(midnight)
    if k=="grain-dissolve":
        start=items[0];r=w*.76
        f=ease(t,.12,.81)
        size1=min(79,1.8*r/max(1,len(start)))
        size2=min(138,1.8*r/max(1,len(txt)))
        source=dots(start,int(size1*2),round(2*r),7)
        dest=dots(txt,int(size2*2),round(2*r),13)
        q=sin(f*pi)
        if .02<f<.98:
            s.rect(x-r*.57,y-109,r*1.14,218,None,0,space,1)
            for j in range(68):
                u=x-r*.57+r*1.14*j/68
                s.line(u,y-103,u+6,y-113,space,1)
                s.line(u,y+114,u+6,y+104,space,1)
        s.glow(x,y,295,"#532dce",f*.54)
        if f<.18:s.txt(start,x,y,size1,parchment,930,r,o=1-ease(f,0,.18))
        if f>.8:s.txt(txt,x,y,size2,ice,930,r,o=ease(f,.8,1))
        if 0<f<1:
            seed=cloud(242,len(source))
            pts=source*(1-f)+dest*f+seed[:,:2]*q*(105,152)
            pts+=np.sin(seed[:,:2]*14+23*t)*q*31
            points=np.rint(pts+(w,h)).astype("int32")
            px=np.zeros((int(h*2),int(w*2)),np.uint8)
            mask=(points[:,0]>=0)&(points[:,0]<px.shape[1])&(points[:,1]>=0)&(points[:,1]<px.shape[0])
            px[points[mask,1],points[mask,0]]=round(253*min(1,f*16,(1-f)*16))
            pixels=cv2.dilate(px,np.ones((3,3),np.uint8))
            s.im.paste(blend(parchment,ice,f),(0,0,*s.im.size),Image.fromarray(pixels))
    elif k=="outro-group-photo-launch":
        s.glow(x,y,380,"#724832",.55)
        sparks(s,310)
        imgs=(tiles(a,396),tiles(b,396))
        for j in range(12):
            theta=tau*j/12+.12*(1-t)
            z=1-.22*cos(2*theta)
            p=pop(t,.023*j,.44+.023*j)
            u=x+cos(theta)*w*(.364+.61*(1-p))
            v=y+sin(theta)*(157+(1-p)*390)
            frame(s,imgs[j%2],u,v,w*.148*z,76*z,sin(theta)*.21,
                  (1-p)*1.47,.16*sin(2*theta)+(1-p)*1.7,edge=brass)
        s.txt(txt,x,y,67,parchment,930,w*.456,o=go(t,.29,.7))
        glint(s,x+(ease(t,.44,.86)-.5)*w*.41,y+45,39*sin(pi*span(t,.44,.86)))
    elif k=="ui-strip-away-outro":
        p=ease(t,.33,.67)
        s.card(a,x,y-26,w*.56,260,9,1-p)
        for j in (-1,1):
            u=x+j*w*(.37+.42*ease(t,.15,.49))
            s.rect(u-.075*w,y-153,w*.15,285,space,11)
            for m in range(6):s.rect(u-w*.054,y-121+38*m,w*(.098-.008*(m%3)),11,violet,6)
        for j in range(18):
            z=ease(t,.19+.01*j,.54+.01*j)
            s.rect(x+(j-9)*w*.047,y+162+h*z,w*.044,35,ice if j%4==1 else violet,5)
        q=pop(t,.28,.72)
        f=1-ease(t,.67,.85)
        if f>0:
            r=(145+122*q)*f;v=y-189*(1-q)
            s.rect(x-r/2,v-26*f,r,52*f,ice,26)
            s.txt(items[0],x,v,23,ink,920,max(1,r*.85),o=f)
            if t<.36:
                u=x+w*.26*(1-go(t,.02,.22))
                s.poly([(u,v),(u+10,v+32),(u+18,v+19),(u+33,v+17)],milk)
        s.txt(txt,x,y,91,parchment,930,w*.77,o=ease(t,.76,.91))
    elif k=="input-morph-assemble":
        s.bg("#eee9da")
        p=sat(pop(t,.28,.78));f=ease(t,.59,.9)
        u=x-48*p
        r=mix(w*.66,28,p);d=mix(88,147,p)
        s.rect(u-r/2,y-d/2,r,d,midnight,37*(1-p))
        if t<.39:
            q=go(t,.19,.39)
            s.txt(items[0],x-35,y-182*q,27,parchment,730,w*.45,o=1-q)
            s.dot(x+w*.285,y,24*(1-q),rose)
            if q<.6:s.path([(x+w*.285-9,y),(x+w*.285+7,y),(x+w*.285,y-7)],ink,2)
        if p>.6:
            for j in (-1,1):
                v=y+60*j
                s.rect(u-14,v-14,121*f,28,midnight)
            s.poly([(u+4,y+47),(u+36,y+47),(u+36+70*f,y+47-94*f),(u+4+70*f,y+47-94*f)],rose)
            s.txt(txt,x,y+139,42,ink,910,w*.55,o=f)
    else:raise ValueError(k)
