"""Original synthetic calibration clip and beat. No measurement data is passed to tracking."""
import math
import subprocess as sp
import wave

import numpy as np
from PIL import Image
from components import canvas as c
from components.scene_preset import disc, INK, PAPER, HOT
import motion

N=144
FPS=24
RAMP=[[0,0],[36,60,"smooth"],[72,84],[84,84],[143,143]]


def center(i):
    phase=i/(N-1)*math.tau
    return round(480-256*math.cos(phase)),round(267+68*math.sin(phase*2))


def artwork(stage):
    bg=Image.new("RGB",(960,540),PAPER)
    c.text(bg,"循声",48,57,44,INK,920)
    c.text(bg,"S O U N D    /    M O T I O N",168,60,15,INK,800)
    c.line(bg,48,102,912,102,INK,2)
    for x in range(48,913,24):
        c.line(bg,x,102,x,111 if x%144 else 120,INK,1)
    for x in range(48,913,48):
        for y in range(150,405,48):
            c.circ(bg,x,y,1,"#c8c5b9")
    c.line(bg,48,424,912,424,INK,2)
    for i,title in enumerate(("低频   BASS","中频   MID","高频   AIR")):
        c.text(bg,title,48+i*288,475,16,INK,780)
    record=disc().resize((164,164),Image.Resampling.LANCZOS)
    mask=Image.new("L",record.size)
    c.circ(mask,82,82,81,255)
    cmd=motion.FF+["-f","rawvideo","-pix_fmt","rgb24","-s","960x540","-r",str(FPS),
        "-i","pipe:0","-an","-c:v","libx264","-crf","13","-threads","3","-pix_fmt","yuv420p",str(stage/"disc.mp4")]
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        for i in range(N):
            im=bg.copy()
            x,y=center(i)
            c.text(im,"源帧    %03d"%i,912,58,21,INK,780,1)
            c.circ(im,48+864*i/(N-1),102,7,HOT)
            c.circ(im,x+5,y+6,81,"#d0ccbf")
            im.paste(record.rotate(-1.3*i,Image.Resampling.BILINEAR),(x-82,y-82),mask)
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("测试片编码失败")


def music(stage):
    rate=48000
    t=np.arange(rate*6)/rate
    q=t%.5
    beat=((t+.25)*2).astype(int)%12
    root=np.take([110,165,196,220,147,165,220,247,196,165,147,110],beat)
    bass=.38*np.exp(-q*12)*np.sin(2*np.pi*(57*q-2*np.exp(-q*40)))
    bell=(t+.25)%.5
    pluck=.23*np.exp(-bell*9)*(np.sin(2*np.pi*root*4*bell)+.35*np.sin(2*np.pi*root*8*bell))
    tick=t%.125
    noise=np.diff(np.random.default_rng(19).normal(size=len(t)+1))
    hat=.045*noise*np.exp(-tick*95)*(1+(t*8).astype(int)%2)
    mix=(bass+pluck+hat)*np.clip((6-t)*12,0,1)
    with wave.open(str(stage/"rhythm.wav"),"wb") as out:
        out.setparams((1,2,rate,0,"NONE","not compressed"))
        out.writeframes(np.int16(np.clip(mix,-.95,.95)*32767).tobytes())
