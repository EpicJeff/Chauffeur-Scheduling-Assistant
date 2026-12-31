import * as THREE from 'three';

// A terrain grid can contain tens of thousands of triangles. Mesh.raycast
// visits all of them, even for a vertical tap. Index its X/Z cells once and
// walk only cells crossed before the house. Roads share this same CPU path.
function groundIndex(mesh) {
  const g=mesh.geometry,p=g.attributes.position,indices=g.index?.array;
  if(!g.boundingBox)g.computeBoundingBox();
  const box=g.boundingBox.clone(),n=32,dx=Math.max(1e-6,(box.max.x-box.min.x)/n),dz=Math.max(1e-6,(box.max.z-box.min.z)/n);
  const cells=Array.from({length:n*n},()=>[]),cell=(v,lo,step)=>Math.max(0,Math.min(n-1,Math.floor((v-lo)/step)));
  const a=new THREE.Vector3(),b=a.clone(),c=a.clone(),point=a.clone(),ray=new THREE.Ray();
  const end=a.clone(),start=a.clone(),inverse=mesh.matrixWorld.clone().invert();
  const first=g.drawRange.start,last=Math.min(indices?.length??p.count,first+g.drawRange.count);
  for(let i=first;i<last;i+=3){
    a.fromBufferAttribute(p,indices?indices[i]:i);b.fromBufferAttribute(p,indices?indices[i+1]:i+1);c.fromBufferAttribute(p,indices?indices[i+2]:i+2);
    const x0=cell(Math.min(a.x,b.x,c.x),box.min.x,dx),x1=cell(Math.max(a.x,b.x,c.x),box.min.x,dx);
    const z0=cell(Math.min(a.z,b.z,c.z),box.min.z,dz),z1=cell(Math.max(a.z,b.z,c.z),box.min.z,dz);
    for(let z=z0;z<=z1;z++)for(let x=x0;x<=x1;x++)cells[z*n+x].push(i);
  }
  return {
    blocks(caster,distance){
      if(!mesh.visible)return false;
      ray.copy(caster.ray).applyMatrix4(inverse);if(!ray.intersectsBox(box))return false;
      start.copy(ray.origin);caster.ray.at(distance,end).applyMatrix4(inverse);
      const vx=end.x-start.x,vz=end.z-start.z;
      let lo=0,hi=1;
      for(const [origin,delta,min,max] of [[start.x,vx,box.min.x,box.max.x],[start.z,vz,box.min.z,box.max.z]]){
        if(Math.abs(delta)<1e-12){if(origin<min||origin>max)return false;continue;}
        const t0=(min-origin)/delta,t1=(max-origin)/delta;lo=Math.max(lo,Math.min(t0,t1));hi=Math.min(hi,Math.max(t0,t1));
      }
      if(lo>hi)return false;
      let x=cell(start.x+vx*lo,box.min.x,dx),z=cell(start.z+vz*lo,box.min.z,dz);
      const sx=Math.sign(vx),sz=Math.sign(vz),tx=vx?dx/Math.abs(vx):Infinity,tz=vz?dz/Math.abs(vz):Infinity;
      let nextX=vx?(box.min.x+(x+(sx>0?1:0))*dx-start.x)/vx:Infinity;
      let nextZ=vz?(box.min.z+(z+(sz>0?1:0))*dz-start.z)/vz:Infinity;
      const tested=new Set();
      while(x>=0&&x<n&&z>=0&&z<n){
        for(const i of cells[z*n+x]){
          if(tested.has(i))continue;tested.add(i);
          a.fromBufferAttribute(p,indices?indices[i]:i);b.fromBufferAttribute(p,indices?indices[i+1]:i+1);c.fromBufferAttribute(p,indices?indices[i+2]:i+2);
          if(!ray.intersectTriangle(a,b,c,false,point))continue;
          point.applyMatrix4(mesh.matrixWorld);const d=point.distanceTo(caster.ray.origin);
          if(d>=(caster.near||0)&&d<distance-1e-6)return true;
        }
        if(Math.min(nextX,nextZ)>hi||nextX===Infinity&&nextZ===Infinity)break;
        if(nextX<nextZ){x+=sx;nextX+=tx;}else{z+=sz;nextZ+=tz;}
      }
      return false;
    }
  };
}

