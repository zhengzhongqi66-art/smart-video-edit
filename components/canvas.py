"""从本机旧工程/atelier.py 提取可独立使用的基本绘图函数；不加载历史通稿、素材和时间轴。"""
F="#f6f7f3"; D="#272d2e"; L="#404748"
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from functools import lru_cache
from pathlib import Path
import cv2 as cv, numpy as np
cv.setNumThreads(1)
def sat(x):return min(1.,max(0.,x))
def rr(b):return tuple(round(e) for e in b)
def re(im,w,h):
 w=max(1,round(w));h=max(1,round(h))
 if im.size==(w,h):return im
 return Image.fromarray(cv.resize(np.asarray(im),(w,h),interpolation=cv.INTER_AREA if w<im.width else cv.INTER_CUBIC))
def fit(im,w,h,x=.5,y=.5):
 w,h=rr((w,h))
 ratio=max(w/im.width,h/im.height)
 # A very thin rule can cover less than one source pixel.
 cw=max(1,round(w/ratio));ch=max(1,round(h/ratio))
 if im.size==(cw,ch):return re(im,w,h)
 l=round((im.width-cw)*x);u=round((im.height-ch)*y)
 return re(im.crop((l,u,l+cw,u+ch)),w,h)
def default_font():
 system=Path("C:/Windows/Fonts/NotoSansSC-VF.ttf")
 if system.is_file():return system
 from components.typefaces import default_font as bundled
 return bundled()
@lru_cache(32)
def font(size,b,face=None):
 if face is not None:
  from io import BytesIO
  from components.typefaces import axes, content
  f=ImageFont.truetype(BytesIO(content(face)),round(size))
  variation=axes(face)
  if variation:
   f.set_variation_by_axes([b if tag=="wght" else default for tag,default in variation])
  return f
 f=ImageFont.truetype(str(default_font()),round(size))
 f.set_variation_by_axes([b])
 return f
@lru_cache(128)
def glyph(s,size,b,col,face=None):
 f=font(size,b,face)
 l,t,r,d=f.getbbox(s)
 m=Image.new('RGBA',(max(1,r-l+4),max(1,d-t+4)))
 ImageDraw.Draw(m).text((2-l,2-t),s,font=f,fill=col)
 return m
def alpha(m,q):return m.point(lambda x:int(x*sat(q))) if q<1 else m
def text(im,s,x,y,size,col=F,b=720,ax=0,o=1,lift=0,limit=None,face=None):
 if not s or o<=.001:return
 m=glyph(s,size,b,col,face)
 if limit and m.width>limit:
  m=m.resize((int(limit),round(m.height*limit/m.width)),Image.Resampling.LANCZOS)
 im.paste(m,rr((x-m.width*ax,y-m.height/2+(1-o)*lift)),alpha(m.getchannel(3),o))
def box(im,x,y,w,h,r=22,c=D,edge=None,stroke=2):
 ImageDraw.Draw(im).rounded_rectangle(rr((x,y,x+w,y+h)),radius=round(r),fill=c,outline=edge,width=stroke)
def line(im,x1,y1,x2,y2,col=L,w=2):
 ImageDraw.Draw(im).line(rr((x1,y1,x2,y2)),fill=col,width=w)
@lru_cache(16)
def mask(w,h,r):
 m=Image.new('L',(w,h),0)
 ImageDraw.Draw(m).rounded_rectangle((0,0,w-1,h-1),r,fill=255)
 return m
def place(im,m,x,y,r=0,o=1):
 if o<=0:return
 im.paste(m,rr((x,y)),alpha(mask(*m.size,r),o) if r or o<1 else None)
def tile(im,m,x,y,w,h,r=24,center=(.5,.5),o=1):
 place(im,fit(m,w,h,*center),x,y,r,o)
def circ(im,x,y,r,c=None,edge=None,w=2):
 ImageDraw.Draw(im).ellipse(rr((x-r,y-r,x+r,y+r)),fill=c,outline=edge,width=w)
