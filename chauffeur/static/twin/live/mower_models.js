import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

// These are procedural library assets, not imported files. Geometry is a tiny,
// permanent module cache; placements own their materials and transforms.
export const mowerEntries = [
  {id:'builtin-mower', name:'Robot mower', kind:'furniture', object_kind:'mower'},
  {id:'builtin-mower-dock', name:'Mower dock', kind:'furniture', object_kind:'mower_dock'},
];
export const mowerKind = id => mowerEntries.find(entry => entry.id === id)?.object_kind;
export const mowerRecord = id => {
  const entry = mowerEntries.find(entry => entry.id === id);
  return entry ? {...entry, revision:1, parts:[], parts_version:1,
    // Dock geometry spans z -0.59..+0.275, not centred, to keep the tower and park point fixed.
    size:entry.object_kind === 'mower' ? [.44,.28,.65] : [.45,.42,.865],
    ...(entry.object_kind === 'mower_dock' ? {park:{at:[0,.04,-.20],turn_deg:180}} : {})} : null;
};
export const dockPark = record => record?.park ?? {at:[0,.04,0],turn_deg:0};
const geometries = new Map();

function roundedBox(w,h,d,r) {
  const g = new THREE.BoxGeometry(1,1,1,3,3,3), p = g.attributes.position;
  const normal = new THREE.Vector3();
  for (let i=0;i<p.count;i++) {
    const v = [p.getX(i),p.getY(i),p.getZ(i)];
    normal.set(...v.map(n=>Math.sign(n)*Math.max(0,Math.abs(n)-1/6))).normalize();
    p.setXYZ(i,...v.map((n,axis)=>Math.sign(n)*([w,h,d][axis]/2-r)+normal.getComponent(axis)*r));
  }
  g.computeVertexNormals(); return g;
}

function geometry(kind) {
  const parts = [];
  const add = (shape, color, x, y, z) => {
    const g = shape.index ? shape.toNonIndexed() : shape;
    if (g !== shape) shape.dispose();
    g.translate(x,y,z); g.deleteAttribute('uv');
    const c = new THREE.Color(color), colors = new Float32Array(g.attributes.position.count * 3);
    for (let i=0;i<colors.length;i+=3) colors.set([c.r,c.g,c.b],i);
    g.setAttribute('color',new THREE.BufferAttribute(colors,3)); parts.push(g);
  };
  const box = (w,h,d,c,x,y,z,r=0) => add(r ? roundedBox(w,h,d,r) : new THREE.BoxGeometry(w,h,d),c,x,y,z);
  const cylinder = (r,h,c,x,y,z,turn=false) => {
    const g = new THREE.CylinderGeometry(r,r,h,12);
    if (turn) g.rotateZ(Math.PI/2);
    add(g,c,x,y,z);
  };
  if (kind === 'mower') {
    box(.35,.10,.58,'#292f33',0,.11,0,.035); // lower deck/skirt
    box(.36,.16,.63,'#d9dfe0',0,.19,0,.065); // rounded low shell
    box(.25,.035,.34,'#535e64',0,.2625,.025,.016); // top lid
    for (const x of [-.185,.185]) {
      cylinder(.12,.07,'#20272b',x,.12,.19,true);
      cylinder(.065,.072,'#687278',x,.12,.19,true);
      cylinder(.075,.055,'#20272b',x,.075,-.215,true);
      cylinder(.035,.057,'#687278',x,.075,-.215,true);
    }
    box(.25,.038,.025,'#eb8b35',0,.16,-.3175,.01); // front (-Z) sensor/bumper
    box(.24,.035,.02,'#535e64',0,.12,.32,.008);
  } else {
    box(.45,.04,.825,'#414b50',0,.02,-.1375,.015);
    // The plate runs under the whole docked mower; sloped entry lip at -Z, flush with its bottom.
    const ramp = new THREE.BufferGeometry();
    const vertices = [-.225,0,-.59, .225,.04,-.55, .225,0,-.59,
      -.225,0,-.59, -.225,.04,-.55, .225,.04,-.55];
    ramp.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3)); ramp.computeVertexNormals();
    add(ramp,'#7b888d',0,0,0);
    box(.18,.30,.09,'#566269',0,.19,.185,.025);
    box(.12,.10,.012,'#263137',0,.18,.135,.005);
    box(.08,.012,.014,'#eb8b35',0,.255,.134,.004);
    cylinder(.009,.065,'#9ca7ad',0,.3725,.185);
    cylinder(.038,.015,'#d9dfe0',0,.4125,.185);
  }
  const merged = mergeGeometries(parts,false); parts.forEach(g=>g.dispose());
  merged.computeBoundingBox();
  const centre=merged.boundingBox.getCenter(new THREE.Vector3());
  // The dock keeps its model frame (tower and park point fixed) as the plate grows toward -Z.
  merged.translate(-centre.x,-merged.boundingBox.min.y,kind === 'mower_dock' ? 0 : -centre.z);
  merged.computeBoundingBox(); merged.computeBoundingSphere();
  // Scene/thumbnail release must not retire geometry shared with other copies.
  // Cloned geometry still has THREE's ordinary dispose and can be released.
  merged.dispose = () => {};
  return merged;
}

// Metres, Y up, bottom-centred; the orange sensor/entry ramp faces -Z.
export function builtInModel(kind) {
  if (!['mower','mower_dock'].includes(kind)) throw new Error('Choose a mower or mower dock.');
  if (!geometries.has(kind)) geometries.set(kind,geometry(kind));
  const root=new THREE.Group();
  const mesh=new THREE.Mesh(geometries.get(kind),new THREE.MeshStandardMaterial({vertexColors:true,roughness:.6}));
  mesh.castShadow=mesh.receiveShadow=true; root.add(mesh); return root;
}
