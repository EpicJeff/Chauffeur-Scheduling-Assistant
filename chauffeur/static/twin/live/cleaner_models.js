import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export const cleanerEntries = [
  {id:'builtin-robot-vacuum',name:'Robot vacuum',kind:'furniture',object_kind:'robot_vacuum'},
  {id:'builtin-robot-mop',name:'Robot mop',kind:'furniture',object_kind:'robot_mop'},
  {id:'builtin-cleaner-dock',name:'Cleaner dock',kind:'furniture',object_kind:'cleaner_dock'},
];
export const cleanerKind = id => cleanerEntries.find(e => e.id === id)?.object_kind;
export const cleanerRecord = id => {
  const entry = cleanerEntries.find(e => e.id === id);
  return entry ? {...entry,revision:1,parts:[],parts_version:1,
    size:entry.object_kind === 'robot_vacuum' ? [.34,.09,.34] : entry.object_kind === 'robot_mop' ? [.27,.085,.27] : [.30,.15,.30],
    ...(entry.object_kind === 'cleaner_dock' ? {park:{at:[0,0,-.42],turn_deg:180}} : {})} : null;
};
const geometries = new Map();
function geometry(kind) {
  const parts = [];
  const add = (shape,color,x=0,y=0,z=0) => {
    const g = shape.index ? shape.toNonIndexed() : shape;
    if (g !== shape) shape.dispose();
    g.translate(x,y,z);g.deleteAttribute('uv');
    const c = new THREE.Color(color), colors = new Float32Array(g.attributes.position.count*3);
    for(let i=0;i<colors.length;i+=3)colors.set([c.r,c.g,c.b],i);
    g.setAttribute('color',new THREE.BufferAttribute(colors,3));parts.push(g);
  };
  const box=(w,h,d,c,x,y,z)=>add(new THREE.BoxGeometry(w,h,d),c,x,y,z);
  const disc=(r,h,c,y,segments=20)=>add(new THREE.CylinderGeometry(r,r,h,segments),c,0,y,0);
  if(kind === 'robot_vacuum') {
    disc(.17,.032,'#c2cdcf',.016); // light bumper band
    disc(.164,.05,'#64737c',.057);
    disc(.055,.008,'#dce4e4',.086,16); // top accent
  } else if(kind === 'robot_mop') {
    // Square front (-Z), semicircular rear. Extrusion is Y-up after rotation.
    const shell=(height,color,y)=>{
      const shape=new THREE.Shape();shape.moveTo(-.135,-.135);shape.lineTo(.135,-.135);shape.lineTo(.135,0);
      shape.absarc(0,0,.135,0,Math.PI,false);shape.lineTo(-.135,-.135);
      const g=new THREE.ExtrudeGeometry(shape,{depth:height,bevelEnabled:false,curveSegments:10,steps:1});
      g.rotateX(-Math.PI/2);g.rotateY(Math.PI);add(g,color,0,y,0);
    };
    shell(.025,'#b9c8cb',0);shell(.052,'#dce4e4',.025);
    box(.045,.008,.028,'#f0f4f2',0,.081,-.04);
  } else {
    box(.30,.012,.26,'#52626b',0,.006,-.06);
    box(.30,.138,.10,'#a9b7bc',0,.081,.02); // back plate
    box(.12,.045,.006,'#263137',0,.07,-.033);
    const ramp=new THREE.BufferGeometry();
    ramp.setAttribute('position',new THREE.Float32BufferAttribute([
      -.15,0,-.23, .15,.012,-.19, .15,0,-.23,
      -.15,0,-.23, -.15,.012,-.19, .15,.012,-.19],3));
    ramp.computeVertexNormals();add(ramp,'#89999f');
  }
  const merged=mergeGeometries(parts,false);parts.forEach(g=>g.dispose());
  merged.computeBoundingBox();merged.computeBoundingSphere();merged.dispose=()=>{};
  return merged;
}
// One colour-vertex standard mesh, permanent shared geometry, no textures.
export function builtInCleaner(kind) {
  if(!cleanerEntries.some(e=>e.object_kind===kind))throw new Error('Choose a robot cleaner or cleaner dock.');
  if(!geometries.has(kind))geometries.set(kind,geometry(kind));
  const root=new THREE.Group(),mesh=new THREE.Mesh(geometries.get(kind),new THREE.MeshStandardMaterial({vertexColors:true,roughness:.6}));
  mesh.castShadow=mesh.receiveShadow=true;root.add(mesh);return root;
}