// CPU-only index of the drawn house ranges. No render buffers or extra meshes.
// Built on the first tap after the street changed, so a street nobody taps
// (the wall panel, the editor) never pays for it.
export function createHousePicker(group) {
  let houses = new Map(), ground = [], structure = [], stale = true;
  const cache = new WeakMap(), groundCache=new WeakMap(), point = new THREE.Vector3(), a = new THREE.Vector3(), b = a.clone(), c = a.clone();
  const localRay = new THREE.Ray(), instance = new THREE.Matrix4();
  function sync() {
    if (!stale) return;
    stale = false;
    group.updateWorldMatrix(true, true);
    const next=[]; ground = [];
    for (const mesh of group.children) {
      if (!mesh.isMesh || !mesh.visible) continue;
      if (['neighbourhood-terrain', 'neighbourhood-roads'].includes(mesh.name)) {
        const stamp=[mesh.geometry.uuid,mesh.geometry.attributes.position.version,mesh.matrixWorld.elements.join(',')].join('|');
        let saved=groundCache.get(mesh);
        if(saved?.stamp!==stamp){saved={stamp,index:groundIndex(mesh)};groundCache.set(mesh,saved);}
        ground.push(saved.index);continue;
      }
      const d = mesh.userData, g = mesh.geometry;
      if (!d.instances && !d.shellRanges && !d.houseRanges) continue;
      const stamp = [g.uuid, g.index?.version, g.attributes.position.version, mesh.matrixWorld.elements.join(','),
        d.instances?.map(i => `${i.house}:${i.id}:${i.geometryId}:${mesh.getVisibleAt(i.id)}`).join(','),
        [...(d.typed || [])].join(',')].join('|');
      let saved = cache.get(mesh);
      if (saved?.stamp !== stamp) {
        const entries = [];
        const ranges = d.instances || d.shellRanges || d.houseRanges;
        for (const r of ranges) {
          if (d.typed?.has(r.house)) continue;
          const matrix = mesh.matrixWorld.clone();
          let start = r.start || 0, count = r.count, indices = d.shellIndices || g.index?.array;
          if (d.instances) {
            if (!mesh.getVisibleAt(r.id)) continue;
            mesh.getMatrixAt(r.id, instance); matrix.multiply(instance);
            ({start, count} = mesh.getGeometryRangeAt(r.geometryId, {}));
          }
          const box = new THREE.Box3(), position = g.attributes.position;
          // Vertex-only ranges are useful to callers that merge plain meshes.
          if (count === undefined) {
            const selected = [];
            for (let i = 0; i < (indices?.length ?? position.count); i += 3) {
              const v = indices ? indices[i] : i;
              if (v >= r.first && v < r.first + r.vertices) selected.push(...(indices ? indices.subarray(i, i + 3) : [i, i+1, i+2]));
            }
            indices = selected; start = 0; count = selected.length;
          }
          if (d.instances) mesh.getBoundingBoxAt(r.geometryId,box);
          else if (r.first !== undefined && r.vertices !== undefined)
            for (let i=r.first;i<r.first+r.vertices;i++) box.expandByPoint(point.fromBufferAttribute(position,i));
          else for (let i = start; i < start + count; i++) box.expandByPoint(point.fromBufferAttribute(position, indices ? indices[i] : i));
          if (box.isEmpty()) continue;
          entries.push({house:r.house, mesh, instanceId:d.instances ? r.id : null, start, count, indices,
            matrix, inverse:matrix.clone().invert(), box:box.applyMatrix4(matrix)});
        }
        saved = {stamp, entries}; cache.set(mesh, saved);
      }
      next.push(saved.entries);
    }
    if(next.length===structure.length&&next.every((entries,i)=>entries===structure[i]))return;
    structure=next;houses=new Map();
    for(const entries of structure)for (const entry of entries) {
        let house = houses.get(entry.house);
        if (!house) houses.set(entry.house, house = {box:new THREE.Box3(), entries:[]});
        house.box.union(entry.box); house.entries.push(entry);
    }
  }
  function houseAt(raycaster) {
    if (!group.parent || !group.visible) return null;
    sync();
    const ray = raycaster.ray, origin = ray.origin;
    let best = null, distance = raycaster.far ?? Infinity;
    const candidates=[];
    for(const [id,house] of houses){
      if(!ray.intersectBox(house.box,point))continue;
      const entry=house.box.containsPoint(origin)?0:origin.distanceTo(point);
      if(entry<=distance)candidates.push({id,house,entry});
    }
    candidates.sort((a,b)=>a.entry-b.entry);
    for (const {id,house,entry} of candidates) {
      if(entry>distance)break;
      for (const e of house.entries) {
        if (!e.mesh.visible || e.instanceId !== null && !e.mesh.getVisibleAt(e.instanceId) || !ray.intersectBox(e.box,point)) continue;
        if(!e.box.containsPoint(origin)&&origin.distanceTo(point)>distance)continue;
        localRay.copy(ray).applyMatrix4(e.inverse);
        const p = e.mesh.geometry.attributes.position;
        for (let i = e.start; i < e.start + e.count; i += 3) {
          a.fromBufferAttribute(p, e.indices ? e.indices[i] : i);
          b.fromBufferAttribute(p, e.indices ? e.indices[i+1] : i+1);
          c.fromBufferAttribute(p, e.indices ? e.indices[i+2] : i+2);
          // Both sides: mirrored geometry and open plain roofs are pickable.
          if (!localRay.intersectTriangle(a, b, c, false, point)) continue;
          point.applyMatrix4(e.matrix);
          const next = origin.distanceTo(point);
          if (next >= (raycaster.near || 0) && next < distance) {distance = next; best = {id, distance, point:point.clone()};}
        }
      }
    }
    if (best) for (const index of ground) {
      // Ground/roads alone occlude houses; planting and cards never do.
      if (index.blocks(raycaster,distance)) return null;
    }
    return best;
  }
  return {houseAt, changed(){stale=true;}, clear(){houses.clear();ground=[];structure=[];stale=true;},
    houseBox(id){if(!group.parent||!group.visible)return null;sync();return houses.get(id)?.box.clone()||null;}};
}
