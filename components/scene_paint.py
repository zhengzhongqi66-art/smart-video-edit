"""Render a scene as bounded RGBA patches. Geometry is sampled once in world space."""
import cv2
import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

from components.scene import Scene, bounds, halo, margin
from components import optics
from components.scene_fx import composite, letter_sprite, mask_patch


def apply_effects(patch, effects, opacity, accent, origin=(0,0)):
    """Input has transparent padding. Stack order matters; use premultiplied blur."""
    for fx in effects:
        kind = fx["kind"]
        color = accent if fx["color"] == "accent" else fx["color"]
        radius = fx.get("radius",0)
        amount = fx.get("amount",1)
        if not amount:
            continue
        if kind in optics.LIGHTS:
            patch=optics.lighting(patch,fx,color,origin)
        elif kind == "blur":
            if radius:
                pixels=patch.convert("RGBa")
                if fx.get("depth_of_field"):
                    pixels=optics.defocus(pixels,radius)
                else:
                    pixels=pixels.filter(ImageFilter.GaussianBlur(radius))
                patch=pixels.convert("RGBA")
        elif kind == "tint":
            fill = Image.new("RGBA",patch.size,color)
            fill.putalpha(patch.getchannel("A"))
            patch = Image.blend(patch,fill,amount)
        else:
            mask = patch.getchannel("A")
            if radius:
                mask = mask.filter(ImageFilter.GaussianBlur(radius))
            if kind == "shadow":
                shifted = Image.new("L",patch.size)
                shifted.paste(mask,(round(fx["x"]),round(fx["y"])))
                mask = shifted
            under = Image.new("RGBA",patch.size,color)
            under.putalpha(mask.point(lambda x: min(255,round(x*amount))))
            patch = Image.alpha_composite(under,patch)
    if opacity != 1:
        patch.putalpha(patch.getchannel("A").point(lambda x: round(x*opacity)))
    return patch


def sprite(obj, i, accent, read):
    """Recover coverage from two solid mattes; never decode a source twice."""
    from motion import paint
    x,y,w,h = obj.box
    d = margin(obj.layer,obj.box)
    size = (w+2*d,h+2*d)
    layer = dict(obj.layer,box=[d,d,w,h])
    a,b = obj.window
    k = i-a
    if layer["kind"]=="chart":
        from components.charts import raster
        return raster(layer,k,b-a,w,h,accent).convert("RGBA").convert("RGBa"),x,y
    if layer["kind"]=="particles":
        cloud=optics.particles(layer,w,h,k/obj.fps,accent)
        box=cloud.getbbox()
        if not box:
            return None
        return cloud.crop(box).convert("RGBa"),x+box[0],y+box[1]
    if obj.letters:
        return letter_sprite(layer,size,accent,obj.extra(i)["letters"]).convert("RGBa"),x-d,y-d
    if layer["kind"]=="vector":
        from components.vector import raster
        from motion import ease
        progress = obj.draw.at(i) if obj.draw else (
            ease(k/layer["rise"],layer.get("curve","smooth")) if layer.get("rise") else 1)
        morph=(obj.morph[0],obj.morph[1].at(i)) if obj.morph else None
        data=raster(layer,w,h,accent,progress,morph=morph,tight=True)
        if data is None:
            return None
        art,left,top=data
        return art.convert("RGBa"),x+left,y+top
    image = read(k) if read is not None else None
    fetch = (lambda _: image) if image is not None else None
    if layer["kind"] in {"panel","focus","orbit","ruler"}:
        direct = Image.new("RGBA",size)
        paint(direct,layer,k,b-a,accent,fetch)
        return direct.convert("RGBa"), x-d, y-d
    black = Image.new("RGB",size)
    paint(black,layer,k,b-a,accent,fetch)
    white = Image.new("RGB",size,"white")
    paint(white,layer,k,b-a,accent,fetch)
    alpha = ImageOps.invert(ImageChops.subtract(white.getchannel(0),black.getchannel(0)))
    return Image.merge("RGBa",(*black.split(),alpha)), x-d, y-d


