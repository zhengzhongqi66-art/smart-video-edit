"""Single treble melody visualisation, not a printed critical edition."""
from bisect import bisect_right
import cv2 as cv
import numpy as np
from .flowfx import envelope, shape_dust


def strip(layer,i,w,h):
    events=layer["events"]
    j=bisect_right(events,[i,128])-1
    # Interpolate between attacks rather than advancing at a fixed BPM.
    if j<0:
        cursor=(i-events[0][0])/12
    elif j==len(events)-1:
        cursor=j+(i-events[j][0])/max(12,events[j][2])
    else:
        cursor=j+(i-events[j][0])/(events[j+1][0]-events[j][0])
    mask=np.zeros((h,w),np.uint8)
    gap=max(3,min(h/17,w/66))
    for k in range(-2,3):
        y=round(h/2+k*gap)
        cv.line(mask,(0,y),(w-1,y),115,1,cv.LINE_AA)
    dust=np.zeros_like(mask)
    for k in range(max(0,j-11),min(len(events),j+13)):
        start,pitch,duration=events[k]
        u=.5+(k-cursor)/20
        if not 0<u<1:
            continue
        x=round(u*w)
        pitch=int(pitch)
        degree=(pitch//12-5)*7+(0,0,1,1,2,3,3,4,4,5,5,6)[pitch%12]-6
        y=round(h/2-np.clip(degree,-9,9)*gap/2)
        stem=1 if degree>=0 else -1
        radius=max(2,round(.59*gap))
        value=255 if j==k else 185
        if abs(degree)>=6:
            for step in range(6,min(abs(degree),9)+1,2):
                ly=round(h/2-stem*step*gap/2)
                cv.line(mask,(x-2*radius,ly),(x+2*radius,ly),148,1,cv.LINE_AA)
        cv.ellipse(mask,(x,y),(radius,max(1,round(.4*gap))),-22,0,360,value,-1,cv.LINE_AA)
        sx=x-stem*(radius-1)
        cv.line(mask,(sx,y),(sx,round(y+stem*gap*3.2)),value,max(1,round(gap/8)),cv.LINE_AA)
        if pitch%12 in (1,3,6,8,10):
            cv.putText(mask,"#",(x-3*radius,y+radius//2),cv.FONT_HERSHEY_SIMPLEX,gap/32,value,1,cv.LINE_AA)
        if u>.72:
            left=max(0,x-radius*3)
            patch=np.zeros((h,w-left),np.uint8)
            patch[:,:4*radius+1]=mask[:,left:left+4*radius+1]
            dots=shape_dust(patch,min(1,(u-.72)/.25),layer.get("dust",.75),k)
            dust[:,left:]=cv.max(dust[:,left:],dots)
    band=cv.multiply(mask,np.broadcast_to(np.uint8(255*envelope(np.arange(w)/w)),mask.shape),scale=1/255)
    return cv.max(band,dust)
