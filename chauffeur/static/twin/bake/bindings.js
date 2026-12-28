// Project the stable bake topology onto the drawn material batches. Most faces
// are exact matches. Coplanar roof finish territories can retriangulate: clip
// those triangles against the neutral triangles, interpolating only attributes.
// Thus chart IDs/ownership and the geometry used by the baker never move.
import * as THREE from '../../vendor/three-r187/three.module.js';
import { isBakeRoot, replaceBakeGeometry } from './source.js';

const pointKey = p => p.toArray().map(x => Math.round(x * 1e5)).join(',');
const faceKey = (role, p) => role + ':' + p.map(pointKey).sort().join('|');
const cell = 4;
const bindings = new WeakMap();
const compound = new WeakSet();
function domain(mesh, role=true) {
  const names=[];
  // Names up to (not including) the bake root: the drawn yard sits under the twin's
  // 'site' group and its neutral copy does not (v2.499.948-.962 lost every yard bake).
  for(let p=mesh;p && !p.isScene && !isBakeRoot(p);p=p.parent)if(p.name)names.push(p.name);
  return JSON.stringify([role?mesh.material.name:'@yard',mesh.userData.yardPart||null,names]);
}
const rangesOf = mesh => mesh.geometry.userData.snapRanges || mesh.userData.snapRanges;
const pieceKey = data => data?.pieceId != null && data.pieceId !== '' && data.kind
  ? JSON.stringify([data.buildingId, data.kind, data.pieceId, data.bakePart ?? data.part]) : null;

function pieceAt(mesh, offset) {
  const ranges = rangesOf(mesh);
  if (!ranges) return pieceKey(mesh.userData);
  let lo = 0, hi = ranges.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (ranges[mid].start + ranges[mid].count <= offset) lo = mid + 1;
    else hi = mid;
  }
  const range = ranges[lo];
  return range && range.start <= offset && offset + 3 <= range.start + range.count ? pieceKey(range) : null;
}

function pieceSpans(mesh) {
  const count = mesh.geometry.attributes.position.count;
  const spans = [], ranges = rangesOf(mesh) ?? [{...mesh.userData, start: 0, count}];
  let end = 0;
  for (const range of ranges) {
    const piece = pieceKey(range);
    if (!piece || range.start !== end || range.count % 3) return null;
    end += range.count;
    if (spans.at(-1)?.[0] === piece) spans.at(-1)[1] = end;
    else spans.push([piece, end]);
  }
  return end === count ? spans : null;
}

function appendTo(index, key, value) {
  if (!index.has(key)) index.set(key, []);
  index.get(key).push(value);
}
function cells(points) {
  const pad = planeTolerance(points);
  const lo = [0,1,2].map(i => Math.floor((Math.min(...points.map(p => p.getComponent(i))) - pad) / cell));
  const hi = [0,1,2].map(i => Math.floor((Math.max(...points.map(p => p.getComponent(i))) + pad) / cell));
  const out=[];
  for(let x=lo[0];x<=hi[0];x++)for(let y=lo[1];y<=hi[1];y++)for(let z=lo[2];z<=hi[2];z++)out.push(`${x},${y},${z}`);
  return out;
}
const sameFace = (points, normal, record) => record.normal.dot(normal) > .99999 &&
  points.every(p => record.points.some(q => p.equals(q)));

// Too thin to see or to light: its height is under a ten-millionth of its
// longest edge. Relative, so that a very small but well-shaped face stays.
export function isSliver(a, b, c) {
  const longest = Math.max(a.distanceToSquared(b), b.distanceToSquared(c), c.distanceToSquared(a));
  return new THREE.Triangle(a, b, c).getArea() <= 1e-7 * longest;
}

// Positions are Float32, so faces of one plane drift apart by rounding that
// grows with the distance from the origin.
function planeTolerance(points) {
  let reach = 0;
  for (const p of points) reach = Math.max(reach, Math.abs(p.x), Math.abs(p.y), Math.abs(p.z));
  return Math.max(2e-5, reach * 2 ** -21);
}

function polygonArea(points) {
  const triangle = new THREE.Triangle();
  let area = 0;
  for (let i = 1; i + 1 < points.length; i++) area += triangle.set(points[0], points[i], points[i + 1]).getArea();
  return area;
}

