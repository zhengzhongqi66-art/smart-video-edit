from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)




def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    q=ease(t,.22,.79)
    if k=="line-carry-transition":
        z=round(w*2*ease(t,.31,.68))
        s.im.paste(a,(-z,0));s.im.paste(b,(a.width-z,0))
        u=w*(.09+.82*ease(t,.07,.93))
        s.line(0,y,u,y,ink,10);s.line(0,y,u,y,lime,4)
        s.dot(u,y,11,lime,ink,3)
    elif k=="whip-pan":
        movement=span(t,.27,.73)
        distance=.5*(1-cos(movement*pi))
        z=round(w*2*distance)
        s.im.paste(a,(-z,0));s.im.paste(b,(a.width-z,0))
        blur=round(sin(movement*pi)**3*226)
        if blur:s.im.paste(Image.fromarray(cv2.blur(np.asarray(s.im),(blur*2+1,1))))
    elif k=="mask-wipe":
        s.im.paste(a)
        r=pop(t,.06,.32)*.22+.78*ease(t,.32,.85)
        if r>0:
            m=Image.new("L",a.size)
            c.box(m,w*(1-r),h*(1-r),2*w*r,2*h*r,50*(1-r),255)
            s.im.paste(zoom(b,1+.46*(1-q),(.5,.5)),(0,0),m)
            if r<.97:s.rect(x-w*r/2,y-h*r/2,w*r,h*r,None,25*(1-r),milk,3)
    elif k=="glitch-displace":
        noise=np.random.default_rng(830+s.i)
        p=sin(pi*span(t,.24,.76))
        base=a if t<.5 else b
        arr=np.asarray(base).copy()
        for j in range(16):
            d=round(p*w*noise.uniform(-.48,.48))
            rows=arr[round(2*h*j/16):round(2*h*(j+1)/16)]
            if d:
                if abs(d)>w*.23:rows[:]=np.asarray(b if t<.5 else a)[round(2*h*j/16):round(2*h*(j+1)/16)]
                rows[:]=np.roll(rows,d,axis=1)
                rows[:,:,0]=np.roll(rows[:,:,0],round(35*p),axis=1)
        s.im.paste(Image.fromarray(arr))
    elif k=="theme-sweep-toggle":
        s.im.paste(a)
        u=mix(-.15,1.15,q)*w
        m=Image.new("L",a.size)
        ImageDraw.Draw(m).polygon([(0,0),(round(2*u+w*.24),0),(round(2*u-w*.24),2*h),(0,2*h)],255)
        s.im.paste(b,(0,0),m)
        s.line(u+w*.12,0,u-w*.12,h,milk,4)
        s.rect(x-66,y-32,132,64,ink if q<.5 else milk,32)
        s.dot(x+70*(q-.5),y,24,gold if q<.5 else blue)
    elif k=="invisible-cut":
        s.im.paste(a if t<.5 else b)
        u=w*(-1.1+3.2*ease(t,.1,.9))
        if abs(u-x)<1.3*w:
            s.poly([(u-w*.57,0),(u+w*.79,0),(u+w*.57,h),(u-w*.79,h)],ink)
            for j in range(-2,3):
                z=u+w*.16*j
                s.line(z+w*.11,0,z-w*.11,h,[heat,gold,milk,cyan,blue][j+2],w*.14)
            s.im.paste(Image.fromarray(cv2.blur(np.asarray(s.im),(121,1))))
    elif k=="versus-slam":
        p=span(t,.02,.42)**2
        s.bg("#f1dfae")
        for j,src in [(-1,a),(1,b)]:
            u=x+j*w*(.25+.7*(1-p))
            mask=Image.new("L",a.size)
            edge=u-j*w*.25
            ImageDraw.Draw(mask).polygon([(2*edge+150,0),(2*edge-150,2*h),(w+j*w,2*h),(w+j*w,0)],255)
            tile=solid(a.size,ink)
            tile.paste(src,(round((u-x)*2),0))
            s.im.paste(tile,(0,0),mask)
        if p>=1:
            z=pop(t,.42,.64)
            s.line(x+75,0,x-75,h,ink,12)
            s.dot(x,y,81*z,ink,milk,4)
            s.txt(txt,x,y,79*z,milk,960,max(1,127*z))
    elif k=="light-leak-burn":
        s.im.paste(a if t<.5 else b)
        v=span(t,.07,.95)
        for j,col in enumerate((heat,gold,"#fff5cf")):
            s.glow(w*(v*2.6-.65-j*.13),y+(j-1)*108,w*.89,col,sin(v*pi))
    elif k=="letterform-zoom":
        p=ease(t,.07,.81)
        s.im.paste(a)
        m=word(txt,300,ink,960,1.65*w)
        mask=np.asarray(m.getchannel(3))
        # Enter an actual opaque stroke rather than relying on the glyph centre.
        _,_,_,(u,v)=cv2.minMaxLoc(cv2.distanceTransform(np.uint8(mask>126),cv2.DIST_L2,3))
        z=.65+(.35+max(w,h)/10)*p**5
        mat=np.float32([[z,0,w-mix(m.width/2,u,ease(t,.1,.58))*z],
                        [0,z,h-mix(m.height/2,v,ease(t,.1,.58))*z]])
        mask=cv2.warpAffine(mask,mat,a.size)
        if p>.87:mask=np.maximum(mask,round(255*ease(p,.87,1)))
        s.im.paste(b,(0,0),Image.fromarray(mask))
    elif k=="gradient-transition":
        yy,xx=np.mgrid[-1:1:135j,-1:1:240j]
        a0=(xx+yy+2)/4
        r=np.hypot(xx+.44*cos(7*t),yy+.33*sin(7*t))*.77
        angle=(np.cos(np.arctan2(yy,xx)*2+t*9)+1)/2
        f=mix(mix(a0,r,ease(t,.07,.42)),angle,ease(t,.49,.87))
        gradient(s.im,[ink,"#5336ed",pink,"#ffc284",milk],f)
    else:raise ValueError(k)
