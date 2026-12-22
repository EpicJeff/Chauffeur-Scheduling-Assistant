"""Shared test inputs for the traced template and street wall gates."""
import json
from pathlib import Path

from test_twin_neighbourhood_types_js import LOADER

ROOT = Path(__file__).resolve().parents[1]


def template_kit():
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    return kit


DRIVER_SETUP = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {buildTwin,contains}=await import(file('static/twin/twin_generator.js'));
const {bakeType,SLOTS,disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const wallLength=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
let passed=0,failed=0;
const test=async(name,fn)=>{try{await fn();passed++;console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
"""

HORIZONTAL_RAYS = r"""
// Every probe is horizontal. Put each baked triangle in every height band
// it crosses, preserving its winding and original face index for part lookup.
function horizontalRayMeshes(geometries, material) {
 const bandHeight=.5;
 const bands=new Map();
 for(const geometry of geometries) {
  const {position}=geometry.attributes, index=geometry.index;
  const buckets=new Map();
  for(let start=0;start<index.count;start+=3) {
   const vertices=[index.getX(start),index.getX(start+1),index.getX(start+2)];
   const heights=vertices.map(i=>position.getY(i));
   const low=Math.floor((Math.min(...heights)-1e-7)/bandHeight);
   const high=Math.floor((Math.max(...heights)+1e-7)/bandHeight);
   for(let band=low;band<=high;band++) {
    if(!buckets.has(band))buckets.set(band,{indices:[],faces:[]});
    const bucket=buckets.get(band);
    bucket.indices.push(...vertices);
    bucket.faces.push(start);
   }
  }
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  for(const [band,{indices,faces}] of buckets) {
   const slice=new THREE.BufferGeometry();
   slice.setAttribute('position',position);
   slice.setIndex(indices);
   slice.boundingBox=geometry.boundingBox;
   slice.boundingSphere=geometry.boundingSphere;
   slice.userData=geometry.userData;
   const mesh=new THREE.Mesh(slice,material);
   mesh.userData.faceStarts=faces;
   if(!bands.has(band))bands.set(band,[]);
   bands.get(band).push(mesh);
  }
 }
 return {
  at:y=>bands.get(Math.floor(y/bandHeight))||[],
  dispose:()=>{for(const meshes of bands.values())for(const mesh of meshes)mesh.geometry.dispose();},
 };
}

"""
