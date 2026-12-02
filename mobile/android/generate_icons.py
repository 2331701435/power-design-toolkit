"""Render the project's own inductor mark; requires Pillow only at asset-authoring time."""
from pathlib import Path
from PIL import Image, ImageDraw

MOBILE = Path(__file__).resolve().parent.parent
NAVY = '#132b43'
TEAL = '#25d0bc'
WHITE = '#f5fbff'

def icon(size, transparent=False):
    scale = 4
    image = Image.new('RGBA', (size*scale, size*scale), (0,0,0,0) if transparent else NAVY)
    d = ImageDraw.Draw(image)
    k = size*scale/108
    def line(points, color, width=4):
        d.line([(x*k,y*k) for x,y in points], fill=color, width=round(width*k))
    line([(22,60),(30,60)], WHITE)
    line([(78,60),(86,60)], WHITE)
    for left in (30,46,62):
        d.arc((left*k,44*k,(left+16)*k,76*k),180,360,fill=TEAL,width=round(4*k))
    for x in (19,89):
        d.ellipse(((x-3.5)*k,56.5*k,(x+3.5)*k,63.5*k),fill=WHITE)
    line([(41,78),(67,78)],TEAL,2)
    return image.resize((size,size),Image.Resampling.LANCZOS)

def splash(size):
    image=Image.new('RGB',size,NAVY)
    side=max(1,round(min(size)*0.30))
    mark=icon(side)
    image.paste(mark,((size[0]-side)//2,(size[1]-side)//2),mark)
    return image

res=MOBILE/'android/app/src/main/res'
for path in res.glob('mipmap-*/*.png'):
    with Image.open(path) as image: size=image.width
    icon(size, 'foreground' in path.name).save(path)
for path in res.glob('drawable*/splash.png'):
    with Image.open(path) as image: size=image.size
    splash(size).save(path)
assets=MOBILE/'ios/App/App/Assets.xcassets'
icon(1024).convert('RGB').save(assets/'AppIcon.appiconset/AppIcon-512@2x.png')
for path in (assets/'Splash.imageset').glob('*.png'):
    with Image.open(path) as image: size=image.size
    splash(size).save(path)
