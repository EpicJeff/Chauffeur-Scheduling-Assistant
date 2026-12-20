"""Rebuild invented CC0 vanity lamps without demo or live storage writes.

Metres, +y up. Pendant canopy is 30 in above the shade bottom. The 7 in
shade and 0.1 in cord use two materials. Placement fits the drop to the
mirror top minus 4 in, at least 70 in above the floor.
"""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.demo_seed import _MeshPart, _pbr, _pack_glb


def lamps():
    inch=.0254
    materials=[dict(_pbr((.56,.58,.60),roughness=.34,metallic=.8),name='Nickel'),
               dict(_pbr((.96,.95,.91),roughness=.5),name='Diffuser')]
    nickel,diffuser=_MeshPart(0),_MeshPart(1)
    nickel.add_beveled_box(0,2*inch,-inch,24*inch,4*inch,inch,bevel=.1*inch,steps=1)
    diffuser.add_beveled_box(0,2*inch,.5*inch,24*inch,2*inch,2*inch,bevel=.25*inch,steps=2)
    yield 'house_vanity_bar','Vanity light bar',materials,[nickel,diffuser],[24*inch,4*inch,3*inch],[
        dict(id='mount',kind='mount',name='Mount',at=[0,2*inch,-1.5*inch],dir=[0,0,-1]),
        dict(id='diffuser',kind='light',name='Diffuser',shape='line',at=[-11.5*inch,2*inch,1.25*inch],to=[11.5*inch,2*inch,1.25*inch],dir=[0,0,1],width_in=1,share=1)]
    nickel,diffuser=_MeshPart(0),_MeshPart(1)
    nickel.add_frustum(0,29*inch,0,2.5*inch,0,30*inch,0,2.5*inch,segs=20)
    nickel.add_frustum(0,6.5*inch,0,.05*inch,0,29*inch,0,.05*inch,segs=8)
    diffuser.add_hollow_shade(0,0,0,3.5*inch,7*inch,2.5*inch,wall=.15*inch,segs=24)
    yield 'house_pendant','Vanity pendant',materials,[nickel,diffuser],[7*inch,30*inch,7*inch],[
        dict(id='mount',kind='mount',name='Canopy',at=[0,30*inch,0],dir=[0,1,0]),
        dict(id='bulb',kind='light',name='Bulb',shape='point',at=[0,3.5*inch,0],dir=[0,-1,0],share=1)]


def build():
    root=Path(__file__).resolve().parents[1]/'twin_library'
    path=root/'manifest.json';manifest=json.loads(path.read_text(encoding='utf-8'))
    for aid,name,materials,parts,size,anchors in lamps():
        (root/'bundled'/f'{aid}.glb').write_bytes(_pack_glb(materials,parts))
        manifest[aid]=dict(kind='model',source='bundled',name=name,licence='CC0',files={'model.glb':f'{aid}.glb'},model='model.glb',
            size=size,anchors=anchors,parts=[dict(key=materials[p.material]['name'],name=materials[p.material]['name'],
                triangles=len(p.indices)//3,has_uv=False,opaque=True) for p in parts],parts_version=1,
            cost=dict(triangles=sum(len(p.indices)//3 for p in parts)),glow=['Diffuser'],category='lamp',object_kind='lamp')
        if aid=='house_pendant': manifest[aid]['cord']=dict(bottom=6.5*.0254,top=29*.0254,shade_height=7*.0254)
    manifest['house_sconce']['glow']=['Shade']
    path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    # Cache-independent default placement uses the same manifest metadata.
    data={k:manifest['house_pendant'][k] for k in ('anchors','cord')}
    (root.parent/'static/twin/vanity_lamp_data.js').write_text(
        '// Generated from manifest.json by tools/build_vanity_lamps.py.\nexport const PENDANT_FRAME = '+json.dumps(data)+';\n',encoding='utf-8')

if __name__=='__main__': build()
