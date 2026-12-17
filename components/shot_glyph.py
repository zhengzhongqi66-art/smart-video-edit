from components.stage import (ink, milk, lime, cyan, violet, gold, navy, heat, pink, blue,
    mix, ease, span, go, pop, sat, blend, zoom, c, np, Image, ImageDraw, ImageFilter,
    sin, cos, pi, tau, exp, sqrt, solid, word, stamp, warp, gradient, cv2, lru_cache)


@lru_cache(9)
def tube(z,col):
    m=word(z,235,col,900,1580)
    a=np.pad(np.asarray(m.getchannel(3)),18)
    edge=cv2.morphologyEx(a,cv2.MORPH_GRADIENT,np.ones((6,6),np.uint8))
    halo=cv2.GaussianBlur(edge,(23,23),6)
    out=Image.new("RGBA",(a.shape[1],a.shape[0]),col)
    out.putalpha(Image.fromarray(cv2.addWeighted(edge,1,halo,1.4,0)))
    return out

def draw(s):
    k,t,x,y,w,h=s.k,s.t,s.x,s.y,s.w,s.h
    a,b,txt,items=s.a,s.b,s.text,s.items
    if k=="neon-triple-marquee":
        for j,(z,col) in enumerate(zip(items,[cyan,pink,lime])):
            v=y+(j-1)*138
            m=tube(z,col)
            gap=m.width/2+30
            dx=(1 if j%2 else -1)*t*gap
            for n in range(-4,5):
                u=x+dx+n*gap
                if -gap<u<w+gap:stamp(s.im,m,u*2,v*2)
    elif k=="outline-word-fill":
        s.bg(milk)
        z=1+2.2*(1-go(t,0,.48))
        m=word(txt,386,ink,900,w*1.6)
        f=m.getchannel(3)
        edge=Image.fromarray(cv2.dilate(np.asarray(f),np.ones((9,9),np.uint8)))
        layer=Image.new("RGBA",m.size,ink)
        layer.putalpha(edge)
        inside=solid(m.size,milk)
        cut=int(m.height*(1-ease(t,.32,.84)))
        inside.paste(heat,(0,cut,m.width,m.height))
        layer.paste(inside,(0,0),f)
        stamp(s.im,c.re(layer,m.width*z,m.height*z),2*x,2*y)
    elif k=="text-as-mask":
        s.bg(milk)
        m=word(txt,595,ink,960,w*1.7)
        cut=zoom(a,1.17+t,(t,.5))
        if s.demo:cut=Image.blend(cut,solid(a.size,"#091348"),.49)
        left,top=round(w-m.width/2),round(h-m.height/2)
        s.im.paste(cut.crop((left,top,left+m.width,top+m.height)),(left,top),m.getchannel(3))
        s.line(w*.08,y-170,w*(.08+.84*ease(t)),y-170,ink,1)
        s.dot(w*.08+w*.84*ease(t),y+173,8,heat)
    elif k in ("text-on-path","letter-drop-physics","drift-assembly","letterspace-materialize"):
        path=k=="text-on-path";drop=k=="letter-drop-physics";fog=k=="drift-assembly"
        if path:s.bg("#dfefac")
        if drop:s.bg("#5d31db")
        if fog:
            s.bg("#13203c")
            s.glow(x+120*cos(t*5),y,340,blue,.5)
        n=len(txt);step=min(144,w*.83/n)
        if drop:s.line(w*.07,y+step*.58,w*.93,y+step*.58,lime,2)
        if path:
            def track(u):return y+103*sin((u/w)*tau+.6)*(1-ease(t,.62,.89))
            s.path([(u,track(u)+61) for u in range(0,int(w)+4,4)],"#91aa50",1)
        for j,char in enumerate(txt):
            u=x+step*(j-(n-1)/2);v=y;rot=0
            start=.32*j/max(1,n-1)
            q=go(t,start,start+.48)
            opacity=q
            if path:
                u+=(w-u+w*.34)*(1-q)
                v=track(u)
                rot=-30*cos(u/w*tau+.6)*(1-ease(t,.62,.88))
            elif drop:
                r=span(t,start,start+.28)
                flight=max(0,t-start-.28)
                v-=h*.68*(1-r*r)+abs(sin(flight*23))*108*exp(-flight*9)
                rot=(1-r)*(45 if j%2 else -45)
            elif fog:
                u+=cos(j*5)*270*(1-q);v+=sin(j*5)*250*(1-q)
            else:
                q=ease(t,.03,.72)
                u=x+(u-x)*(1.8-.8*q)
                opacity=1
            if not char.strip() or opacity<.005:continue
            m=word(char,step*1.75,ink if path else (lime if drop and j%2 else milk),890,step*1.94)
            if rot:m=m.rotate(rot,Image.Resampling.BICUBIC,expand=True)
            if fog and q<.91:m=m.filter(ImageFilter.GaussianBlur((1-q)*23))
            if k=="letterspace-materialize":
                cut=round(m.height*q)
                m=m.crop((0,0,m.width,max(1,cut)))
                v-=(1-q)*step*.38
                if q<1:s.line(u-step*.36,v+m.height/4,u+step*.36,v+m.height/4,cyan,2)
            stamp(s.im,m,u*2,v*2,opacity)
    elif k=="brand-ink-open":
        s.bg("#efe4cf")
        q=go(t,0,.26)
        for j in (-1,1):
            u=x+w*.33*j
            s.line(u,y-130*q,u,y+130*q,ink,1)
            s.line(x,y+99*j,x+j*w*.4*q,y+99*j,ink,1)
            s.line(x,y+99*j,x-j*w*.4*q,y+99*j,ink,1)
            s.dot(u,y+99*j,5,heat)
        for j,char in enumerate(txt):
            start=.1+.36*j/len(txt)
            q=go(t,start,start+.08)
            step=min(85,w*.56/len(txt))
            s.txt(char,x+(j-(len(txt)-1)/2)*step,y-15-40*(1-q),step,ink,880,step,.5,q)
        s.txt(items[0][:round(len(items[0])*span(t,.41,.8))],x,y+62,17,heat,700,w*.54)
    elif k=="lead-word-zoom-assemble":
        s.bg("#ff522c")
        q=pop(t,.28,.63)
        s.txt(txt,x-w*.27*q,y,235*(1-.58*q)+14*t,ink,950,w*(.82-.57*q))
        s.txt(items[0],x+w*.12,y+185*(1-q),96,milk,920,w*.49,o=q)
    elif k=="logo-shrink-wordmark-lockup":
        q=pop(t,.07,.68)
        u=x-w*.217*q
        for j in range(6):
            r=(246-21*j)*(1-q)+q*(52-j*5)
            start=60*j+240*ease(t)
            s.arc(u,y,r,start,start+264+96*sat(q),[cyan,violet,pink][j%3],6)
        s.txt(txt,x+w*.10,y,100,milk,890,w*.43,o=ease(t,.44,.84))
    else:raise ValueError(k)