def warp(matrix, src, x, y, size):
    """Transform premultiplied pixels to avoid black edges around rotated glyphs."""
    w,h = size
    l,t,r,b = bounds((x,y,*src.size),matrix,2)
    l,t,r,b = max(l,0),max(t,0),min(r,w),min(b,h)
    if l>=r or t>=b:
        return None
    if np.array_equal(matrix[2],[0,0,1]):
        local = matrix[:2].copy()
        local[:,2] += local[:,:2] @ [x,y] - [l,t]
        buf = cv2.warpAffine(np.asarray(src),local,(r-l,b-t),flags=cv2.INTER_LINEAR)
    else:
        local=np.array([[1,0,-l],[0,1,-t],[0,0,1]]) @ matrix @ [[1,0,x],[0,1,y],[0,0,1]]
        buf=cv2.warpPerspective(np.asarray(src),local,(r-l,b-t),flags=cv2.INTER_LINEAR)
    im = Image.frombytes("RGBa",(r-l,b-t),buf.tobytes()).convert("RGBA")
    return im,l,t


def merge(parts):
    if len(parts)==1:
        return parts[0][:3]
    l,t = min(x for _,x,y,_ in parts), min(y for _,x,y,_ in parts)
    r,b = max(x+p.width for p,x,y,_ in parts), max(y+p.height for p,x,y,_ in parts)
    group = Image.new("RGBA",(r-l,b-t))
    for p,x,y,mode in parts:
        composite(group,p,x-l,y-t,mode)
    return group,l,t


class Renderer:
    def __init__(self, seg, canvas, layers, accent):
        self.scene = Scene(seg,canvas)
        self.layers = layers
        self.accent = accent
        self.size = tuple(canvas[:2])

    def _draw(self, name, i, states):
        node = self.scene.objects[name]
        if name not in states:
            return None
        m,opacity,fx = states[name]
        if node.layer is None:
            children = (self._draw(child,i,states) for child in self.scene.tree[name])
            parts = [p for p in children if p is not None]
            if not parts:
                return None
            patch,x,y = merge(parts)
        else:
            # Even transparent or off-screen layers advance their source exactly once.
            if not opacity and self.layers[node.index][3] is None:
                return None
            src = sprite(node,i,self.accent,self.layers[node.index][3])
            if src is None:
                return None
            if len(node.exposure)==1:
                painted = warp(m,*src,self.size)
            else:
                # Reuse the current decoded image: the shutter samples packaging transforms,
                # never advances the movie reader or asks for frames across a cut.
                samples=list(self.scene.exposures(name,i,m))
                if all(np.array_equal(m,mat) for mat,_ in samples):
                    painted=warp(m,*src,self.size)
                else:
                    parts=[]
                    for matrix,weight in samples:
                        p=warp(matrix,*src,self.size)
                        if p is not None:
                            parts.append((p,weight))
                    painted=optics.integrate(parts)
            if painted is None:
                return None
            patch,x,y = painted
            opacity *= node.layer.get("intensity",1)
        if not opacity:
            return None
        if fx:
            pad = halo(fx)
            w,h = self.size
            border = (min(pad,x),min(pad,y),min(pad,w-x-patch.width),min(pad,h-y-patch.height))
            patch = ImageOps.expand(patch,border,fill=(0,0,0,0))
            x -= border[0]
            y -= border[1]
        patch=apply_effects(patch,fx,opacity,self.accent,(x,y))
        if node.mask:
            mask_patch(patch,x,y,node.extra(i)["mask"])
        return patch,x,y,node.blend

    def draw(self, frame, i, plain):
        states = self.scene.state(i)
        for child in self.scene.tree[None]:
            if isinstance(child,int):
                plain(frame,self.layers[child],i,self.accent)
            else:
                part = self._draw(child,i,states)
                if part is not None:
                    composite(frame,*part)
