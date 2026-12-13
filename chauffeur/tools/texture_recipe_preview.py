"""CPU contact sheets of authored maps at real scale; no renderer or service.

python tools/texture_recipe_preview.py [--output shots/mat43]
Each sample is a 2 x 2 ft square, 384 px, sampled from the encoded JPEGs.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_texture_recipes as recipes

SIZE = 384
LABEL = 54


def sample(pixels, tile):
    """Bilinear repeat sampling, including Three's image-Y/uphill convention."""
    y, x = np.meshgrid((np.arange(SIZE)+.5)/SIZE*2/tile[1],
                       (np.arange(SIZE)+.5)/SIZE*2/tile[0], indexing='ij')
    h, w = pixels.shape[:2]
    x, y = (x*w) % w, (y*h) % h
    ix, iy = x.astype(int), y.astype(int)
    fx, fy = (x-ix)[..., None], (y-iy)[..., None]
    return ((pixels[iy,ix]*(1-fx)+pixels[iy,(ix+1)%w]*fx)*(1-fy)
            +(pixels[(iy+1)%h,ix]*(1-fx)+pixels[(iy+1)%h,(ix+1)%w]*fx)*fy)


def tint_for(mid):
    if mid == 'brick_painted':
        return '#e8e4dc'
    if not recipes.RECIPES[mid][2]:
        return '#ffffff'
    return '#4a4a48' if mid in ('architectural_shingle', 'three_tab_shingle',
                               'cedar_shake_roof', 'slate_roof') else '#d9d4c4'


def render(albedo, normals, tint, angle):
    # Angle measured from the surface normal, upper-left azimuth. The default
    # 30 degrees is a light at 60 degrees elevation above the sample plane.
    theta = np.deg2rad(angle)
    light = np.array([-np.sin(theta)/np.sqrt(2), np.sin(theta)/np.sqrt(2), np.cos(theta)])
    shade = .20 + .80*np.maximum(0, normals@light)
    colour = recipes._linear(np.array([int(tint[i:i+2],16)/255 for i in (1,3,5)]))
    return recipes._srgb(recipes._linear(albedo)*colour*shade[...,None])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('shots/mat43'))
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    sheets = {name: Image.new('RGB', (3*SIZE,4*(SIZE+LABEL)), '#20262d')
              for name in ('albedos','normals','lit','lit-15','lit-75')}
    font = ImageFont.load_default(size=17)
    measurements = []
    with tempfile.TemporaryDirectory(prefix='mat43-preview-') as scratch:
        for index, (mid, (name,tile,_,_)) in enumerate(recipes.RECIPES.items()):
            start = time.perf_counter()
            directory = Path(scratch)/mid
            recipes.generate(mid,directory)
            raw = {}
            for suffix in ('diff','nor_gl','rough'):
                with Image.open(directory/f'{mid}_{suffix}_1k.jpg') as image:
                    raw[suffix] = np.asarray(image.convert('RGB'),dtype=float)/255
            albedo = sample(raw['diff'],tile)
            normal = sample(raw['nor_gl'],tile)*2-1
            normal /= np.linalg.norm(normal,axis=2,keepdims=True)
            tint = tint_for(mid)
            views = {'albedos':albedo,'normals':normal*.5+.5}
            for key,angle in (('lit',30),('lit-15',15),('lit-75',75)):
                views[key] = render(albedo,normal,tint,angle)
            col,row = index%3,index//3
            for key,pixels in views.items():
                sheet = sheets[key]
                sheet.paste(Image.fromarray(np.rint(pixels*255).clip(0,255).astype('uint8')),(col*SIZE,row*(SIZE+LABEL)))
                draw = ImageDraw.Draw(sheet)
                draw.text((col*SIZE+9,row*(SIZE+LABEL)+SIZE+5),name,fill='white',font=font)
                detail = f'2 x 2 ft | tile {tile[0]} x {tile[1]} ft'
                if key.startswith('lit'):
                    detail = f'2 x 2 ft | {tint} | {dict(lit=30,**{"lit-15":15,"lit-75":75})[key]} deg from normal'
                draw.text((col*SIZE+9,row*(SIZE+LABEL)+SIZE+29),detail,fill='#b6c3d0',font=font)
            linear = recipes._linear(raw['diff'])
            measurements.append(dict(id=mid,seconds=round(time.perf_counter()-start,3),
                sizes={p.name:p.stat().st_size for p in directory.iterdir()},
                luminance=round(float((linear@np.array([.2126,.7152,.0722])).mean()),5),
                chroma=round(float(np.ptp(raw['diff'].mean(axis=(0,1)))),5),tint=tint))
    for key,sheet in sheets.items():
        sheet.save(output/f'{key}.png')
    (output/'measurements.json').write_text(json.dumps(measurements,indent=2)+'\n',encoding='utf-8')
    print(f'Wrote five 3 x 4 contact sheets to {output}; each sample is 384 px / 2 ft.')


if __name__ == '__main__':
    main()