// Clip a convex polygon and keep the outside pieces. Each edge takes a bite
// only out of what the preceding edges kept, so the pieces never overlap.
function partition(points, edges) {
  let inside = points;
  const outside = [], delta = new THREE.Vector3();
  for (const {origin, inward} of edges) {
    const distances = inside.map(p => {
      delta.subVectors(p, origin);
      const x = inward.x * delta.x, y = inward.y * delta.y, z = inward.z * delta.z;
      const distance = x + y + z;
      return Math.abs(distance) <= 8 * Number.EPSILON * (Math.abs(x) + Math.abs(y) + Math.abs(z)) ? 0 : distance;
    });
    if (distances.every(d => d >= 0)) continue;
    if (distances.every(d => d <= 0)) return null;
    const kept = [], cut = [];
    inside.forEach((p, i) => {
      const j = (i + 1) % inside.length, d = distances[i], next = distances[j];
      if (d >= 0) kept.push(p);
      if (d <= 0) cut.push(p);
      if ((d < 0 && next > 0) || (d > 0 && next < 0)) {
        const crossing = p.clone().lerp(inside[j], d / (d - next));
        kept.push(crossing);
        cut.push(crossing);
      }
    });
    outside.push(cut);
    inside = kept;
  }
  return {inside, outside};
}

function coveredFace(points, normal, candidates, byPlace = false) {
  let remaining = [points];
  const overlaps = [], delta = new THREE.Vector3(), tolerance = planeTolerance(points);
  const allowance = .001 * polygonArea(points);
  for (const record of candidates) {
    // Test the smaller face against the plane of the larger one too: rounding
    // tilts a narrow face, and its plane then misses the far corners.
    if (record.normal.dot(normal) < .99999 ||
        points.some(p => Math.abs(record.normal.dot(delta.subVectors(p, record.points[0]))) > tolerance) &&
        record.points.some(p => Math.abs(normal.dot(delta.subVectors(p, points[0]))) > tolerance)) continue;
    const edges = record.edges ??= record.points.map((origin, i) => ({origin,
      inward: record.normal.clone().cross(delta.subVectors(record.points[(i + 1) % 3], origin))}));
    // Overlapping different roles leave the finish's owner ambiguous. Donors
    // that only touch, give or take rounding, can still tile the drawn face.
    if (byPlace &&
        overlaps.some(([polygon, match]) => match.role !== record.role && polygonArea(partition(polygon, edges)?.inside || []) > allowance)) return null;
    remaining = remaining.flatMap(polygon => {
      const split = partition(polygon, edges);
      if (!split || !polygonArea(split.inside)) return [polygon];
      overlaps.push([split.inside, record]);
      return split.outside;
    });
    if (!remaining.length && !byPlace) break;
  }
  // Accumulate coverage only on unclaimed polygons. Keep even a small real
  // remainder in the mesh when the covered portion qualifies for binding.
  if (!overlaps.length || remaining.reduce((area, polygon) => area + polygonArea(polygon), 0) > allowance) return null;
  return [...overlaps, ...remaining.map(polygon => [polygon, null])];
}

