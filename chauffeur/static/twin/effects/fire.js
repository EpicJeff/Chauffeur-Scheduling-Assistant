import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { fireFlameMaterial } from '../fire_pits.js';
import { effectMesh } from './water_material.js';
import { firePhase } from './fire_flicker.js';

// Shared pit shader: crossed rows and their ember bed stay in two draws.
export function buildFire(fixture) {
  const group = new THREE.Group(), path=fixture.path || [[0,0,0]], parts=[[],[]];
  const lengths=path.slice(1).map((b,i)=>Math.hypot(...b.map((v,k)=>v-path[i][k])));
  const total=lengths.reduce((a,b)=>a+b,0);
  const add=(p,phase,along=.5,direction=[1,0,0]) => {
    for(let side=0;side<2;side++) {
      const g=new THREE.PlaneGeometry(.7,1,4,12).translate(0,.5,0).rotateY(side*Math.PI/2);
      const data=new Float32Array(g.attributes.position.count*3),anchors=new Float32Array(data.length);
      const centers=new Float32Array(g.attributes.position.count).fill(along);
      for(let i=0;i<g.attributes.position.count;i++) {
        // Spare z channel is progress over the whole strip, shared at joins.
        // Project the unposed card onto its support, ignoring flame height.
        const pos=g.attributes.position,offset=pos.getX(i)*direction[0]-pos.getZ(i)*direction[1];
        const progress=fixture.path?along+offset/(total||.7):g.attributes.uv.getX(i);
        data.set([phase*2.39996+side*1.618,0,progress],i*3);anchors.set([p[0],p[2],-p[1]],i*3);
      }
      g.setAttribute('fireData',new THREE.Float32BufferAttribute(data,3));
      g.setAttribute('effectAnchor',new THREE.Float32BufferAttribute(anchors,3));
      g.setAttribute('stripCenter',new THREE.Float32BufferAttribute(centers,1));
      g.translate(p[0],p[2],-p[1]); parts[side].push(g);
    }
  };
  // Kind 3: a continuous low ember strip following each support, including
  // sloped rows. It joins the first flame mesh, never a separate draw.
  const ember=(a,b)=>{
    const g=new THREE.PlaneGeometry(1,.08),p=g.attributes.position,uv=g.attributes.uv;
    const data=[],anchors=[];
    for(let i=0;i<p.count;i++){
      const u=uv.getX(i),v=uv.getY(i),at=a.map((n,k)=>n+(b[k]-n)*u);
      p.setXYZ(i,at[0],at[2]+v*.08,-at[1]);uv.setY(i,v*.08);
      anchors.push(at[0],at[2],-at[1]);data.push(0,3,.08);
    }
    g.computeVertexNormals();
    g.setAttribute('fireData',new THREE.Float32BufferAttribute(data,3));
    g.setAttribute('stripCenter',new THREE.Float32BufferAttribute(new Float32Array(p.count),1));
    g.setAttribute('effectAnchor',new THREE.Float32BufferAttribute(anchors,3));parts[0].push(g);
  };
  if(fixture.path) {
    let phase=0,travelled=0;
    for(let i=1;i<path.length;i++) {
      const a=path[i-1],b=path[i],distance=lengths[i-1],count=Math.max(1,Math.ceil(distance/.45));
      const horizontal=(b[0]-a[0])**2+(b[1]-a[1])**2;
      const direction=horizontal>0?[(b[0]-a[0])*distance/horizontal,(b[1]-a[1])*distance/horizontal,0]:[0,0,0];
      for(let j=0;j<count;j++)add(a.map((v,k)=>v+(b[k]-v)*(j+.5)/count),phase++,
        total?(travelled+distance*(j+.5)/count)/total:.5,direction);
      travelled+=distance;
      if(distance>0)ember(a,b);
    }
  } else {add([0,0,0],0);ember([-.35,0,0],[.35,0,0]);}
  for(const geometries of parts) {
    const material=fireFlameMaterial();
    material.uniforms.firePhase.value=firePhase(fixture.id);
    const mesh=effectMesh(mergeGeometries(geometries),material);geometries.forEach(g=>g.dispose());group.add(mesh);
    // Shader widths and sloped supports remain inside a conservative culling sphere.
    mesh.geometry.computeBoundingSphere();mesh.geometry.boundingSphere.radius+=40;
  }
  return {group,pose(size) {for(const mesh of group.children) {
    mesh.scale.y=size;mesh.material.uniforms.height.value=size;mesh.material.uniforms.width.value=.5+size*.5;
  }}};
}