// Heightfield charts already define an affine top-down address space, independent
// of tessellation and height. Projecting Low's 2 ft cells onto High's triangles
// would subdivide the drawn grid (and miss non-coplanar grade transitions).
function bindHeightfield(mesh, charts, pageSize) {
  const g=mesh.geometry,p=g.attributes.position,count=p.count;
  const uv=new Float32Array(count*2),rooms=new Float32Array(count).fill(-1),pages=new Float32Array(count).fill(-1);
  const faces=new Map(),tiles=new Map(),x0=Math.min(...charts.map(c=>c.field[0])),y0=Math.min(...charts.map(c=>c.field[1]));
  for(const chart of charts) {
    tiles.set(`${Math.round((chart.field[0]-x0)/64)},${Math.round((chart.field[1]-y0)/64)}`,
      chart);
    faces.set(chart,[]);
  }
  const a=new THREE.Vector3(),b=a.clone(),c=a.clone(),n=a.clone(),point=a.clone();
  for(let f=0;f<count/3;f++) {
    a.fromBufferAttribute(p,f*3);b.fromBufferAttribute(p,f*3+1);c.fromBufferAttribute(p,f*3+2);
    n.subVectors(b,a).cross(point.subVectors(c,a));
    if(n.length()/2<1e-6 || Math.abs(n.normalize().y)<.25)continue;
    const tx=Math.floor(((a.x+b.x+c.x)/3-x0)/64),ty=Math.floor((-(a.z+b.z+c.z)/3-y0)/64);
    const chart=tiles.get(`${tx},${ty}`);if(!chart)continue;
    faces.get(chart).push(f);
    for(let k=0;k<3;k++) {
      const i=f*3+k;
      uv[i*2]=(chart.rect.x+(p.getX(i)-chart.field[0])*chart.density)/pageSize;
      uv[i*2+1]=(chart.rect.y+(-p.getZ(i)-chart.field[1])*chart.density)/pageSize;
      rooms[i]=chart.room;pages[i]=chart.page;
    }
  }
  g.setAttribute('uv3',new THREE.BufferAttribute(uv,2));
  g.setAttribute('lmRoom',new THREE.BufferAttribute(rooms,1));
  g.setAttribute('lmLightPage',new THREE.BufferAttribute(pages,1));
  return {mesh,faces};
}

export function bindReceivers(atlas, meshes, pageSize) {
  const sourceMeshes=[...new Set(atlas.room.charts.flatMap(c=>[c.mesh,...(c.proxies||[]).map(p=>p.mesh)]))];
  const sameArray=(a,b)=>a===b || !!a && a.length===b?.length && a.every((v,i)=>v===b[i]);
  const identical=(mesh,source)=>sameArray(mesh.matrixWorld.elements,source.matrixWorld.elements) &&
    sameArray(mesh.geometry.attributes.position.array,source.geometry.attributes.position.array) &&
    sameArray(mesh.geometry.attributes.normal?.array,source.geometry.attributes.normal?.array);
  const roles=new Map(), places=new Map();
  const roleOf=mesh=>{if(!roles.has(mesh))roles.set(mesh,domain(mesh));return roles.get(mesh);};
  const placeOf=mesh=>{if(!places.has(mesh))places.set(mesh,domain(mesh,false));return places.get(mesh);};
  const matched=new Map(),heightfields=new Map(),unused=new Set(meshes);
  const drawnByRole = new Map();
  for (const mesh of meshes) appendTo(drawnByRole, roleOf(mesh), mesh);
  for(const source of sourceMeshes) {
    const role=roleOf(source);
    const peers = drawnByRole.get(role)?.filter(mesh => unused.has(mesh) && mesh.geometry.attributes.position.count);
    const match = peers?.find(mesh => identical(mesh, source));
    if(match && (!source.geometry.userData.bakeHeightfield ||
        ['uv3','lmRoom','lmLightPage'].every(name=>source.geometry.attributes[name]))) {
      matched.set(source,match);unused.delete(match);continue;
    }
    if(source.geometry.userData.bakeHeightfield) {
      const mesh=peers?.find(m=>m.geometry.userData.bakeHeightfield &&
        sameArray(m.matrixWorld.elements,source.matrixWorld.elements));
      if(mesh){heightfields.set(source,bindHeightfield(mesh,atlas.room.charts.filter(c=>c.mesh===source),pageSize));unused.delete(mesh);}
    }
  }
  // A role can have several whole-mesh matches. If any drawn peer still needs
  // that role's faces, leave all of its neutral geometry in the per-face index.
  const sharedRoles = new Set([...unused].filter(mesh => mesh.geometry.attributes.position.count).map(roleOf));
  for (const [source, mesh] of matched) if (sharedRoles.has(roleOf(source))) {
    matched.delete(source);
    unused.add(mesh);
  }
  if (unused.size && matched.size + heightfields.size < sourceMeshes.length) {
    // Clone the buffers for an exact, uniquely owned mesh. Leave shared pieces
    // and meshes with possible role matches to the per-face tests below.
    const remaining = sourceMeshes.filter(mesh => !matched.has(mesh) && !heightfields.has(mesh));
    const remainingRoles = new Set(remaining.map(roleOf)), byPlace = new Map();
    const refinished = [...unused].filter(mesh => !remainingRoles.has(roleOf(mesh)) &&
      !mesh.userData.yardPart && !mesh.geometry.userData.bakeHeightfield);
    if (refinished.length) for (const source of sourceMeshes) appendTo(byPlace, placeOf(source), source);
    for (const mesh of refinished) {
      const others = byPlace.get(placeOf(mesh));
      if (!others?.length) continue;
      const spans = pieceSpans(mesh);
      if (!spans?.length) continue;
      const signature = JSON.stringify(spans), keys = new Set(spans.map(([key]) => key));
      let source;
      for (const candidate of others) {
        const data = rangesOf(candidate) ?? [candidate.userData];
        if (!data.some(range => keys.has(pieceKey(range)))) continue;
        if (source || matched.has(candidate) || heightfields.has(candidate) || candidate.geometry.userData.bakeHeightfield ||
            drawnByRole.get(roleOf(candidate))?.some(mesh => unused.has(mesh) && mesh.geometry.attributes.position.count) ||
            !identical(mesh,candidate) || JSON.stringify(pieceSpans(candidate)) !== signature) {
          source = null;
          break;
        }
        source = candidate;
      }
      if (source) { matched.set(source,mesh); unused.delete(mesh); }
    }
  }
  // A drawn mesh identical to its source takes the source's attributes as they are,
  // even when others differ (a finished wall, or the yard beside a default house);
  // only the differing meshes are projected below.
  for(const [source,mesh] of matched)for(const name of ['uv3','lmRoom','lmLightPage']) {
    const attr=source.geometry.attributes[name];if(attr)mesh.geometry.setAttribute(name,attr.clone());
  }
  if(matched.size===sourceMeshes.length && !unused.size) {
    for(const chart of atlas.room.charts){chart.mesh=matched.get(chart.mesh);
      if(chart.proxies)chart.proxies=chart.proxies.map(p=>({...p,mesh:matched.get(p.mesh)}));
      const parts = [{mesh:chart.mesh,faces:chart.faces},...(chart.proxies||[]).map(p=>({...p,proxy:!p.receiver}))];
      bindings.set(chart.faces,parts);
      if (parts.some(part => part.mesh.userData.bakeOnlyReceiver)) {
        Object.defineProperty(chart,'receivers',{value:parts.filter(part => !part.mesh.userData.bakeOnlyReceiver), configurable:true});
      }
    }
    atlas.transportMeshes=meshes;
    return atlas;
  }
  const exact=new Map(), records=[];
  for(const chart of atlas.room.charts) {
    Object.defineProperty(chart,'receivers',{value:[], configurable:true});
    compound.add(chart.faces);
    for(const part of [{mesh:chart.mesh,faces:chart.faces},...(chart.proxies||[])]) {
      const proxy=!part.receiver && (part.mesh!==chart.mesh || part.faces!==chart.faces), drawn=matched.get(part.mesh);
      const field=heightfields.get(part.mesh);
      if(field){const faces=field.faces.get(chart);if(faces?.length)chart.receivers.push({mesh:field.mesh,faces,proxy});continue;}
      if(drawn){chart.receivers.push({mesh:drawn,faces:part.faces,proxy});continue;}
      const g=part.mesh.geometry,role=roleOf(part.mesh);
      for(const f of part.faces) {
        const points=[0,1,2].map(k=>new THREE.Vector3().fromBufferAttribute(g.attributes.position,f*3+k).applyMatrix4(part.mesh.matrixWorld));
        const uv=[0,1,2].map(k=>new THREE.Vector2().fromBufferAttribute(g.attributes.uv3,f*3+k));
        const record={chart,points,uv,proxy,mesh:part.mesh,face:f,
          normal:new THREE.Triangle(...points).getNormal(new THREE.Vector3())};
        records.push(record);
        const key=faceKey(role,points);
        if(!exact.has(key))exact.set(key,[]);exact.get(key).push(record);
        record.role=role;
        if(part.mesh.userData.yardPart){record.alias=placeOf(part.mesh);const key=faceKey(record.alias,points);
          if(!exact.has(key))exact.set(key,[]);exact.get(key).push(record);}
      }
    }
  }
  let grid, placeExact, placeGrid;
  function matchPlace(mesh, data, points, normal, occupiedCells) {
    const piece = pieceKey(data);
    if (!piece) return null;
    if (!placeExact) {
      placeExact = new Map();
      placeGrid = new Map();
      for (const record of records) {
        const key = pieceAt(record.mesh, record.face * 3);
        if (!key) continue;
        const place = placeOf(record.mesh) + ':' + key;
        appendTo(placeExact, faceKey(place, record.points), record);
        for (const c of cells(record.points)) appendTo(placeGrid, place + ':' + c, record);
      }
    }
    const place = placeOf(mesh) + ':' + piece;
    const exact = placeExact.get(faceKey(place, points))?.filter(r => sameFace(points, normal, r));
    if (exact?.length) return exact.every(r => r.chart === exact[0].chart) ? [[points, exact[0]]] : null;
    const candidates = new Set(occupiedCells.flatMap(c => placeGrid.get(place + ':' + c) || []));
    return coveredFace(points, normal, candidates, true);
  }
  for(const mesh of unused) {
    const old=mesh.geometry,attrs=Object.entries(old.attributes).filter(([k])=>!['uv3','lmRoom','lmLightPage','uv2','lmSkyPage'].includes(k));
    const output=attrs.map(()=>[]),uv=[],rooms=[],pages=[],byChart=new Map(),inverse=mesh.matrixWorld.clone().invert();
    const bary=new THREE.Vector3(),world=new THREE.Vector3();let written=0;
    const sourceRanges=rangesOf(mesh),snapRanges=[];
    const role=roleOf(mesh),alias=mesh.userData.yardPart&&placeOf(mesh);
    let rangeIndex=0,currentRange=null,previousRange=null;
    const emit=(points,record,original,indices)=>{
      const triangle=new THREE.Triangle(...original),target=record&&new THREE.Triangle(...record.points);
      for(let i=1;i+1<points.length;i++) {
        const tri=[points[0],points[i],points[i+1]];
        if(points !== original && !new THREE.Triangle(...tri).getArea())continue;
        if(record){if(!byChart.has(record.chart))byChart.set(record.chart,{main:[],proxy:[]});
          byChart.get(record.chart)[record.proxy?'proxy':'main'].push(written/3);}
        for(const p of tri) {
          triangle.getBarycoord(p,bary);
          const originalIndex=original.indexOf(p);
          attrs.forEach(([name,a],j)=>{
            if(originalIndex>=0)for(let k=0;k<a.itemSize;k++)output[j].push(a.getComponent(indices[originalIndex],k));
            else if(name==='position'){world.copy(p).applyMatrix4(inverse);output[j].push(...world.toArray());}
            else for(let k=0;k<a.itemSize;k++)output[j].push(bary.x*a.getComponent(indices[0],k)+bary.y*a.getComponent(indices[1],k)+bary.z*a.getComponent(indices[2],k));
          });
          if(record){
            const corner = record.points.findIndex(q => p.equals(q));
            if (corner >= 0) uv.push(...record.uv[corner].toArray());
            else {
              target.getBarycoord(p,bary);
              // Cut vertices on a donor edge can have a roundoff-sized weight.
              for (let k = 0; k < 3; k++) if (Math.abs(bary.getComponent(k)) < 1e-14) bary.setComponent(k, 0);
              uv.push(...new THREE.Vector2().addScaledVector(record.uv[0],bary.x).addScaledVector(record.uv[1],bary.y).addScaledVector(record.uv[2],bary.z).toArray());
            }
          }
          else uv.push(0,0);
          rooms.push(record?.chart.room??-1);pages.push(record?.chart.page??-1);written++;
        }
        if(currentRange) {
          if(currentRange===previousRange)snapRanges.at(-1).count+=3;
          else snapRanges.push({...currentRange,start:written-3,count:3});
          previousRange=currentRange;
        } else previousRange=null;
      }
    };
    for(let f=0;f<old.attributes.position.count/3;f++) {
      if(sourceRanges?.length) {
        while(rangeIndex+1<sourceRanges.length&&sourceRanges[rangeIndex].start+sourceRanges[rangeIndex].count<=f*3)rangeIndex++;
        const r=sourceRanges[rangeIndex];currentRange=f*3>=r.start&&f*3<r.start+r.count?r:null;
      }
      const indices=[f*3,f*3+1,f*3+2],points=indices.map(i=>new THREE.Vector3().fromBufferAttribute(old.attributes.position,i).applyMatrix4(mesh.matrixWorld));
      if(isSliver(...points))continue;
      const normal=new THREE.Triangle(...points).getNormal(new THREE.Vector3());
      const direct=exact.get(faceKey(role,points))?.find(r=>sameFace(points,normal,r));
      if(direct){emit(points,direct,points,indices);continue;}
      if(!grid) {
        grid = new Map();
        for(const record of records)for(const c of cells(record.points)) {
          appendTo(grid, record.role+':'+c, record);
          if(record.alias) appendTo(grid, record.alias+':'+c, record);
        }
      }
      const occupiedCells=cells(points);
      const candidates = key => new Set(occupiedCells.flatMap(c => grid.get(key+':'+c) || []));
      let matches = coveredFace(points, normal, candidates(role));
      if (!matches && alias) {
        const yard = exact.get(faceKey(alias,points))?.find(r=>sameFace(points,normal,r));
        matches = yard ? [[points,yard]] : coveredFace(points, normal, candidates(alias));
      }
      if (!matches) {
        let owner=sourceRanges ? currentRange : mesh.userData;
        if(currentRange && f*3+3>currentRange.start+currentRange.count)owner=null;
        matches = matchPlace(mesh,owner,points,normal,occupiedCells);
      }
      if(matches)for(const [polygon,record] of matches)emit(polygon,record,points,indices);
      else emit(points,null,points,indices);
    }
    const geometry=new THREE.BufferGeometry();
    attrs.forEach(([name,a],j)=>geometry.setAttribute(name,new THREE.Float32BufferAttribute(output[j],a.itemSize,a.normalized)));
    geometry.setAttribute('uv3',new THREE.Float32BufferAttribute(uv,2));
    geometry.setAttribute('lmRoom',new THREE.Float32BufferAttribute(rooms,1));
    geometry.setAttribute('lmLightPage',new THREE.Float32BufferAttribute(pages,1));
    geometry.userData={...old.userData};
    if(sourceRanges)geometry.userData.snapRanges=mesh.userData.snapRanges=snapRanges;
    replaceBakeGeometry(mesh, geometry, sourceRanges);
    for(const [chart,groups] of byChart)for(const [kind,faces] of Object.entries(groups))if(faces.length)
      chart.receivers.push({mesh,faces,proxy:kind==='proxy'});
  }
  for (const chart of atlas.room.charts) {
    bindings.set(chart.faces, chart.receivers);
    if (chart.receivers.some(part => part.mesh.userData.bakeOnlyReceiver)) {
      Object.defineProperty(chart, 'receivers', {value:chart.receivers.filter(part => !part.mesh.userData.bakeOnlyReceiver), configurable:true});
    }
  }
  return atlas;
}

export function materialParts(chart) { return bindings.get(chart.faces) || [{mesh:chart.mesh,faces:chart.faces},...(chart.proxies||[])]; }
export const boundMaterials = chart => bindings.has(chart.faces);
export function chartReflectance(chart) {
  if(!compound.has(chart.faces)) {
    const c=chart.mesh.material.color;return c?(c.r+c.g+c.b)/3:.5;
  }
  let sum=0,area=0;
  for(const {mesh,faces,proxy} of materialParts(chart)) {
    if(proxy)continue;
    const p=mesh.geometry.attributes.position,c=mesh.material.color;
    const reflectance=c?(c.r+c.g+c.b)/3:.5;
    for(const f of faces) {
      const tri=new THREE.Triangle(...[0,1,2].map(k=>new THREE.Vector3().fromBufferAttribute(p,f*3+k).applyMatrix4(mesh.matrixWorld)));
      const a=tri.getArea();area+=a;sum+=a*reflectance;
    }
  }
  return area?sum/area:.5;
}
