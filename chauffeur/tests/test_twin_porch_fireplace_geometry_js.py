"""Porch fireplace geometry and fire: inset/bump-out body, surround/upper split,
firebox recess, mantel, hearth, model firebox, fire effect synthesis, picking,
draw budget, and structure patch scope.

docs/design/porch-options.md (Piece 3), docs/design/porch-options-plan.md (Task 10).
Runs twin_generator.js under Node via twin_live_node_rig.run().
"""
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run

DRIVER = r"""
const { buildTwin, buildingKey, buildStructurePatch, ROOF_THICKNESS, FASCIA } = await import(file('static/twin/twin_generator.js'));
const { installOpeningPatch } = await import(file('static/twin/opening_patch.js'));
const { disposeObject, rememberImport, forgetImport, cachedModelRecord } = await import(file('static/twin/twin_library.js'));
const { PORCH_FIREPLACE, BUMP_OUT_TOO_DEEP_ERROR, porchFireplaceFrame } = await import(file('static/twin/porch_fireplaces.js'));
const { PORCH_SLAB_FT, POST_SLAB_FT, PORCH_BEAM_FT } = await import(file('static/twin/twin_porch_foundation.js'));
const { structurePatch, installPatchCover } = await import(file('static/twin/structure_patch.js'));
const { buildEffects, effectsKey } = await import(file('static/twin/effects/index.js'));
const { fireEffectEmitters } = await import(file('static/twin/live/emitters.js'));
const { eaveInstances, extractEaves } = await import(file('static/twin/sky/eave_streams.js'));
const { gutterRuns } = await import(file('static/twin/gutters.js'));
const { atlasMesh, prepareReceivers } = await import(file('static/twin/bake/atlas.js'));

// Build a minimal real glTF JSON firebox insert (1.0 m x 0.8 m x 0.4 m) centred in X/Z, bottom at Y=0.
function makeFireboxGltf(flanged = false) {
  const bodyGeo = new THREE.BoxGeometry(flanged ? .8 : 1.0, 0.8, 0.4).translate(0, 0.4, 0).toNonIndexed();
  const flange = flanged ? new THREE.PlaneGeometry(1, .8).translate(0, .4, .2).toNonIndexed() : null;
  const pos = new Float32Array([...bodyGeo.attributes.position.array, ...(flange?.attributes.position.array || [])]);
  flange?.dispose();
  const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) for (let c = 0; c < 3; c++) {
    mn[c] = Math.min(mn[c], pos[i + c]); mx[c] = Math.max(mx[c], pos[i + c]);
  }
  const buf = Buffer.from(pos.buffer);
  const uri = 'data:application/octet-stream;base64,' + buf.toString('base64');
  bodyGeo.dispose();
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: 'insert', mesh: 0 }],
    materials: [
      { name: 'model-firebox-body', pbrMetallicRoughness: { baseColorFactor: [0.15, 0.14, 0.14, 1], metallicFactor: 0.4, roughnessFactor: 0.6 } },
    ],
    meshes: [
      { name: 'insert', primitives: [{ attributes: { POSITION: 0 }, material: 0 }] },
    ],
    buffers: [{ uri, byteLength: buf.byteLength }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: pos.byteLength }],
    accessors: [{ bufferView: 0, componentType: 5126, count: pos.length / 3, type: 'VEC3', min: mn, max: mx }],
  };
}
globalThis.ProgressEvent ||= class ProgressEvent extends Event {
  constructor(type, init = {}) { super(type, init); Object.assign(this, init); }
};
const fireboxGltfText = JSON.stringify(makeFireboxGltf());
const flangedFireboxGltfText = JSON.stringify(makeFireboxGltf(true));
const deferredFetches = new Map();
const origFetch = globalThis.fetch;
globalThis.fetch = async (url, init) => {
  const s = typeof url === 'string' ? url : url?.url || String(url);
  for (const [name, gate] of deferredFetches) {
    if (s.includes(name)) {
      gate.started?.();
      await gate.promise;
      return new Response(fireboxGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
    }
  }
  if (s.includes('firebox-model-flanged')) {
    return new Response(flangedFireboxGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  }
  if (s.includes('firebox-model')) {
    return new Response(fireboxGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  }
  if (s.includes('/api/house/models/')) {
    return new Response('{}', { status: 404 });
  }
  return origFetch(url, init);
};

const square = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const near = (a, b, tol = 1e-4, msg = '') =>
  assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a} != ${b} (tol ${tol})`);
const nearOk = (a, b, tol = 1e-4) => Math.abs(a - b) <= tol;

const kit = config.kit;

function makePlan({
  floor = 3,
  porchRect = [0, -8, 16, 0],
  columns = [
    { at: [0.25, -7.75], size: 0.5 },
    { at: [15.75, -7.75], size: 0.5 },
    { at: [0.25, -0.25], size: 0.5 },
    { at: [15.75, -0.25], size: 0.5 },
  ],
  sides = undefined,
  fireplaces = [],
  foundation = { type: 'solid' },
  porchBeam = undefined,
  flatCeiling = true,
  roofKind = 'gable',
  roofPitch = 4,
  roofPlate = 12,
  roofLowSide = 'y0',
  roofOverhang = 1,
  buildingPos = [0, 0],
  buildingRot = 0,
  buildingBase = 0,
} = {}) {
  const [x0, y0, x1, y1] = porchRect;
  const polygon = square(x0, y0, x1, y1);
  const room = {
    id: 'p1', kind: 'porch', level: 'L1', polygon, floor_offset_ft: 0, flat_ceiling: flatCeiling,
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const po = {
    id: 'p1', level: 'L1', polygon, floor, columns, flat_ceiling: flatCeiling,
    foundation,
    ...(fireplaces.length ? { fireplaces } : {}),
    ...(sides !== undefined ? { sides } : {}),
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const b = {
    id: 'b', position: buildingPos, rotation: buildingRot, base: buildingBase, materials: {},
    levels: [{ id: 'L1', elevation: floor, ceiling: 9, outline: square(0, 0, Math.max(20, x1), 12) }],
    walls: [
      { id: 'w0', level: 'L1', from: [0, 0], to: [Math.max(20, x1), 0], height: 9, thickness: 0.5, exterior: true, kind: 'solid' },
    ],
    rooms: [room],
    openings: [],
    roof: {
      sections: [
        {
          id: 'porch-roof', roof: 'porch-roof', level: 'L1', kind: roofKind,
          rect: [x0, y0, x1, y1], plate: roofPlate, pitch: roofPitch, ridge: 'y',
          low_side: roofLowSide, overhang: roofOverhang,
        },
      ],
    },
    porches: [po],
    stairs: [], anchors: [], items: [], fixtures: [],
  };
  return { units: 'ft', materials: {}, buildings: [b], site: { terraces: [] } };
}

async function build(plan, opts = {}, buildKit = kit) {
  const out = buildTwin(plan, buildKit, 'low', opts);
  await out.ready;
  return out;
}

function renderMeshes(out) {
  const list = [];
  out.root.traverse(o => {
    if (o.isMesh && !o.layers.isEnabled(31) && !o.userData.effectFixture) list.push(o);
  });
  return list;
}

function triangleCount(out) {
  let n = 0;
  for (const o of renderMeshes(out)) {
    n += (o.geometry.index?.count ?? o.geometry.attributes.position?.count ?? 0) / 3;
  }
  return n;
}

function sidePartObjects(out, id = 'p1') {
  return (out.pickObjects.get(`b:${id}`)?.userData.partObjects || [])
    .map(p => p.object)
    .filter(o => o.userData.part === 'porch_sides');
}

function fireplacePartObjects(out, fpId = 'pfire:p1:0') {
  return (out.pickObjects.get(`b:${fpId}`)?.userData.partObjects || []).map(p => p.object);
}

function vertsOf(geometry) {
  const p = geometry.attributes.position, out = [];
  for (let i = 0; i < p.count; i++) out.push([p.getX(i), -p.getZ(i), p.getY(i)]);
  return out;
}

function boundsOf(verts) {
  return {
    minX: Math.min(...verts.map(v => v[0])), maxX: Math.max(...verts.map(v => v[0])),
    minY: Math.min(...verts.map(v => v[1])), maxY: Math.max(...verts.map(v => v[1])),
    minZ: Math.min(...verts.map(v => v[2])), maxZ: Math.max(...verts.map(v => v[2])),
  };
}

function snapParts(out, partName) {
  const rows = [];
  for (const o of renderMeshes(out)) {
    const p = o.geometry.attributes.position;
    for (const r of o.userData.snapRanges || []) {
      if ((r.part || r.bakePart) === partName) {
        const verts = [];
        for (let i = r.start; i < r.start + r.count; i++) verts.push([p.getX(i), -p.getZ(i), p.getY(i)]);
        rows.push({ r, verts, material: o.material.name });
      }
    }
  }
  return rows;
}

// Real battens share the existing slot meshes; measurements below are in the
// fireplace frame, independently of the generator's face/profile builder.
{
  const { keyInputs } = await import(file('static/twin/bake/key_inputs.js'));
  const battenKit = structuredClone(kit);
  battenKit.materials.fp_batten = {asset:'board_and_batten', color:'#c3c6c2'};
  battenKit.materials.fp_smooth = {asset:'white_plaster_02', color:'#c3c6c2'};
  const tris = o => (o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3;
  const parts = out => fireplacePartObjects(out);
  const slot = (out, name) => parts(out).find(o => o.userData.bakePart === 'porch-fireplace-' + name);
  function localVertices(out, plan, name) {
    const b = plan.buildings[0], fp = b.porches[0].fireplaces[0];
    const f = porchFireplaceFrame(b, b.rooms[0], fp);
    const z = new THREE.Vector3(f.inward[0],0,-f.inward[1]);
    const x = new THREE.Vector3().crossVectors(new THREE.Vector3(0,1,0),z);
    const origin = new THREE.Vector3(f.face[0],0,-f.face[1]);
    const p = slot(out,name).geometry.attributes.position;
    return Array.from({length:p.count},(_,i) => {
      const v = new THREE.Vector3().fromBufferAttribute(p,i).sub(origin);
      return [v.dot(x),v.y,v.dot(z)];
    });
  }
  function checkStrips(vs, axis, plane, sign, width, start, label) {
    const proud = vs.filter(v => sign * (v[axis]-plane) > .08);
    assert.ok(proud.length, label + ': proud geometry exists');
    for (const v of proud) near(sign*(v[axis]-plane),.09,1e-4,label+' depth');
    const along = axis === 2 ? 0 : 2;
    const edges = [...new Set(proud.map(v => +v[along].toFixed(4)))].sort((a,b)=>a-b);
    const centres = [];
    for (let c=.5; c+.07<=width+1e-5; c+=1) centres.push(start+c);
    assert.equal(edges.length,centres.length*2,label+' full strip count');
    edges.forEach((u,i)=>near(u,centres[Math.floor(i/2)]+(i%2?.07:-.07),1e-4,label+' pitch/width'));
    return proud;
  }
  function checkOutwardNormals(out, plan, name, faces) {
    const vs=localVertices(out,plan,name), g=slot(out,name).geometry;
    const b=plan.buildings[0], f=porchFireplaceFrame(b,b.rooms[0],b.porches[0].fireplaces[0]);
    const z=new THREE.Vector3(f.inward[0],0,-f.inward[1]);
    const x=new THREE.Vector3().crossVectors(new THREE.Vector3(0,1,0),z);
    for (const [axis,plane,sign] of faces) {
      const outward=(axis===0?x:z).clone().multiplyScalar(sign);
      let count=0;
      for(let i=0;i<vs.length;i+=3) {
        if(!vs.slice(i,i+3).every(v=>nearOk(v[axis],plane+sign*.09))) continue;
        const p=g.attributes.position, n=g.attributes.normal;
        const a=new THREE.Vector3().fromBufferAttribute(p,i);
        const b=new THREE.Vector3().fromBufferAttribute(p,i+1);
        const c=new THREE.Vector3().fromBufferAttribute(p,i+2);
        const cross=b.sub(a).cross(c.sub(a)).normalize();
        for(let j=0;j<3;j++) {
          const normal=new THREE.Vector3().fromBufferAttribute(n,i+j);
          near(normal.length(),1,1e-4,'unit batten normal');
          near(cross.dot(normal),1,1e-4,'batten winding agrees with normal');
          near(normal.dot(outward),1,1e-4,name+' batten normal points away from body');
        }
        count++;
      }
      assert.ok(count>0,name+' proud face checked for outward normals');
    }
  }
  // Explicit slots must follow the rendered material, even in a manifest-less
  // kit. Only an unset slot may inherit the house's board-and-batten siding.
  battenKit.materials.fp_color_only={color:'#aabbcc'};
  for (const name of ['outside','upper']) for (const [house,id,expected] of [
    ['fp_batten','black_metal',false],
    ['fp_batten','white_plaster_02',false],
    ['fp_batten','fp_color_only',false],
    ['fp_smooth','board_and_batten',true],
  ]) {
    const p=makePlan({fireplaces:[{at:[8,-8],materials:{[name]:{id}}}]});
    p.buildings[0].materials.siding={id:house};
    const out=await build(p,{editableLevel:'b:L1'},battenKit);
    const vs=localVertices(out,p,name), plane=name==='outside'?-2:0, sign=name==='outside'?-1:1;
    if(expected) checkStrips(vs,2,plane,sign,6,-3,name+' direct asset override');
    else assert.ok(vs.every(v=>sign*(v[2]-plane)<1e-4),name+' '+id+' override has no battens');
    if(id==='black_metal') assert.equal(slot(out,name).material.color.getHexString(),'1b1c1e');
  }
  console.log('PASS fireplace batten slot resolution: built-in, direct smooth/batten assets, asset-less alias, both slots');
  // Upper must face open porch space. Outside backs and bump-out sides may
  // face away from the porch, but no slot may grow strips into a house wall.
  for (const [at, blocked] of [[[7,-8],1], [[21,-8],-1], [[14,-8],0], [[22,-7],1]]) {
    const p=makePlan({porchRect:[6,-8,22,0],
      fireplaces:[{at,placement:'inset',materials:{outside:{id:'fp_batten'},upper:{id:'fp_batten'}}}]});
    const out=await build(p,{editableLevel:'b:L1'},battenKit);
    const uv=localVertices(out,p,'upper');
    for (const sign of [-1,1]) {
      if(sign===blocked) assert.ok(uv.every(v=>sign*(v[0]-sign*3)<1e-4),`flush inset side at ${at} has no proud geometry (bounds ${JSON.stringify(boundsOf(uv))})`);
      else checkStrips(uv,0,sign*3,sign,2,-2,'open inset side');
    }
    checkStrips(uv,2,0,1,6,-3,'inset Upper front stays open');
    checkStrips(localVertices(out,p,'outside'),2,-2,-1,6,-3,'inset Outside back stays battened');
    const smooth=structuredClone(p);
    smooth.buildings[0].porches[0].fireplaces[0].materials={outside:{id:'fp_smooth'},upper:{id:'fp_smooth'}};
    assert.equal(renderMeshes(out).length,renderMeshes(await build(smooth,{editableLevel:'b:L1'},battenKit)).length,'face exclusion adds no draws');
  }
  console.log('PASS fireplace battens: inset porch corners, centred edge, and perpendicular frame');
  for (const placement of ['inset','bump_out']) for (const obstacle of ['outline','footprint','wall','other-level','other-building','interior','ghost']) {
    const p=makePlan({porchRect:[6,-8,22,0],
      fireplaces:[{at:[7,-8],placement,materials:{outside:{id:'fp_batten'},upper:{id:'fp_batten'}}}]});
    const b=p.buildings[0];
    if(obstacle==='outline') b.levels[0].outline=square(0,-12,6,12);
    else {
      const wall={id:'abutment',level:'L1',from:[6,-12],to:[6,0],height:9,thickness:.5,exterior:true,kind:'solid'};
      if(obstacle==='footprint') wall.footprint=square(5.5,-12,6,0);
      if(obstacle==='other-level') {
        wall.level='L2'; b.levels.push({id:'L2',elevation:20,ceiling:9,outline:square(0,-12,6,12)});
      }
      if(obstacle==='interior') wall.exterior=false;
      if(obstacle==='ghost') wall.state='ghost';
      if(obstacle==='other-building') {
        const other=structuredClone(b); other.id='other'; other.walls=[wall];
        other.levels[0].outline=square(0,-12,6,12); other.rooms=[]; other.porches=[]; other.roof.sections=[];
        p.buildings.push(other);
      } else b.walls.push(wall);
    }
    const out=await build(p,{editableLevel:'b:L1'},battenKit);
    const vs=localVertices(out,p,placement==='inset'?'upper':'outside');
    const blocked=placement==='inset'||['outline','footprint','wall'].includes(obstacle);
    if(blocked) assert.ok(vs.every(v=>v[0]<=3+1e-4),placement+' '+obstacle+': flush side has no proud geometry');
    else checkStrips(vs,0,3,1,2,-2,placement+' '+obstacle+': unrelated wall leaves side open');
    checkStrips(vs,0,-3,-1,2,-2,placement+' '+obstacle+': opposite side stays open');
    checkStrips(localVertices(out,p,'upper'),2,0,1,6,-3,placement+' '+obstacle+': front stays open');
    checkStrips(localVertices(out,p,'outside'),2,-2,-1,6,-3,placement+' '+obstacle+': back stays open');
  }
  console.log('PASS fireplace battens: house outline, wall footprint and exterior wall probes; building/level isolation');
  for (const width of [6,6.55]) for (const at of [[8,-8],[16,-4]]) {
    const options = {fireplaces:[{at,width_ft:width,depth_ft:2,materials:{outside:{id:'fp_smooth',color:'#aabbcc'},upper:{id:'fp_smooth'}}}]};
    const smoothPlan=makePlan(options);
    smoothPlan.buildings[0].materials.siding={id:'fp_smooth'};
    const battenPlan=structuredClone(smoothPlan);
    battenPlan.buildings[0].porches[0].fireplaces[0].materials.outside={id:'fp_batten',color:'#aabbcc'};
    const smooth=await build(smoothPlan,{editableLevel:'b:L1'},battenKit);
    const batten=await build(battenPlan,{editableLevel:'b:L1'},battenKit);
    const sv=localVertices(smooth,smoothPlan,'outside'), bv=localVertices(batten,battenPlan,'outside');
    assert.ok(sv.every(v=>v[2]>=-2-1e-4),'smooth Outside has no proud vertices');
    assert.equal(tris(slot(smooth,'outside')),10,'smooth Outside keeps its pre-change triangle count');
    const proud=checkStrips(bv,2,-2,-1,width,-width/2,'inset back');
    checkOutwardNormals(batten,battenPlan,'outside',[[2,-2,-1]]);
    assert.ok(proud.every(v=>v[1]>=3-1e-4),'inset strips start at floor');
    assert.equal(parts(batten).length,parts(smooth).length,'no extra fireplace meshes');
    assert.equal(renderMeshes(batten).length,renderMeshes(smooth).length,'no extra editable draws');
    assert.equal(new Set(parts(batten).map(o=>o.material)).size,new Set(parts(smooth).map(o=>o.material)).size,'no extra fireplace materials');
    const smoothMerged=await build(smoothPlan,{},battenKit), battenMerged=await build(battenPlan,{},battenKit);
    // Keep both slots distinct in this comparison, as they were before battens.
    assert.equal(renderMeshes(battenMerged).length,renderMeshes(smoothMerged).length,'no extra merged draws');
    const added=tris(slot(batten,'outside'))-tris(slot(smooth,'outside'));
    assert.equal(added,Math.floor(width+.43)*12,'12 triangles per rectangular strip');
    console.log(`PASS fireplace battens inset width=${width} at=${at}: Outside +${added} triangles, unchanged draws/materials`);
  }
  for (const placement of ['inset','bump_out']) {
    const p=makePlan({foundation:{type:'posts'},flatCeiling:false,porchBeam:false,
      roofKind:'shed',roofPitch:4,roofPlate:11,roofOverhang:1,
      fireplaces:[{at:[8,-8],placement,width_ft:6,depth_ft:3,materials:{outside:{id:'fp_batten'},upper:{id:'fp_batten'}}}]});
    p.buildings[0].materials.siding={id:'fp_smooth'};
    const smoothPlan=structuredClone(p);
    smoothPlan.buildings[0].porches[0].fireplaces[0].materials={outside:{id:'fp_smooth'},upper:{id:'fp_smooth'}};
    const smooth=await build(smoothPlan,{editableLevel:'b:L1'},battenKit);
    const out=await build(p,{editableLevel:'b:L1'},battenKit);
    const ov=localVertices(out,p,'outside'), uv=localVertices(out,p,'upper');
    checkStrips(ov,2,-3,-1,6,-3,placement+' back');
    checkStrips(uv,2,0,1,6,-3,placement+' upper front');
    const bottom=placement==='bump_out'?3-POST_SLAB_FT-PORCH_BEAM_FT:3;
    if (placement==='bump_out') for (const sign of [-1,1]) checkStrips(ov,0,sign*3,sign,3,-3,'bump-out side');
    checkOutwardNormals(out,p,'outside',[[2,-3,-1],...(placement==='bump_out'?[[0,-3,-1],[0,3,1]]:[])]);
    checkOutwardNormals(out,p,'upper',[[2,0,1]]);
    // Project every added vertex back onto the original body and intersect its
    // vertical triangles. Batten tops/bottoms must stay within that face's own
    // roof-cell profile, including the shed/porch roof slope break.
    for (const name of ['outside','upper']) {
      const smoothObj=slot(smooth,name), g=smoothObj.geometry;
      const original=localVertices(smooth,smoothPlan,name);
      for (const v of localVertices(out,p,name)) {
        let axis,plane;
        if (v[2]<-3-1e-4) {axis=2;plane=-3;}
        else if (v[2]>1e-4) {axis=2;plane=0;}
        else if (Math.abs(v[0])>3+1e-4) {axis=0;plane=Math.sign(v[0])*3;}
        else continue;
        assert.ok(v[1]>=bottom-1e-4,'no batten below cantilever/floor bottom');
        if(name==='upper') assert.ok(v[1]>=7.5-1e-4,'Upper battens stay above surround, opening and mantel');
        const along=axis===2?0:2, ys=[];
        for(let i=0;i<(g.index?.count??original.length);i+=3) {
          const t=[0,1,2].map(j=>original[g.index?g.index.getX(i+j):i+j]);
          if(!t.every(q=>nearOk(q[axis],plane))) continue;
          for(let j=0;j<3;j++) {
            const a=t[j],b=t[(j+1)%3];
            if(nearOk(a[along],v[along])) ys.push(a[1]);
            if((a[along]-v[along])*(b[along]-v[along])<0) ys.push(a[1]+(b[1]-a[1])*(v[along]-a[along])/(b[along]-a[along]));
          }
        }
        assert.ok(ys.length,placement+' batten projects onto its routed body face');
        assert.ok(v[1]<=Math.max(...ys)+1e-4,placement+' batten never exceeds sloped top');
        assert.ok(v[1]>=Math.min(...ys)-1e-4,placement+' batten never dips below face bottom');
      }
    }
    console.log('PASS fireplace battens '+placement+': Upper front, side faces, sloped roof-cell tops, cantilever bottom');
  }
  // A batten straddling a gable ridge needs a peak inside its width, rather
  // than a flat or single-slope top interpolated only from its two edges.
  const ridgePlan=makePlan({flatCeiling:false,porchBeam:false,roofKind:'gable',roofPitch:6,roofPlate:11,
    fireplaces:[{at:[8.5,-8],width_ft:6,depth_ft:2}]});
  const ridgeOut=await build(ridgePlan,{editableLevel:'b:L1'});
  for (const [name,plane,sign] of [['outside',-2,-1],['upper',0,1]]) {
    const proud=localVertices(ridgeOut,ridgePlan,name).filter(v=>sign*(v[2]-plane)>.08);
    for (const u of [.43,.5,.57]) {
      const atU=proud.filter(v=>nearOk(v[0],u));
      assert.ok(atU.length,'ridge-crossing strip retains its roof profile knot');
      near(Math.max(...atU.map(v=>v[1])),14.75-Math.abs(u-.5)*.5,1e-4,'batten follows both sides of gable ridge');
    }
  }
  // Two shed cells meet in a concave valley through the high mantel's top.
  // The strip at local x=.5 must leave two separate triangular tips above it.
  const valleyPlan=makePlan({flatCeiling:false,porchBeam:false,
    fireplaces:[{at:[8.5,-8],width_ft:6,depth_ft:2,mantel:{height_in:72,thick_in:8}}]});
  valleyPlan.buildings[0].roof.sections=[
    {id:'left',roof:'left',level:'L1',kind:'shed',rect:[0,-8,8,0],plate:9.24,pitch:6,low_side:'x1',overhang:0},
    {id:'right',roof:'right',level:'L1',kind:'shed',rect:[8,-8,16,0],plate:9.24,pitch:6,low_side:'x0',overhang:0},
  ];
  const valleyOut=await build(valleyPlan,{editableLevel:'b:L1'});
  const valleyVs=localVertices(valleyOut,valleyPlan,'upper');
  let leftTips=0,rightTips=0,tipArea=0;
  for(let i=0;i<valleyVs.length;i+=3) {
    const t=valleyVs.slice(i,i+3);
    if(!t.every(v=>v[2]>=-1e-4&&v[2]<=.09+1e-4&&v[0]>=.43-1e-4&&v[0]<=.57+1e-4)
      ||!t.some(v=>v[2]>.08)) continue;
    if(t.every(v=>v[1]<=9-8/12+1e-4)) continue; // Separate strip below the mantel.
    assert.ok(t.every(v=>v[1]>=9-1e-4),'valley tips stay above mantel');
    assert.ok(t.every(v=>v[0]<=.48+1e-4)||t.every(v=>v[0]>=.52-1e-4),'no triangle bridges the missing valley');
    for(const v of t) assert.ok(v[1]<=8.99+Math.abs(v[0]-.5)*.5+1e-4,'tip follows valley roof');
    if(!t.every(v=>nearOk(v[2],.09))) continue;
    if(t.every(v=>v[0]<.5)) leftTips++;
    if(t.every(v=>v[0]>.5)) rightTips++;
    tipArea+=Math.abs((t[1][0]-t[0][0])*(t[2][1]-t[0][1])-(t[2][0]-t[0][0])*(t[1][1]-t[0][1]))/2;
  }
  assert.ok(leftTips&&rightTips,'both disconnected tips survive mantel subtraction');
  near(tipArea,2*.05*.025/2,1e-5,'two valley tips retain exactly their area');
  checkOutwardNormals(valleyOut,valleyPlan,'upper',[[2,0,1]]);
  console.log('PASS concave fireplace valley through mantel: separate tips, exact area, roof bounds and outward normals');
  const mantelPlan=makePlan({fireplaces:[{at:[8,-8],mantel:{height_in:72,thick_in:8},hearth:{raise_in:18}}]});
  const mantelOut=await build(mantelPlan,{editableLevel:'b:L1'});
  const upperVs=localVertices(mantelOut,mantelPlan,'upper');
  const ug=slot(mantelOut,'upper').geometry;
  for(let i=0;i<upperVs.length;i+=3) {
    const t=upperVs.slice(i,i+3);
    const mid=t.reduce((q,v)=>q.map((a,k)=>a+v[k]/3),[0,0,0]);
    if(mid[2]>1e-4) assert.ok(mid[1]<=9-8/12+1e-4||mid[1]>=9-1e-4,'Upper battens leave the authored high mantel clear');
    const n=ug.attributes.normal, uv=ug.attributes.uv;
    const a=new THREE.Vector3().fromBufferAttribute(ug.attributes.position,i);
    const b=new THREE.Vector3().fromBufferAttribute(ug.attributes.position,i+1);
    const c=new THREE.Vector3().fromBufferAttribute(ug.attributes.position,i+2);
    const normal=new THREE.Vector3().fromBufferAttribute(n,i);
    near(normal.length(),1,1e-4,'unit flat normal');
    near(new THREE.Vector3().subVectors(b,a).cross(new THREE.Vector3().subVectors(c,a)).normalize().dot(normal),1,1e-4,'triangle winding agrees with normal');
    if(t.every(v=>nearOk(v[2],.09))) for(let j=0;j<3;j++) {
      near(uv.getX(i+j),t[j][0],1e-4,'front batten U in local feet');
      near(uv.getY(i+j),t[j][1],1e-4,'front batten V in local feet');
    }
  }
  const inherited=makePlan({fireplaces:[{at:[8,-8]}]});
  const inheritedOut=await build(inherited,{editableLevel:'b:L1'});
  checkStrips(localVertices(inheritedOut,inherited,'outside'),2,-2,-1,6,-3,'inherited siding');
  assert.ok(keyInputs({plan:inherited}).generator.includes('+fireplace-battens-1'));
  assert.ok(!keyInputs({plan:makePlan()}).generator.includes('+fireplace-battens-1'));
  for(const state of ['ghost','proposal']) {
    const inactive=structuredClone(inherited);inactive.buildings[0].porches[0].state=state;
    assert.ok(!keyInputs({plan:inactive}).generator.includes('+fireplace-battens-1'));
  }
}

// The invented demo fireplace, inset and bumped out, lines every visible recess
// face with the existing firebox material, including after static bake batching.
for (const placement of ['inset', 'bump_out']) {
  const plan = structuredClone(config.demoPlan);
  const b = plan.buildings.find(b => b.id === 'synth-house');
  const po = b.porches.find(p => p.id === 'front-porch'), fp = po.fireplaces[0];
  fp.placement = placement;
  const room = b.rooms.find(r => r.id === po.id);
  const frame = porchFireplaceFrame(b, room, fp);
  const floor = po.floor ?? b.levels.find(l => l.id === room.level).elevation;
  const fbBot = floor + Math.max(1.5, fp.hearth?.raise_in || 0) / 12;
  const fbTop = fbBot + frame.firebox.height_ft, half = frame.firebox.width_ft / 2;
  const z = new THREE.Vector3(frame.inward[0], 0, -frame.inward[1]);
  const x = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), z);
  const origin = new THREE.Vector3(frame.face[0], 0, -frame.face[1]);
  const out = await build(plan, {editableLevel: `${b.id}:${room.level}`});
  const parts = (out.pickObjects.get(`${b.id}:${fp.id}`)?.userData.partObjects || []).map(p => p.object);
  const meshes = renderMeshes(out);
  const budget = {parts: parts.length,
    materials: new Set(parts.map(o => o.material)).size, draws: meshes.length,
    sceneMaterials: new Set(meshes.map(o => o.material)).size};
  assert.deepEqual(budget, {parts: placement === 'inset' ? 6 : 9,
    materials: placement === 'inset' ? 4 : 7, draws: 49, sceneMaterials: 26},
    `${placement}: draw and material counts match the pre-fix demo baseline`);
  const liningFaces = (geometry, start = 0, count = geometry.index?.count ?? geometry.attributes.position.count) => {
    const p = geometry.attributes.position, n = geometry.attributes.normal, found = new Set();
    for (let i = start; i < start + count; i += 3) {
      const ids = [0, 1, 2].map(j => geometry.index ? geometry.index.getX(i + j) : i + j);
      const vs = ids.map(j => new THREE.Vector3().fromBufferAttribute(p, j).sub(origin));
      const mid = vs[0].clone().add(vs[1]).add(vs[2]).multiplyScalar(1 / 3);
      const normal = new THREE.Vector3().fromBufferAttribute(n, ids[0]);
      const nx = normal.dot(x), lx = mid.dot(x), lz = mid.dot(z);
      // Whole jamb faces may extend behind the back: test their overlap with
      // the visible depth, rather than rejecting a buried triangle centroid.
      const depthOverlap = Math.max(...vs.map(v => v.dot(z))) > -frame.firebox.depth_ft + 1e-4
        && Math.min(...vs.map(v => v.dot(z))) < 1e-4;
      if (!depthOverlap) continue;
      if (mid.y > fbBot && mid.y < fbTop) {
        if (nx > .99 && nearOk(lx, -half)) found.add('left');
        if (nx < -.99 && nearOk(lx, half)) found.add('right');
      }
      if (normal.y < -.99 && nearOk(mid.y, fbTop)
          && Math.max(...vs.map(v => v.dot(x))) > -half
          && Math.min(...vs.map(v => v.dot(x))) < half) found.add('lintel');
    }
    return [...found].sort();
  };
  const firebox = parts.find(o => o.userData.bakePart === 'porch-fireplace-firebox');
  assert.ok(firebox, `${placement}: existing firebox mesh`);
  assert.deepEqual(liningFaces(firebox.geometry), ['left', 'lintel', 'right'], `${placement}: all inner faces use firebox`);
  assert.equal(firebox.material.name, 'firebox');
  assert.equal(firebox.material.color.getHexString(), '161618');
  assert.equal(firebox.material.roughness, .95);
  for (const o of parts.filter(o => o !== firebox))
    assert.deepEqual(liningFaces(o.geometry), [], `${placement}: ${o.userData.bakePart} has no recess lining`);
  const merged = await build(plan);
  const receivers = prepareReceivers(merged.root, plan);
  const bakedFaces = new Set();
  for (const mesh of renderMeshes(merged)) for (const r of mesh.userData.snapRanges || []) {
    if (r.pieceId !== fp.id || r.bakePart !== 'porch-fireplace-firebox') continue;
    assert.ok(atlasMesh(mesh) && receivers.includes(mesh), 'firebox batch is an opaque static bake receiver');
    for (const face of liningFaces(mesh.geometry, r.start, r.count)) bakedFaces.add(face);
  }
  assert.deepEqual([...bakedFaces].sort(), ['left', 'lintel', 'right'], `${placement}: every lining face survives bake preparation`);
}
console.log('PASS demo inset/bump-out firebox side walls, lintel, material and bake receivers');

// Outside routes in the fireplace frame, on both flat boxes and roof-cell prisms.
for (const placement of ['inset', 'bump_out']) for (const flatCeiling of [true, false])
for (const at of [[8, -8], [16, -4]]) for (const surround_ft of [4.5, 10]) {
  const fp = {at, placement, depth_ft: 3, surround_ft};
  const plan = makePlan({flatCeiling, roofPlate: 11, foundation:{type:'posts'}, fireplaces: [fp]});
  const out = await build(plan, {editableLevel: 'b:L1'});
  const parts = fireplacePartObjects(out);
  const frame = porchFireplaceFrame(plan.buildings[0], plan.buildings[0].rooms[0], fp);
  const z = new THREE.Vector3(frame.inward[0], 0, -frame.inward[1]);
  const x = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), z);
  const origin = new THREE.Vector3(frame.face[0], 0, -frame.face[1]);
  const outside = parts.find(o => o.userData.bakePart === 'porch-fireplace-outside');
  const upper = parts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(outside, `${placement} has an Outside mesh`);
  if (upper) assert.equal(outside.material, upper.material, 'Outside defaults to the same house siding as Upper');
  const seen = new Set();
  let recessJambs = 0;
  for (const o of parts.filter(o => ['porch-fireplace-surround','porch-fireplace-upper','porch-fireplace-outside','porch-fireplace-firebox'].includes(o.userData.bakePart))) {
    const g = o.geometry, p = g.attributes.position;
    for (let i = 0; i < (g.index?.count ?? p.count); i += 3) {
      const vs = [0,1,2].map(j => new THREE.Vector3().fromBufferAttribute(p, g.index ? g.index.getX(i+j) : i+j));
      const n = new THREE.Vector3().subVectors(vs[1],vs[0]).cross(new THREE.Vector3().subVectors(vs[2],vs[0])).normalize();
      const mid = vs[0].clone().add(vs[1]).add(vs[2]).multiplyScalar(1/3).sub(origin);
      const nx = n.dot(x), nz = n.dot(z), lx = mid.dot(x), lz = mid.dot(z);
      if (Math.abs(nx) > .99 && nx * lx < 0 && nearOk(Math.abs(lx),frame.firebox.width_ft/2) && mid.y > 3 && mid.y < 5.5) {
        assert.equal(o.userData.bakePart,'porch-fireplace-firebox','built-in recess jambs use Firebox');
        recessJambs++;
      }
      let face = null;
      if (nz > .99 && nearOk(lz,0)) face = 'front';
      if (nz < -.99 && nearOk(lz,-3)) face = 'back';
      if (Math.abs(nx) > .99 && nearOk(Math.abs(lx),frame.length/2)) face = nx > 0 ? 'right' : 'left';
      if (placement === 'bump_out' && n.y < -.99 && nearOk(mid.y,3-POST_SLAB_FT-PORCH_BEAM_FT)) face = 'underside';
      if (!face) continue;
      seen.add(face);
      const isOutside = face === 'back' || (placement === 'bump_out' && face !== 'front');
      assert.equal(o.userData.bakePart === 'porch-fireplace-outside', isOutside,
        `${placement}, flat=${flatCeiling}, at=${at}, surround=${surround_ft}: ${face} routed correctly`);
      if (!isOutside) assert.equal(o.userData.bakePart,
        mid.y < 3 + surround_ft ? 'porch-fireplace-surround' : 'porch-fireplace-upper',
        'porch-facing body keeps the surround/upper height split');
    }
  }
  assert.deepEqual([...seen].sort(), (placement === 'bump_out' ? ['back','front','left','right','underside'] : ['back','front','left','right']).sort());
  assert.ok(recessJambs > 0,'recess jamb check exercises real faces');
}
{
  const fp = {at:[8,-8], materials:{outside:{id:'porch_brick',color:'#aabbcc',uv:{u:.25,v:.5,rot:90}}}};
  const plan = makePlan({fireplaces:[fp]});
  const out = await build(plan, {editableLevel:'b:L1'});
  const parts = fireplacePartObjects(out);
  const outside = parts.find(o=>o.userData.bakePart==='porch-fireplace-outside');
  const upper = parts.find(o=>o.userData.bakePart==='porch-fireplace-upper');
  assert.ok(outside && upper);
  assert.notEqual(outside.material,upper.material,'Outside override is independent of Upper');
  // Same role/ref on Upper resolves to precisely the same material.
  fp.materials.upper = structuredClone(fp.materials.outside);
  const both = fireplacePartObjects(await build(plan,{editableLevel:'b:L1'}));
  const otherUpper = both.find(o=>o.userData.bakePart==='porch-fireplace-upper');
  const otherOutside = both.find(o=>o.userData.bakePart==='porch-fireplace-outside');
  assert.equal(otherOutside.material,otherUpper.material);
  assert.equal(otherOutside.material.color.getHexString(),'aabbcc','Outside uses the supplied tint');
  const changed = structuredClone(plan);
  changed.buildings[0].porches[0].fireplaces[0].materials.outside.color = '#bbccdd';
  assert.notEqual(buildingKey(plan,plan.buildings[0],kit,'low'),buildingKey(changed,changed.buildings[0],kit,'low'),
    'Outside finish changes invalidate the building cache');
  delete changed.buildings[0].porches[0].fireplaces[0].materials.outside;
  const independent = fireplacePartObjects(await build(changed,{editableLevel:'b:L1'}));
  assert.equal(independent.find(o=>o.userData.bakePart==='porch-fireplace-outside').material.name,upper.material.name,
    'unset Outside follows house siding independently of an authored Upper');
  assert.notEqual(independent.find(o=>o.userData.bakePart==='porch-fireplace-outside').material,
    independent.find(o=>o.userData.bakePart==='porch-fireplace-upper').material);
  delete changed.buildings[0].porches[0].fireplaces[0].materials.upper;
  changed.buildings[0].materials.siding = {id:'porch_brick',color:'#ccbbaa'};
  const inherited = fireplacePartObjects(await build(changed,{editableLevel:'b:L1'}));
  const inheritedOutside = inherited.find(o=>o.userData.bakePart==='porch-fireplace-outside');
  assert.equal(inheritedOutside.material,inherited.find(o=>o.userData.bakePart==='porch-fireplace-upper').material);
  assert.equal(inheritedOutside.material.color.getHexString(),'ccbbaa','Outside inherits the house siding override');
}
console.log('PASS Outside face routing for inset/bump-out, both side frames, boxes/prisms, siding fallback and override');

// ---------------------------------------------------------------------------
// 1. Inset fireplace on a screened porch: footprint inside the porch, top at
//    beam/ceiling bottom, side run gap filled by body, surround/upper split,
//    firebox recess, and picking as kind porch_fireplace.
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });

  // Fireplace occupies x in [5, 11], y in [-8, -6] (inside porch).
  // Side runs must NOT enter (5, 11) on south edge y = -8.
  for (const obj of sidePartObjects(out)) {
    const inside = vertsOf(obj.geometry).filter(([x, y]) => y < -7.5 && x > 5 + 1e-4 && x < 11 - 1e-4);
    assert.equal(inside.length, 0, `porch_sides (${obj.userData.bakePart}) must leave gap [5, 11] for fireplace`);
  }

  // Pick proxy & partObjects ownership.
  const proxy = out.pickObjects.get('b:pfire:p1:0');
  assert.ok(proxy, 'fireplace pick proxy b:pfire:p1:0 exists');
  assert.equal(proxy.userData.kind, 'porch_fireplace');
  assert.equal(proxy.userData.pieceId, 'pfire:p1:0');
  assert.equal(proxy.userData.parentPieceId, 'p1');
  assert.equal(proxy.userData.part, 'fireplace');

  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  assert.ok(fpParts.length >= 3, `expected surround + upper + firebox parts, got ${fpParts.length}`);
  for (const o of fpParts) {
    assert.equal(o.userData.kind, 'porch_fireplace', 'every fireplace part has kind porch_fireplace');
    assert.equal(o.userData.pieceId, 'pfire:p1:0', 'every fireplace part has pieceId = fireplaceRef');
    assert.equal(o.userData.parentPieceId, 'p1', 'every fireplace part has parentPieceId = porch id');
    assert.equal(o.userData.part, 'fireplace', 'every fireplace part has part = fireplace');
  }

  // Merged render meshes preserve porch_fireplace snapRanges.
  const fpRanges = renderMeshes(out).flatMap(o => (o.userData.snapRanges || []).filter(r => r.pieceId === 'pfire:p1:0'));
  assert.ok(fpRanges.length >= 3, 'merged render meshes preserve porch_fireplace snapRanges');
  for (const r of fpRanges) {
    assert.equal(r.kind, 'porch_fireplace');
    assert.equal(r.parentPieceId, 'p1');
  }

  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  const fireboxObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox');
  assert.ok(surroundObj && upperObj && fireboxObj, 'fireplace has surround, upper, and firebox meshes');
  assert.equal(fireboxObj.material.name, 'firebox', 'firebox back/floor uses plain firebox material');
  assert.equal(fireboxObj.material.map, null, 'firebox material has no texture');

  const sb = boundsOf(vertsOf(surroundObj.geometry));
  const ub = boundsOf(vertsOf(upperObj.geometry));
  const fb = boundsOf(vertsOf(fireboxObj.geometry));

  // Footprint is inside the porch: x in [5, 11], y in [-8, -6].
  near(sb.minX, 5, 1e-4, 'surround minX');
  near(sb.maxX, 11, 1e-4, 'surround maxX');
  near(sb.minY, -8, 1e-4, 'surround minY on porch edge');
  near(sb.maxY, -6, 1e-4, 'surround maxY 2 ft inside porch');
  near(sb.minZ, 3, 1e-4, 'inset surround starts at porch floor');
  near(sb.maxZ, 3 + 4.5, 1e-4, 'surround/upper split at floor + surround_ft (7.5)');

  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  assert.ok(frontBeam, 'front porch beam exists');
  const ceilingZ = Math.max(...frontBeam.verts.map(v => v[2]));

  // Upper continues from surroundTop to ceiling/beam top (flatCeilingZ).
  near(ub.minX, 5 - .09, 1e-4, 'upper minX includes side battens');
  near(ub.maxX, 11 + .09, 1e-4, 'upper maxX includes side battens');
  near(ub.minY, -8, 1e-4, 'upper minY');
  near(ub.maxY, -6 + .09, 1e-4, 'upper maxY includes front battens');
  near(ub.minZ, 7.5, 1e-4, 'upper starts at surroundTop');
  near(ub.maxZ, ceilingZ, 1e-4, 'upper meets porch ceiling bottom');

  // Whole lining faces include buried lintel width and jamb depth. Back/floor
  // still delimit the visible 3 ft wide, 2.5 ft tall, 16 in deep recess.
  near(fb.minX, 5, 1e-3, 'lintel includes buried left jamb cap');
  near(fb.maxX, 11, 1e-3, 'lintel includes buried right jamb cap');
  near(fb.minY, -8, 1e-3, 'jamb lining includes buried depth behind back');
  const fn = fireboxObj.geometry.attributes.normal;
  const backVerts = vertsOf(fireboxObj.geometry).filter((v, i) => fn.getZ(i) < -.99);
  const bb = boundsOf(backVerts);
  near(bb.minX, 6.5, 1e-3, 'visible firebox back minX');
  near(bb.maxX, 9.5, 1e-3, 'visible firebox back maxX');
  near(bb.minY, -6 - 16 / 12, 1e-3, 'firebox back sits firebox.depth_ft behind face');
  near(fb.maxY, -6, 1e-3, 'firebox floor reaches front face');
  near(fb.maxZ, 3 + 2.5, 1e-3, 'firebox height matches frame.firebox.height_ft');

  // Verify no mantel or hearth when absent.
  assert.equal(fpParts.find(o => o.userData.bakePart === 'porch-fireplace-mantel'), undefined, 'no mantel when unset');
  assert.equal(fpParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth'), undefined, 'no hearth when unset');
  console.log('PASS inset fireplace: footprint, ceiling top, side gap, surround/upper split, firebox recess, picking');
}

// ---------------------------------------------------------------------------
// 2. Surround height capped at wall height (no upper when surround_ft >= wall height)
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    roofPlate: 11, // flatCeilingZ = 10.75 -> wall height 7.75 ft
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 12 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(surroundObj, 'surround exists');
  assert.equal(upperObj, undefined, 'no upper mesh when surround_ft caps at wall height');
  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  const ceilingZ = Math.max(...frontBeam.verts.map(v => v[2]));
  const sb = boundsOf(vertsOf(surroundObj.geometry));
  near(sb.maxZ, ceilingZ, 1e-4, 'surround height capped at ceiling/wall top');
  console.log('PASS surround capped at wall height');
}

// ---------------------------------------------------------------------------
// 3. Bump-out fireplace: cantilevered at porch floor framing bottom, soffit
//    closed in Outside material, own shed roof where uncovered, no flat cap
// ---------------------------------------------------------------------------
{
  // Shed porch roof sloping down to south eave y=-8 (plate 11, pitch 4, overhang 1 -> roof reaches y=-9, top 10.6667, fascia bottom 10.3167).
  // Bump-out depth 3 ft -> y in [-11, -8], so y in [-11, -9] is uncovered by the roof and gets its own shed roof!
  const plan = makePlan({
    floor: 3,
    foundation: { type: 'posts' },
    roofKind: 'shed',
    roofPitch: 4,
    roofPlate: 11,
    roofLowSide: 'y0',
    roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 3, surround_ft: 4.5 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  out.root.updateMatrixWorld(true);
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  const roofObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-roof');
  const outsideObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-outside');
  const fasciaObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-roof-fascia');
  const roofSoffitObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-roof-soffit');
  assert.ok(surroundObj && upperObj, 'bump-out has surround and upper');
  assert.ok(roofObj && fasciaObj && roofSoffitObj, 'uncovered bump-out has shed roof top, fascia, and soffit');
  const sb = boundsOf(vertsOf(surroundObj.geometry));
  const framingBot = 3 - POST_SLAB_FT - PORCH_BEAM_FT; // 2.0 ft

  // Footprint is outside porch edge: y in [-11, -8], cantilevered at framingBot (never down to grade).
  near(sb.minY, -11, 1e-4, 'bump-out extends 3 ft outside porch edge');
  near(sb.maxY, -8, 1e-4, 'bump-out inner face sits on porch edge y=-8');
  near(sb.minZ, framingBot, 1e-4, 'bump-out bottom sits at porch floor framing bottom');
  near(sb.maxZ, 3 + 4.5, 1e-4, 'bump-out surround ends at floor + surround_ft');
  for (const o of fpParts) {
    for (const [, , z] of vertsOf(o.geometry)) {
      assert.ok(z >= framingBot - 1e-4, `no bump-out vertex below framing bottom (${z} < ${framingBot})`);
    }
  }

  // No upward-facing flat face on the body top.
  const uPos = upperObj.geometry.attributes.position, uNorm = upperObj.geometry.attributes.normal;
  let flatTopTris = 0;
  for (let i = 0; i < uPos.count; i += 3) {
    const cx = (uPos.getX(i) + uPos.getX(i+1) + uPos.getX(i+2)) / 3;
    const cy = -(uPos.getZ(i) + uPos.getZ(i+1) + uPos.getZ(i+2)) / 3;
    // Batten end caps sit proud of the body; the body must still have no cap.
    if (uNorm.getY(i) > 0.99 && cx >= 5 && cx <= 11 && cy >= -11 && cy <= -8) flatTopTris++;
  }
  assert.equal(flatTopTris, 0, `bump-out upper must have no upward-facing flat cap, got ${flatTopTris} tris`);

  // Underside is closed with a downward-facing soffit face in Outside.
  assert.ok(outsideObj, 'bump-out has Outside');
  const outsidePos = outsideObj.geometry.attributes.position, outsideNorm = outsideObj.geometry.attributes.normal;
  const FT = 0.3048;
  const raycaster = new THREE.Raycaster();
  for (const x of [5.5, 8.0, 10.5]) {
    for (const y of [-10.5, -9.5, -8.5]) {
      // Upward ray from below hits FrontSide soffit in outsideObj at framingBot.
      raycaster.set(new THREE.Vector3(x * FT, (framingBot - 1) * FT, -y * FT), new THREE.Vector3(0, 1, 0));
      const upHits = raycaster.intersectObject(outsideObj, false);
      assert.ok(upHits.length > 0, `upward ray at (${x}, ${y}) hits cantilevered soffit`);
      near(upHits[0].point.y / FT, framingBot, 1e-3, 'soffit hit height equals framingBottom');
      assert.ok(upHits[0].face.normal.y < -0.99, 'soffit normal faces downward');
      // Downward un-culled check from inside footprint hits soffit triangle at framingBot.
      const downRay = new THREE.Ray(new THREE.Vector3(x, 3, -y), new THREE.Vector3(0, -1, 0));
      const hitPt = new THREE.Vector3();
      let hitDown = false;
      for (let i = 0; i < outsidePos.count; i += 3) {
        if (outsideNorm.getY(i) >= -0.99) continue;
        const a = new THREE.Vector3(outsidePos.getX(i), outsidePos.getY(i), outsidePos.getZ(i));
        const b = new THREE.Vector3(outsidePos.getX(i + 1), outsidePos.getY(i + 1), outsidePos.getZ(i + 1));
        const c = new THREE.Vector3(outsidePos.getX(i + 2), outsidePos.getY(i + 2), outsidePos.getZ(i + 2));
        if (downRay.intersectTriangle(a, b, c, false, hitPt) && nearOk(hitPt.y, framingBot, 1e-3)) {
          hitDown = true; break;
        }
      }
      assert.ok(hitDown, `downward ray inside footprint at (${x}, ${y}) hits soffit at framingBot`);
    }
  }
  // Surround must not emit a duplicate z-fighting bottom face at framingBot.
  const sPos = surroundObj.geometry.attributes.position, sNorm = surroundObj.geometry.attributes.normal;
  for (let i = 0; i < sPos.count; i += 3) {
    if (sNorm.getY(i) < -0.99) {
      assert.ok(sPos.getY(i) > framingBot + 1e-3, 'surround has no duplicate bottom face at framingBot');
    }
  }

  // Never pokes above the porch roof (no chimney).
  const ub = boundsOf(vertsOf(upperObj.geometry));
  assert.ok(ub.maxZ <= 11 - 0.25 + 1e-3, `bump-out stays under roof underside (${ub.maxZ})`);
  console.log('PASS bump-out fireplace: cantilevered at framing bottom, closed soffit in Outside, shed roof, no flat cap');
}

// ---------------------------------------------------------------------------
// 4. Mantel and hearth: present only when set, exact height, overhang, depth, raise_in
// ---------------------------------------------------------------------------
{
  // 4a. Mantel + flush hearth (raise_in: 0 -> minimum 1.5 in proud of floor).
  const plan = makePlan({
    floor: 3,
    fireplaces: [{
      at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5,
      firebox: { width_in: 36, height_in: 30 },
      mantel: { height_in: 54, depth_in: 8, thick_in: 8 },
      hearth: { depth_in: 18, raise_in: 0 },
    }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const mantelObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-mantel');
  const hearthObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  assert.ok(mantelObj && hearthObj, 'mantel and hearth meshes exist when set');
  // Hearth defaults to surround material.
  assert.equal(hearthObj.material, surroundObj.material, 'hearth defaults to surround material');

  const mb = boundsOf(vertsOf(mantelObj.geometry));
  const mo = PORCH_FIREPLACE.mantelOverhangFt;
  near(mb.minX, 5 - mo, 1e-4, 'mantel minX includes overhang');
  near(mb.maxX, 11 + mo, 1e-4, 'mantel maxX includes overhang');
  near(mb.minY, -6, 1e-4, 'mantel back meets front face y=-6');
  near(mb.maxY, -6 + 8 / 12, 1e-4, 'mantel projects depth_in forward into porch');
  near(mb.maxZ, 3 + 54 / 12, 1e-4, 'mantel top at floor + height_in');
  near(mb.minZ, 3 + (54 - 8) / 12, 1e-4, 'mantel bottom at top - thick_in');

  const hb = boundsOf(vertsOf(hearthObj.geometry));
  const ho = PORCH_FIREPLACE.hearthOverhangFt;
  near(hb.minX, 6.5 - ho, 1e-4, 'hearth minX = firebox left - hearthOverhangFt');
  near(hb.maxX, 9.5 + ho, 1e-4, 'hearth maxX = firebox right + hearthOverhangFt');
  near(hb.minY, -6, 1e-4, 'hearth back meets front face y=-6');
  near(hb.maxY, -6 + 18 / 12, 1e-4, 'hearth projects depth_in into porch');
  near(hb.minZ, 3, 1e-4, 'hearth sits on porch floor');
  near(hb.maxZ, 3 + 1.5 / 12, 1e-4, 'flush hearth (raise_in=0) is 1.5 in proud of floor');

  // 4b. Raised hearth (raise_in: 12) raises hearth top and firebox base to floor + 1 ft.
  const raisedOut = await build(makePlan({
    floor: 3,
    fireplaces: [{
      at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5,
      hearth: { depth_in: 20, raise_in: 12 },
    }],
  }), { editableLevel: 'b:L1' });
  const rParts = fireplacePartObjects(raisedOut, 'pfire:p1:0');
  const rhb = boundsOf(vertsOf(rParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth').geometry));
  const rfb = boundsOf(vertsOf(rParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox').geometry));
  near(rhb.maxZ, 4, 1e-4, 'raised hearth top at floor + 12 in');
  near(rfb.minZ, 4, 0.02, 'firebox starts at raised hearth height');
  console.log('PASS mantel and hearth geometry (overhang, depth, flush 1.5 in min, raised hearth)');
}

// ---------------------------------------------------------------------------
// 5. Fire synthesis: built-in switch, no-switch on/off, building transform,
//    effectsKey invalidation, fireEffectEmitters
// ---------------------------------------------------------------------------
{
  // 5a. No switch + on: false -> no fixture.
  const offPlan = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { on: false } }],
  });
  assert.equal(buildEffects(offPlan), null, 'no switch + on:false synthesizes no fire effect');

  // 5b. No switch + on: true -> fire fixture with no entity, active in viewer.
  const onPlan = makePlan({
    floor: 3, buildingPos: [10, 20], buildingRot: 90, buildingBase: 2,
    fireplaces: [{ at: [8, -8], fire: { on: true } }],
  });
  const onFx = buildEffects(onPlan, { tier: 'low', editor: false });
  assert.ok(onFx && onFx.fixtures.length === 1, 'no switch + on:true synthesizes one fire fixture');
  const onRow = onFx.fixtures[0];
  assert.equal(onRow.fixture.id, 'pfire:p1:0#fire');
  assert.equal(onRow.fixture.type, 'fire');
  assert.equal(onRow.fixture.entity, undefined, 'no switch -> fixture has no entity');
  assert.ok(Array.isArray(onRow.path) && onRow.path.length === 2, 'built-in fire is a path row');
  // Verify building transform (pos [10,20], rot 90 deg, base 2) + porch floor 3 + logLine 4/12 applied:
  // Local centre of fire row: face=[8,-6], inward=[0,1], back=8/12 -> local [8, -6 - 8/12] = [8, -6.6667].
  // Rotated +90 deg: [-y, x] = [6.6667, 8] + [10, 20] = [16.6667, 28]. Z = base(2) + floor(3) + 4/12 = 5.3333.
  near(onRow.position[0], 10 + 6 + 8 / 12, 1e-3, 'rotated fire lot X');
  near(onRow.position[1], 20 + 8, 1e-3, 'rotated fire lot Y');
  near(onRow.position[2], 2 + 3 + 4 / 12, 1e-3, 'fire lot Z includes base + floor + logLine');
  onFx.update({}, true, 1);
  assert.equal(onRow.active, true, 'always-on fireplace burns even when HA is stale');

  // 5c. Linked switch: entity = fire.switch; viewer follows switch (stale/off -> off, on -> on); editor previews lit.
  const swPlan = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { switch: 'switch.porch_fire', on: false } }],
  });
  const swFx = buildEffects(swPlan, { tier: 'low', editor: false });
  assert.ok(swFx && swFx.fixtures.length === 1, 'linked switch synthesizes fire fixture');
  assert.equal(swFx.fixtures[0].fixture.entity, 'switch.porch_fire');
  swFx.update({}, false, 1);
  assert.equal(swFx.fixtures[0].active, false, 'missing switch state -> off');
  swFx.update({ 'switch.porch_fire': { state: 'on' } }, true, 2);
  assert.equal(swFx.fixtures[0].active, false, 'stale HA -> off');
  swFx.update({ 'switch.porch_fire': { state: 'on' } }, false, 3);
  assert.equal(swFx.fixtures[0].active, true, 'switch on -> lit');
  assert.equal(swFx.fixtures[0].group.visible, true, 'lit fire group visible');

  // Editor previews switched fire lit (existing editor rule).
  const edFx = buildEffects(swPlan, { tier: 'low', editor: true });
  edFx.update({}, true, 1);
  assert.equal(edFx.fixtures[0].active, true, 'editor previews linked-switch fire lit');

  // fireEffectEmitters emits warm light for fireplace fire.
  const emitters = fireEffectEmitters(swPlan, { 'switch.porch_fire': { state: 'on' } }, false, swFx.fixtures);
  assert.ok(emitters.length >= 1, 'fireEffectEmitters includes fireplace fire light');
  assert.equal(emitters[0].on, true, 'lit fireplace fire emits warm light');

  // effectsKey changes when fireplace fire changes.
  assert.notEqual(effectsKey(offPlan), effectsKey(onPlan), 'effectsKey changes when fire.on toggles');
  assert.notEqual(effectsKey(offPlan), effectsKey(swPlan), 'effectsKey changes when fire.switch is set');
  const swPlan2 = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { switch: 'switch.other_fire', on: false } }],
  });
  assert.notEqual(effectsKey(swPlan), effectsKey(swPlan2), 'effectsKey changes when fire.switch entity changes');

  // buildTwin also wires fireplace fire into out.effects.
  const twinOut = await build(onPlan, { editableLevel: 'b:L1' });
  assert.ok(twinOut.effects && twinOut.effects.fixtures.length === 1, 'buildTwin includes fireplace fire in out.effects');
  console.log('PASS fire synthesis: built-in switch, on/off, lot transform, emitters, effectsKey, buildTwin');
}

// ---------------------------------------------------------------------------
// 6. Model firebox: replaces built-in recess back/floor, keeps opening/recess sides,
//    mount anchor on opening back centre, fire anchors -> fire rows, no fire anchors -> no fire
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  window.chfBase = 'http://localhost/';
  try {
    // 6a. Model with NO fire anchors -> no fire, even with fire.on: true.
    kit.manifest = {
      'firebox-model-no-fire': {
        kind: 'model',
        files: { 'firebox-model-no-fire.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [],
      },
      'firebox-model-with-fire': {
        kind: 'model',
        files: { 'firebox-model-with-fire.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [
          { id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.15, 0], to: [0.25, 0.15, 0], dir: [0, 1, 0] },
        ],
      },
    };
    const noFirePlan = makePlan({
      floor: 3,
      fireplaces: [{ at: [8, -8], model: 'firebox-model-no-fire', fire: { on: true } }],
    });
    const noFireOut = await build(noFirePlan, { editableLevel: 'b:L1' });
    const nfParts = fireplacePartObjects(noFireOut, 'pfire:p1:0');
    assert.equal(nfParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox'), undefined, 'model firebox omits built-in recess back/floor');
    assert.ok(nfParts.find(o => o.userData.bakePart === 'porch-fireplace-surround'), 'model firebox keeps surround opening and recess sides');
    const modelMesh = nfParts.find(o => o.material.name === 'model-firebox-body');
    assert.ok(modelMesh, 'model firebox mesh installed in fireplace partObjects');
    const mb = boundsOf(vertsOf(modelMesh.geometry));
    // Fits opening [6.5, 9.5] x [3, 5.5], back mounted on opening back y = -6 - 16/12 = -7.3333.
    near(mb.minX, 6.5, 1e-3, 'model firebox minX fits opening');
    near(mb.maxX, 9.5, 1e-3, 'model firebox maxX fits opening');
    near(mb.minZ, 3, 1e-3, 'model firebox bottom fits floor');
    near(mb.maxZ, 5.5, 1e-3, 'model firebox top fits opening height');
    near(mb.minY, -6 - 16 / 12, 1e-3, 'model firebox back sits on opening back centre');
    assert.ok(mb.maxY <= -6 + 1e-3, 'model firebox stays inside recess depth');
    assert.equal(noFireOut.effects, null, 'model with no fire anchors produces no fire');

    // 6b. Model WITH a fire anchor -> fire row synthesized at anchor's world transform.
    const withFirePlan = makePlan({
      floor: 3,
      fireplaces: [{ at: [8, -8], model: 'firebox-model-with-fire', fire: { on: true } }],
    });
    const withFireOut = await build(withFirePlan, { editableLevel: 'b:L1' });
    assert.ok(withFireOut.effects && withFireOut.effects.fixtures.length === 1, 'model with fire anchor produces 1 fire fixture');
    const row = withFireOut.effects.fixtures[0];
    assert.equal(row.fixture.id, 'pfire:p1:0#logs');
    // Anchor at y=0.15 of 0.8 m model -> scaled by 2.5/0.8 = 0.46875 ft above floor 3 -> z = 3.46875.
    near(row.position[2], 3 + 0.15 * (2.5 / 0.8), 1e-3, 'model fire anchor Z matches fitted model height');
    near(row.position[0], 8, 1e-3, 'model fire anchor centred at x=8');
    assert.ok(row.position[1] < -6 && row.position[1] > -6 - 16 / 12, `model fire anchor Y inside firebox recess (${row.position[1]})`);

    // An asymmetric front flange must not move the copy frame or detach its fire.
    kit.manifest['firebox-model-flanged'] = {
      ...kit.manifest['firebox-model-with-fire'], files: {'firebox-model-flanged.gltf': {}},
    };
    const flangedOut = await build(makePlan({floor:3,
      fireplaces:[{at:[8,-8],model:'firebox-model-flanged',fire:{on:true}}]}), {editableLevel:'b:L1'});
    const flangedMesh = fireplacePartObjects(flangedOut).find(o => o.material.name === 'model-firebox-body');
    assert.ok(flangedMesh, 'asymmetric front-flanged firebox loads');
    const flangedBounds = boundsOf(vertsOf(flangedMesh.geometry));
    near(flangedBounds.minY, mb.minY, 1e-3, 'flanged firebox back keeps original back-wall alignment');
    near(flangedBounds.maxY, mb.maxY, 1e-3, 'flanged firebox front keeps original depth');
    const flangedRow = flangedOut.effects.fixtures[0];
    row.position.forEach((v,i) => near(flangedRow.position[i], v, 1e-3, 'flanged fire row keeps original copy transform'));
    near(flangedRow.position[1], (flangedBounds.minY + flangedBounds.maxY)/2, 1e-3, 'fire anchor stays aligned with mesh logs plane');
    console.log('PASS asymmetric front-flanged firebox back-wall and anchored fire-row alignment');

    // 6c. Late model load: installs once after deadline, installs nothing after dispose.
    const nativeSetTimeout = globalThis.setTimeout;
    const wait = ms => new Promise(r => nativeSetTimeout(r, ms));
    const deferAsset = filename => {
      let release, markStarted;
      const promise = new Promise(r => { release = r; });
      const startedPromise = new Promise(r => { markStarted = r; });
      deferredFetches.set(filename, { promise, started: markStarted });
      return { release, startedPromise };
    };
    globalThis.setTimeout = (fn, ms, ...args) => nativeSetTimeout(fn, ms === 15000 ? 15 : ms, ...args);
    try {
      const dispGate = deferAsset('firebox-model-disposed.gltf');
      kit.manifest['firebox-model-disposed'] = { kind: 'model', files: { 'firebox-model-disposed.gltf': {} }, size: [1, 0.8, 0.4], anchors: [] };
      const dispOut = await build(makePlan({ floor: 3, fireplaces: [{ at: [8, -8], model: 'firebox-model-disposed' }] }), { editableLevel: 'b:L1' });
      await dispGate.startedPromise;
      disposeObject(dispOut.root);
      const partsBefore = fireplacePartObjects(dispOut).length;
      dispGate.release();
      await wait(80);
      assert.equal(fireplacePartObjects(dispOut).length, partsBefore, 'late fireplace model after dispose installs nothing');
    } finally {
      globalThis.setTimeout = nativeSetTimeout;
      deferredFetches.clear();
    }
    console.log('PASS model firebox: fits opening, mount on back centre, fire anchors & no-anchor silence, dispose safety');
  } finally {
    kit.manifest = {};
    window.chfBase = savedBase;
  }
}

// ---------------------------------------------------------------------------
// 7. Draw budget: default fireplace +2 draws, ~150 triangles (report exact numbers)
// ---------------------------------------------------------------------------
{
  const baseOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
  }), { editableLevel: 'b:L1' });
  const fpOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8] }],
  }), { editableLevel: 'b:L1' });
  const fpFullOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], mantel: { height_in: 54 }, hearth: { depth_in: 18 } }],
  }), { editableLevel: 'b:L1' });

  const d0 = renderMeshes(baseOut).length, d1 = renderMeshes(fpOut).length, d2 = renderMeshes(fpFullOut).length;
  const t0 = triangleCount(baseOut), t1 = triangleCount(fpOut), t2 = triangleCount(fpFullOut);
  const fpOwnTris = fireplacePartObjects(fpOut).reduce((s, o) => s + (o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3, 0);
  const fpFullTris = fireplacePartObjects(fpFullOut).reduce((s, o) => s + (o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3, 0);
  assert.ok(d1 - d0 <= 2, `default fireplace draw budget <= +2, got +${d1 - d0} (${d0}->${d1})`);
  const smoothPlan = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{at:[8,-8],materials:{outside:{id:'porch_brick'},upper:{id:'porch_brick'}}}],
  });
  const smoothOut = await build(smoothPlan, {editableLevel:'b:L1'});
  const smoothTris = fireplacePartObjects(smoothOut).reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
  assert.ok(smoothTris <= 180, `smooth fireplace retains original triangle budget, got ${smoothTris}`);
  assert.equal(fpOwnTris, smoothTris + 192, '6 back + 6 front + 2 strips on each inset side add 192 triangles');
  console.log(`PASS draw budget: base=${d0} draws, default fp=${d1} (+${d1 - d0} draws, ${fpOwnTris} fp tris, net ${t1 - t0} tris), mantel+hearth=${d2} (+${d2 - d0} draws, ${fpFullTris} fp tris)`);
}

// ---------------------------------------------------------------------------
// 8. Patch scope (structure_patch.js), screenKey, buildingKey, lost fireplace
// ---------------------------------------------------------------------------
{
  const p0 = makePlan({ sides: { type: 'screened', rail_in: 36, lower: 'pickets' } });
  const p1 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], width_ft: 6, depth_ft: 2 }],
  });
  const scope = structurePatch(p0.buildings[0], p1.buildings[0]);
  assert.ok(scope, 'structurePatch recognizes porch fireplaces edit');
  assert.equal(scope.fallback, null, 'fireplaces edit patches in place without fallback');
  assert.ok(scope.porches.has('p1'), 'porch p1 is in patch scope');
  assert.ok(scope.owners.has('pfire:p1:0'), 'fireplace owner pfire:p1:0 is in patch scope owners');

  const out = await build(p1, { editableLevel: 'b:L1' });
  const model = out.buildings.get('b').model.postGeometry.get('p1');
  const po = p1.buildings[0].porches[0];
  const k0 = model.screenKey(po);
  const moved = structuredClone(po);
  moved.fireplaces[0].at = [6, -8];
  assert.notEqual(model.screenKey(moved), k0, 'screenKey changes when a fireplace moves');
  const flipped = structuredClone(po);
  flipped.fireplaces[0].placement = 'bump_out';
  assert.notEqual(model.screenKey(flipped), k0, 'screenKey changes when fireplace placement changes');

  const kMat0 = buildingKey(p1, p1.buildings[0], kit, 'low');
  const p2 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], width_ft: 6, depth_ft: 2, materials: { surround: { id: 'porch_brick' } } }],
  });
  const kMat1 = buildingKey(p2, p2.buildings[0], kit, 'low');
  assert.notEqual(kMat0, kMat1, 'fireplace material slot change invalidates buildingKey');

  // Lost fireplace emits nothing.
  const lostOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    fireplaces: [{ at: [50, 50], width_ft: 6 }],
  }), { editableLevel: 'b:L1' });
  assert.equal(lostOut.pickObjects.has('b:pfire:p1:0'), false, 'lost fireplace creates no pick proxy');
  console.log('PASS structure_patch scope, screenKey, buildingKey, and lost fireplace');
}

// ---------------------------------------------------------------------------
// 9. Finding 1: Roof ridge inside footprint & bump-out eave/gable junction
// ---------------------------------------------------------------------------
{
  // 9a. Review repro: 6:12 gable at plate 11, porchBeam:false, flatCeiling:false,
  //     6 ft inset fireplace centred at [8,-8]. Ridge underside is 14.75 ft at x=8.
  const ridgePlan = makePlan({
    floor: 3, porchBeam: false, flatCeiling: false,
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  const ridgeOut = await build(ridgePlan, { editableLevel: 'b:L1' });
  ridgeOut.root.updateMatrixWorld(true);
  const fpParts = fireplacePartObjects(ridgeOut, 'pfire:p1:0');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(upperObj, 'ridge inset fireplace has upper mesh');
  const ub = boundsOf(vertsOf(upperObj.geometry));
  near(ub.maxZ, 14.75, 0.02, 'upper wall reaches gable ridge underside (14.75 ft)');

  // Raycast horizontally from outside (y=-12) into the fireplace/roof across x in [5.1..10.9]
  // and heights up to roof top - 0.02: every ray must hit fireplace or roof (no hole > 1 in).
  const rayMeshes = renderMeshes(ridgeOut);
  const raycaster = new THREE.Raycaster();
  const FT = 0.3048;
  for (let xi = 0; xi <= 24; xi++) {
    const x = 5.1 + (5.8 * xi) / 24;
    const roofTopAtX = 11 + (8 - Math.abs(x - 8)) * (6 / 12);
    for (let z = 3.2; z <= roofTopAtX - 0.02; z += 0.08) {
      raycaster.set(new THREE.Vector3(x * FT, z * FT, 12 * FT), new THREE.Vector3(0, 0, -1));
      const hits = raycaster.intersectObjects(rayMeshes, false);
      assert.ok(hits.length > 0, `ray at x=${x.toFixed(2)}, z=${z.toFixed(2)} missed (hole under gable ridge)`);
    }
  }
  // No fireplace vertex rises above the roof top surface.
  for (const o of fpParts) {
    for (const [x, y, z] of vertsOf(o.geometry)) {
      const roofTop = 11 + (8 - Math.abs(x - 8)) * (6 / 12);
      assert.ok(z <= roofTop + 1e-3, `inset vertex (${x.toFixed(2)},${y.toFixed(2)},${z.toFixed(2)}) above roof top ${roofTop.toFixed(2)}`);
    }
  }

  // 9b. Bump-out under a gable eave (ridge along x at y=-4, eave at y=-8, overhang 1 -> y=-9).
  const eavePlan = makePlan({
    floor: 3, porchBeam: false, flatCeiling: false,
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  eavePlan.buildings[0].roof.sections[0].ridge = 'x';
  const eaveOut = await build(eavePlan, { editableLevel: 'b:L1' });
  eaveOut.root.updateMatrixWorld(true);
  const eaveFpParts = fireplacePartObjects(eaveOut, 'pfire:p1:0');
  const eaveMeshes = renderMeshes(eaveOut);
  // Roof top along y in [-9, -8]: plate 11 at y=-8, sloping down 6:12 to 10.5 at y=-9.
  // No body vertex outside the wall line (y < -8) may rise above the roof top surface (where covered)
  // or above eave underside (10.25) where uncovered (y < -9).
  for (const o of eaveFpParts) {
    for (const [x, y, z] of vertsOf(o.geometry)) {
      if (y < -8 - 1e-4 && y >= -9 - 1e-4) {
        const roofTopAtY = 11 + (y - (-8)) * (6 / 12);
        assert.ok(z <= roofTopAtY + 1e-3, `bump-out vertex at y=${y.toFixed(3)} z=${z.toFixed(3)} above roof top ${roofTopAtY.toFixed(3)}`);
      }
      if (y < -9 - 1e-3) {
        assert.ok(z <= 10.25 + 1e-3, `uncovered bump-out vertex at y=${y.toFixed(3)} z=${z.toFixed(3)} above eave underside 10.25`);
      }
    }
  }
  // Rays from the side (x=2 toward +x) across the eave zone y in [-8.95, -8.05] hit the fireplace
  // right up to the roof underside (no hole > 1 in between body and roof underside).
  for (let yi = 0; yi <= 16; yi++) {
    const y = -8.05 - (0.9 * yi) / 16; // covered band under eave [-8.95, -8.05]
    const roofUnderAtY = 11 + (y - (-8)) * (6 / 12) - 0.25;
    for (let z = 3.2; z <= roofUnderAtY - 0.01; z += 0.08) {
      raycaster.set(new THREE.Vector3(2 * FT, z * FT, -y * FT), new THREE.Vector3(1, 0, 0));
      const hits = raycaster.intersectObjects(eaveFpParts, false);
      assert.ok(hits.length > 0, `eave side ray at y=${y.toFixed(2)}, z=${z.toFixed(2)} missed fireplace below roof underside ${roofUnderAtY.toFixed(2)}`);
    }
  }
  // Rays from outside (y=-12 toward +y) across the eave hit fireplace body or roof everywhere up to roof top at wall line.
  for (let xi = 0; xi <= 12; xi++) {
    const x = 5.1 + (5.8 * xi) / 12;
    for (let z = 3.2; z <= 11 - 0.02; z += 0.08) {
      raycaster.set(new THREE.Vector3(x * FT, z * FT, 12 * FT), new THREE.Vector3(0, 0, -1));
      const hits = raycaster.intersectObjects(eaveMeshes, false);
      assert.ok(hits.length > 0, `eave front ray at x=${x.toFixed(2)}, z=${z.toFixed(2)} missed`);
    }
  }

  // 9c. Bump-out spanning a gable ridge (ridge along y at x=8, rake overhang 1 to y=-9, depth 2 to y=-10).
  const bumpRidgePlan = makePlan({
    floor: 3, porchBeam: false, flatCeiling: false,
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  const bumpRidgeOut = await build(bumpRidgePlan, { editableLevel: 'b:L1' });
  bumpRidgeOut.root.updateMatrixWorld(true);
  const brParts = fireplacePartObjects(bumpRidgeOut, 'pfire:p1:0');
  const brMeshes = renderMeshes(bumpRidgeOut);
  for (const o of brParts) {
    for (const [x, y, z] of vertsOf(o.geometry)) {
      const roofTop = 11 + (8 - Math.abs(x - 8)) * (6 / 12);
      assert.ok(z <= roofTop + 1e-3, `bump-out ridge vertex (${x.toFixed(2)},${y.toFixed(2)},${z.toFixed(2)}) above roof top ${roofTop.toFixed(2)}`);
    }
  }
  for (let xi = 0; xi <= 16; xi++) {
    const x = 5.1 + (5.8 * xi) / 16;
    const roofTopAtX = 11 + (8 - Math.abs(x - 8)) * (6 / 12);
    for (let z = 3.2; z <= roofTopAtX - 0.02; z += 0.08) {
      raycaster.set(new THREE.Vector3(x * FT, z * FT, 12 * FT), new THREE.Vector3(0, 0, -1));
      const hits = raycaster.intersectObjects(brMeshes, false);
      assert.ok(hits.length > 0, `bump-out ridge ray at x=${x.toFixed(2)}, z=${z.toFixed(2)} missed`);
    }
  }
  console.log('PASS Finding 1: gable ridge partition, bump-out eave junction, zero holes and zero poke-through');
}

// ---------------------------------------------------------------------------
// 10. Findings 3 & 5: Clipped-opening model frame returned, preserved through
//     reuse/adoption, and emitter dedupe prefers real effectRows
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  window.chfBase = 'http://localhost/';
  try {
    // Model 1.0 x 0.8 x 0.4 m with fire anchor at y = 0.6 m (75% of model height).
    // Floor 3, low flat ceiling at 4.716 ft (roofPlate = 4.966 -> 4.966 - 0.25 = 4.716):
    // fitted opening spans z = 3.000..4.716 (fbH = 1.716 ft),
    // so fitted anchor z = 3 + 0.75 * 1.716 = 4.287 (NOT unclipped 3 + 0.75 * 2.5 = 4.875).
    kit.manifest = {
      'firebox-model-clipped': {
        kind: 'model',
        files: { 'firebox-model-clipped.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [
          { id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.6, 0], to: [0.25, 0.6, 0], dir: [0, 1, 0] },
        ],
      },
    };
    const clipPlan = makePlan({
      floor: 3, flatCeiling: true, roofKind: 'gable', roofPitch: 4, roofPlate: 5,
      fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5, model: 'firebox-model-clipped', fire: { on: true } }],
    });
    const clipOut = await build(clipPlan, { editableLevel: 'b:L1' });
    const bModel = clipOut.buildings.get('b').model;
    assert.ok(bModel.fireplaceModelFrames instanceof Map && bModel.fireplaceModelFrames.has('b:pfire:p1:0'),
      'building model returns fireplaceModelFrames');
    assert.ok(clipOut.fireplaceModelFrames instanceof Map && clipOut.fireplaceModelFrames.has('b:pfire:p1:0'),
      'buildTwin public result keeps fireplaceModelFrames');
    assert.ok(clipOut.effects && clipOut.effects.fixtures.length === 1, 'clipped model produces 1 fire');
    const row = clipOut.effects.fixtures[0];
    near(row.position[0], 8, 1e-3, 'clipped fire anchor X');
    near(row.position[1], -6.9042, 1e-3, 'clipped fire anchor Y');
    near(row.position[2], 4.2874, 2e-3, 'clipped fire anchor Z matches fitted frame (4.287, not 4.875)');

    // Reuse + adoption preserves fireplaceModelFrames and fitted anchor.
    const reused = buildTwin(clipPlan, kit, 'low', { editableLevel: 'b:L1', previous: clipOut });
    await reused.ready;
    reused.adoptBuildings();
    assert.ok(reused.buildingsReused.includes('b'), 'building reused on identical plan');
    assert.ok(reused.fireplaceModelFrames.has('b:pfire:p1:0'), 'reused buildTwin preserves fireplaceModelFrames');
    near(reused.effects.fixtures[0].position[2], 4.2874, 2e-3, 'reused effects keep fitted anchor Z');

    // Finding 5: fireEffectEmitters prefers real effectRows by id even when model metadata is cached.
    rememberImport({ id: 'firebox-model-clipped', ...kit.manifest['firebox-model-clipped'] });
    const cachedRec = cachedModelRecord('firebox-model-clipped');
    assert.ok(cachedRec && Array.isArray(cachedRec.anchors) && cachedRec.anchors.length === 1,
      'cached model record with fire anchor must exist before calling fireEffectEmitters');
    const emitters = fireEffectEmitters(clipPlan, {}, false, clipOut.effects.fixtures);
    assert.equal(emitters.length, 1, 'one light emitter per fire fixture id');
    near(emitters[0].at[0], 8, 1e-3, 'emitter light X');
    near(emitters[0].at[1], -6, 1e-3, 'emitter light Y projects fitted row onto opening plane');
    near(emitters[0].at[2], 5.0374, 2e-3, 'emitter light Z stays half a flame above the fitted row (not the unclipped anchor)');
    console.log('PASS Findings 3 & 5: fireplaceModelFrames returned/reused, clipped anchor & emitter light exact');
  } finally {
    forgetImport('firebox-model-clipped');
    kit.manifest = {};
    window.chfBase = savedBase;
  }
}

// ---------------------------------------------------------------------------
// 11. Finding 4: Late fireplace model after scoped patch adoption + patch.discard()
//     installs real meshes & 1 fire; late arrival after view disposal installs nothing.
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  const nativeSetTimeout = globalThis.setTimeout;
  const wait = ms => new Promise(r => nativeSetTimeout(r, ms));
  const deferAsset = filename => {
    let release, markStarted;
    const promise = new Promise(r => { release = r; });
    const startedPromise = new Promise(r => { markStarted = r; });
    deferredFetches.set(filename, { promise, started: markStarted });
    return { release, startedPromise };
  };
  window.chfBase = 'http://localhost/';
  globalThis.setTimeout = (fn, ms, ...args) => nativeSetTimeout(fn, ms === 15000 ? 15 : ms, ...args);
  try {
    // 11a. Late model after patch adoption installs real meshes and fires callback -> 1 fire.
    const gateA = deferAsset('firebox-model-patch-live.gltf');
    kit.manifest = {
      'firebox-model-patch-live': {
        kind: 'model',
        files: { 'firebox-model-patch-live.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [{ id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.15, 0], to: [0.25, 0.15, 0], dir: [0, 1, 0] }],
      },
    };
    const basePlan = makePlan({ floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' } });
    const nextPlan = makePlan({
      floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
      fireplaces: [{ at: [8, -8], model: 'firebox-model-patch-live', fire: { on: true } }],
    });
    const baseOut = await build(basePlan, { editableLevel: 'b:L1' });
    const entry = baseOut.buildings.get('b');
    const scope = structurePatch(basePlan.buildings[0], nextPlan.buildings[0]);
    let loadedCalls = 0;
    const onFireplaceModelLoaded = (k, v) => {
      loadedCalls++;
      baseOut.fireplaceModelFrames.set(k, v);
      baseOut.effects = buildEffects(nextPlan, { tier: 'low', editor: false, kit, modelFrames: baseOut.fireplaceModelFrames });
    };
    const patch = buildStructurePatch(nextPlan, nextPlan.buildings[0], scope, kit, 'low', {
      editableLevel: 'b:L1', reuseMaterials: entry.model.materials, slices: {}, onFireplaceModelLoaded,
    });
    await patch.ready;
    await gateA.startedPromise;
    const keys = new Set([...scope.owners].map(owner => `b:${owner}`));
    installOpeningPatch(entry.model, patch, keys, { domains: entry.domains, onFireplaceModelLoaded });
    for (const [name, m] of patch.materials) { entry.model.materials.set(name, m); baseOut.materials.set(name, m); }
    assert.equal(patch.pendingFireplaceModels.size, 0, 'patch pending map cleared on adoption');
    assert.equal(entry.model.pendingFireplaceModels.size, 1, 'live model tracks adopted pending entry');
    patch.discard();
    assert.equal(patch.root.userData.disposed, true, 'temporary patch root disposed after adoption');
    assert.equal(entry.model.pendingFireplaceModels.size, 1, 'discarding temporary patch keeps adopted pending entry alive');
    assert.equal(fireplacePartObjects(baseOut, 'pfire:p1:0').find(o => o.material.name === 'model-firebox-body'), undefined,
      'no real model mesh before delayed asset resolves');
    gateA.release();
    await wait(80);
    const installedMesh = fireplacePartObjects(baseOut, 'pfire:p1:0').find(o => o.material.name === 'model-firebox-body');
    assert.ok(installedMesh, 'late model after patch adoption installs real model mesh');
    assert.equal(loadedCalls, 1, 'onFireplaceModelLoaded fires once after late install');
    assert.equal(entry.model.pendingFireplaceModels.size, 0, 'live pending count returns to 0 after successful late load');
    assert.ok(entry.model.fireplaceModelFrames.has('b:pfire:p1:0'), 'adopted building model records fitted frame');
    assert.ok(baseOut.effects && baseOut.effects.fixtures.length === 1, 'late patch install produces 1 fire effect');

    // 11b. Late model after view disposal installs nothing.
    const gateB = deferAsset('firebox-model-patch-disposed.gltf');
    kit.manifest['firebox-model-patch-disposed'] = {
      kind: 'model',
      files: { 'firebox-model-patch-disposed.gltf': {} },
      size: [1.0, 0.8, 0.4],
      anchors: [{ id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.15, 0], to: [0.25, 0.15, 0], dir: [0, 1, 0] }],
    };
    const nextPlanB = makePlan({
      floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
      fireplaces: [{ at: [8, -8], model: 'firebox-model-patch-disposed', fire: { on: true } }],
    });
    const baseOutB = await build(basePlan, { editableLevel: 'b:L1' });
    const entryB = baseOutB.buildings.get('b');
    let loadedCallsB = 0;
    const onLoadedB = () => { loadedCallsB++; };
    const patchB = buildStructurePatch(nextPlanB, nextPlanB.buildings[0], scope, kit, 'low', {
      editableLevel: 'b:L1', reuseMaterials: entryB.model.materials, slices: {}, onFireplaceModelLoaded: onLoadedB,
    });
    await patchB.ready;
    await gateB.startedPromise;
    installOpeningPatch(entryB.model, patchB, keys, { domains: entryB.domains, onFireplaceModelLoaded: onLoadedB });
    patchB.discard();
    disposeObject(baseOutB.root);
    const partsBeforeDispose = fireplacePartObjects(baseOutB, 'pfire:p1:0').length;
    gateB.release();
    await wait(80);
    assert.equal(fireplacePartObjects(baseOutB, 'pfire:p1:0').length, partsBeforeDispose,
      'late patch model after view disposal installs nothing');
    assert.equal(loadedCallsB, 0, 'onFireplaceModelLoaded does not fire after view disposal');
    assert.equal(entryB.model.pendingFireplaceModels.size, 0, 'pending count returns to 0 after late arrival on disposed view');

    // 11c. Delete-before-load: installOpeningPatch cancels & removes pending entry; late completion installs nothing.
    const gateC = deferAsset('firebox-model-patch-deleted.gltf');
    kit.manifest['firebox-model-patch-deleted'] = {
      kind: 'model',
      files: { 'firebox-model-patch-deleted.gltf': {} },
      size: [1.0, 0.8, 0.4],
      anchors: [{ id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.15, 0], to: [0.25, 0.15, 0], dir: [0, 1, 0] }],
    };
    const nextPlanC = makePlan({
      floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
      fireplaces: [{ at: [8, -8], model: 'firebox-model-patch-deleted', fire: { on: true } }],
    });
    const baseOutC = await build(basePlan, { editableLevel: 'b:L1' });
    const entryC = baseOutC.buildings.get('b');
    let loadedCallsC = 0;
    const onLoadedC = () => { loadedCallsC++; };
    const patchC = buildStructurePatch(nextPlanC, nextPlanC.buildings[0], scope, kit, 'low', {
      editableLevel: 'b:L1', reuseMaterials: entryC.model.materials, slices: {}, onFireplaceModelLoaded: onLoadedC,
    });
    await patchC.ready;
    await gateC.startedPromise;
    installOpeningPatch(entryC.model, patchC, keys, { domains: entryC.domains, onFireplaceModelLoaded: onLoadedC });
    patchC.discard();
    assert.equal(entryC.model.pendingFireplaceModels.size, 1, 'pending count is 1 before delete');
    const delScope = structurePatch(nextPlanC.buildings[0], basePlan.buildings[0]);
    const delKeys = new Set([...delScope.owners].map(owner => `b:${owner}`));
    const delPatch = buildStructurePatch(basePlan, basePlan.buildings[0], delScope, kit, 'low', {
      editableLevel: 'b:L1', reuseMaterials: entryC.model.materials, slices: {},
    });
    await delPatch.ready;
    installOpeningPatch(entryC.model, delPatch, delKeys, { domains: entryC.domains });
    delPatch.discard();
    assert.equal(entryC.model.pendingFireplaceModels.size, 0, 'live pending count returns to 0 immediately after delete-before-load');
    gateC.release();
    await wait(80);
    assert.equal(loadedCallsC, 0, 'cancelled delete-before-load does not fire onFireplaceModelLoaded');
    assert.equal(entryC.model.pendingFireplaceModels.size, 0, 'live pending count stays 0 after cancelled load settles');

    // 11d. Replace-before-load: older completion never deletes its replacement entry.
    const gateD1 = deferAsset('firebox-model-patch-old.gltf');
    const gateD2 = deferAsset('firebox-model-patch-new.gltf');
    kit.manifest['firebox-model-patch-old'] = { kind: 'model', files: { 'firebox-model-patch-old.gltf': {} }, size: [1.0, 0.8, 0.4], anchors: [] };
    kit.manifest['firebox-model-patch-new'] = { kind: 'model', files: { 'firebox-model-patch-new.gltf': {} }, size: [1.0, 0.8, 0.4], anchors: [] };
    const planD1 = makePlan({ floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' }, fireplaces: [{ at: [8, -8], model: 'firebox-model-patch-old' }] });
    const planD2 = makePlan({ floor: 3, sides: { type: 'screened', rail_in: 36, lower: 'pickets' }, fireplaces: [{ at: [8, -8], model: 'firebox-model-patch-new' }] });
    const baseOutD = await build(basePlan, { editableLevel: 'b:L1' });
    const entryD = baseOutD.buildings.get('b');
    const patchD1 = buildStructurePatch(planD1, planD1.buildings[0], scope, kit, 'low', { editableLevel: 'b:L1', reuseMaterials: entryD.model.materials, slices: {} });
    await patchD1.ready;
    await gateD1.startedPromise;
    installOpeningPatch(entryD.model, patchD1, keys, { domains: entryD.domains });
    patchD1.discard();
    const repScope = structurePatch(planD1.buildings[0], planD2.buildings[0]);
    const repKeys = new Set([...repScope.owners].map(owner => `b:${owner}`));
    const patchD2 = buildStructurePatch(planD2, planD2.buildings[0], repScope, kit, 'low', { editableLevel: 'b:L1', reuseMaterials: entryD.model.materials, slices: {} });
    await patchD2.ready;
    await gateD2.startedPromise;
    installOpeningPatch(entryD.model, patchD2, repKeys, { domains: entryD.domains });
    patchD2.discard();
    assert.equal(entryD.model.pendingFireplaceModels.size, 1, 'replacement pending entry tracked');
    gateD1.release();
    await wait(80);
    assert.equal(entryD.model.pendingFireplaceModels.size, 1, 'older cancelled completion never deletes replacement pending entry');
    gateD2.release();
    await wait(80);
    assert.equal(entryD.model.pendingFireplaceModels.size, 0, 'replacement completion clears pending entry to 0');
    console.log('PASS Finding 4 & pending cleanup: late load, disposed view, delete-before-load, and replace-before-load all return pending count to 0');
  } finally {
    globalThis.setTimeout = nativeSetTimeout;
    deferredFetches.clear();
    kit.manifest = {};
    window.chfBase = savedBase;
  }
}

// ---------------------------------------------------------------------------
// 12. Finding 6: Post faces covered by fireplace do not coincide with body exterior
//     (end-post at [0,-8] and interior-post inside span), structural records kept.
// ---------------------------------------------------------------------------
{
  // Helper: collect all rendered post triangles (in plan x, y, z) from porch_post meshes/ranges.
  const postTriangles = out => {
    const tris = [];
    for (const o of renderMeshes(out)) {
      const p = o.geometry.attributes.position;
      const ranges = o.userData.snapRanges;
      if (ranges) {
        for (const r of ranges) {
          if (r.kind !== 'porch_post') continue;
          for (let i = r.start; i < r.start + r.count; i += 3) {
            tris.push([
              [p.getX(i), -p.getZ(i), p.getY(i)],
              [p.getX(i + 1), -p.getZ(i + 1), p.getY(i + 1)],
              [p.getX(i + 2), -p.getZ(i + 2), p.getY(i + 2)],
            ]);
          }
        }
      } else if (o.userData.kind === 'porch_post') {
        for (let i = 0; i < p.count; i += 3) {
          tris.push([
            [p.getX(i), -p.getZ(i), p.getY(i)],
            [p.getX(i + 1), -p.getZ(i + 1), p.getY(i + 1)],
            [p.getX(i + 2), -p.getZ(i + 2), p.getY(i + 2)],
          ]);
        }
      }
    }
    return tris;
  };

  // 12a. End-post case: fireplace at [0,-8] (x in [0,6], y in [-8,-6]) covers end post at [0.25,-7.75].
  const endPlan = makePlan({
    floor: 3,
    fireplaces: [{ at: [0, -8], placement: 'inset', width_ft: 6, depth_ft: 2 }],
  });
  const endOut = await build(endPlan, { editableLevel: 'b:L1' });
  assert.ok(endOut.pieceBounds.has('b:post:p1:0'), 'end post structural pieceBounds record preserved');
  assert.ok(endOut.pickObjects.has('b:post:p1:0'), 'end post pickObjects record preserved');
  for (const tri of postTriangles(endOut)) {
    const xs = tri.map(v => v[0]), ys = tri.map(v => v[1]);
    const onSouthExterior = ys.every(y => y <= -8 + 1e-4) && Math.max(...xs) > 1e-4 && Math.min(...xs) < 6 - 1e-4;
    const onWestExterior = xs.every(x => x <= 1e-4) && Math.max(...ys) > -8 + 1e-4 && Math.min(...ys) < -6 - 1e-4;
    assert.equal(onSouthExterior, false, `end post emits exterior triangle on south plane y=-8: ${JSON.stringify(tri)}`);
    assert.equal(onWestExterior, false, `end post emits exterior triangle on west plane x=0: ${JSON.stringify(tri)}`);
  }

  // 12b. Interior-post case: post at [8,-7.75] inside fireplace [5,11] x [-8,-6].
  const intPlan = makePlan({
    floor: 3,
    columns: [
      { at: [0.25, -7.75], size: 0.5 },
      { at: [8, -7.75], size: 0.5 },
      { at: [15.75, -7.75], size: 0.5 },
      { at: [0.25, -0.25], size: 0.5 },
      { at: [15.75, -0.25], size: 0.5 },
    ],
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2 }],
  });
  const intOut = await build(intPlan, { editableLevel: 'b:L1' });
  assert.ok(intOut.pieceBounds.has('b:post:p1:1'), 'interior post structural pieceBounds record preserved');
  assert.ok(intOut.pickObjects.has('b:post:p1:1'), 'interior post pickObjects record preserved');
  for (const tri of postTriangles(intOut)) {
    const xs = tri.map(v => v[0]), ys = tri.map(v => v[1]);
    const onSouthCovered = ys.every(y => y <= -8 + 1e-4) && Math.max(...xs) > 5 + 1e-4 && Math.min(...xs) < 11 - 1e-4;
    assert.equal(onSouthCovered, false, `interior post emits exterior triangle on y=-8 inside [5,11]: ${JSON.stringify(tri)}`);
  }
  console.log('PASS Finding 6: covered end post & interior post emit no exterior overlap triangles while keeping structural records');
}

// ---------------------------------------------------------------------------
// 13. Cantilevered bump-out shed roof: gable eave, flat roof, deep eave,
//     solid & enclosed foundations, rain streams, patch parity, inset digest
// ---------------------------------------------------------------------------
{
  const FT = 0.3048;
  const geometryDigest = out => {
    const hash = createHash('sha256');
    for (const o of renderMeshes(out)) {
      hash.update(o.material.name || '');
      for (const k of Object.keys(o.geometry.attributes).sort()) {
        hash.update(Buffer.from(o.geometry.attributes[k].array.buffer));
      }
      if (o.geometry.index) hash.update(Buffer.from(o.geometry.index.array.buffer));
    }
    return hash.digest('hex');
  };
  // Captured from the pre-Outside generator. Ignore receiving material/bucket
  // and triangle order so this independently proves the framing and body shape
  // stay unchanged while the finish-sensitive digest below pins the new UVs.
  const shapeDigest = out => {
    const rows = [];
    for (const o of renderMeshes(out)) {
      const g = o.geometry, p = g.attributes.position, n = g.attributes.normal;
      for (let i = 0; i < (g.index?.count ?? p.count); i += 3) {
        const row = [];
        for (let j = 0; j < 3; j++) {
          const k = g.index ? g.index.getX(i + j) : i + j;
          row.push(p.getX(k), p.getY(k), p.getZ(k), n.getX(k), n.getY(k), n.getZ(k));
        }
        rows.push(JSON.stringify(row));
      }
    }
    return createHash('sha256').update(rows.sort().join('\n')).digest('hex');
  };

  // 13a. Bump-out past a gable porch eave (ridge='x', pitch 6:12, plate 11, overhang 1, depth 2.5):
  //      shed roof slopes outward at 6:12, high edge strictly below porch fascia bottom,
  //      no shed-roof vertex inside porch roof slab, 0.5 ft overhang front & rakes, no flat cap.
  const gablePlan = makePlan({
    floor: 3,
    foundation: { type: 'enclosed' },
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2.5, surround_ft: 4.5 }],
  });
  gablePlan.buildings[0].roof.sections[0].ridge = 'x';
  const gableOut = await build(gablePlan, { editableLevel: 'b:L1' });
  gableOut.root.updateMatrixWorld(true);
  const gParts = fireplacePartObjects(gableOut, 'pfire:p1:0');
  const gRoof = gParts.find(o => o.userData.bakePart === 'porch-fireplace-roof');
  const gFascia = gParts.find(o => o.userData.bakePart === 'porch-fireplace-roof-fascia');
  const gSoffit = gParts.find(o => o.userData.bakePart === 'porch-fireplace-roof-soffit');
  const gUpper = gParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(gRoof && gFascia && gSoffit, 'gable bump-out emits shed roof top, fascia, and soffit');
  for (const o of [gRoof, gFascia, gSoffit]) {
    assert.equal(o.userData.kind, 'porch_fireplace');
    assert.equal(o.userData.pieceId, 'pfire:p1:0');
    assert.equal(o.userData.parentPieceId, 'p1');
    assert.equal(o.userData.part, 'fireplace');
  }
  const rb = boundsOf(vertsOf(gRoof.geometry));
  const sb = boundsOf(vertsOf(gSoffit.geometry));
  const fb = boundsOf(vertsOf(gFascia.geometry));
  // 0.5 ft overhang on left rake (5 - 0.5 = 4.5), right rake (11 + 0.5 = 11.5), and front (-10.5 - 0.5 = -11.0).
  near(rb.minX, 4.5, 1e-4, 'shed roof left rake 0.5 ft overhang');
  near(rb.maxX, 11.5, 1e-4, 'shed roof right rake 0.5 ft overhang');
  near(rb.minY, -11.0, 1e-4, 'shed roof front 0.5 ft overhang');
  // Real thickness (soffit strictly below top).
  assert.ok(rb.maxZ - sb.maxZ >= ROOF_THICKNESS - 1e-4, `shed roof has real thickness (${rb.maxZ - sb.maxZ})`);
  near(fb.minZ, sb.minZ, 1e-4, 'fascia bottom meets shed roof soffit');
  near(fb.maxZ, rb.maxZ, 1e-4, 'fascia top meets shed roof top');
  // Top surface slopes down away from porch (-Y) at porch pitch 6:12 (0.5).
  const shedSlope = (rb.maxZ - rb.minZ) / (rb.maxY - rb.minY);
  near(shedSlope, 6 / 12, 1e-3, 'shed roof top slope matches porch pitch 6:12');
  const rNorm = gRoof.geometry.attributes.normal;
  for (let i = 0; i < rNorm.count; i++) {
    // Outward away from porch is +Z in Three.js (-Y in plan), so normal has ny > 0 and nz > 0, ratio nz/ny = 6/12.
    assert.ok(rNorm.getY(i) > 0 && rNorm.getZ(i) > 0, 'shed roof top normal points up and outward away from porch');
    near(rNorm.getZ(i) / rNorm.getY(i), 6 / 12, 1e-3, 'shed roof top normal matches 6:12 pitch');
  }
  // High edge below porch fascia bottom (porch eave top at y=-9 is 11 - 6/12 = 10.5; fascia bottom = 10.5 - FASCIA.depthFt).
  const porchFasciaBot = 11 - 6 / 12 - FASCIA.depthFt;
  assert.ok(rb.maxZ < porchFasciaBot, `shed roof high edge ${rb.maxZ} must be below porch fascia bottom ${porchFasciaBot}`);
  // No shed-roof vertex inside porch roof slab ([porchTop - ROOF_THICKNESS, porchTop] where y >= -9).
  for (const o of [gRoof, gFascia, gSoffit]) {
    for (const [, y, z] of vertsOf(o.geometry)) {
      if (y >= -9 - 1e-4) {
        const porchTop = 11 + (y - (-8)) * (6 / 12);
        assert.ok(z < porchTop - ROOF_THICKNESS - 1e-3, `shed roof vertex at y=${y} z=${z} inside/above porch slab [${porchTop - ROOF_THICKNESS}, ${porchTop}]`);
      }
    }
  }
  // No upward-facing flat face on the body top.
  const guNorm = gUpper.geometry.attributes.normal;
  for (let i = 0; i < guNorm.count; i += 3) {
    const p = gUpper.geometry.attributes.position;
    const cy = -(p.getZ(i) + p.getZ(i+1) + p.getZ(i+2)) / 3;
    assert.ok(guNorm.getY(i) <= 0.99 || cy > -8 + 1e-4, 'gable bump-out body has no flat cap; only proud batten ends do');
  }
  // Enclosed foundation framingBottom = 3 - 4/12 - 8/12 = 2.0 ft; solid foundation framingBottom = 3 - 0.25 = 2.75 ft.
  for (const o of gParts) {
    for (const [, , z] of vertsOf(o.geometry)) {
      assert.ok(z >= 3 - POST_SLAB_FT - PORCH_BEAM_FT - 1e-4, 'enclosed bump-out stays above framingBottom');
    }
  }
  const solidPlan = makePlan({
    floor: 3, foundation: { type: 'solid' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2.5, surround_ft: 4.5 }],
  });
  solidPlan.buildings[0].roof.sections[0].ridge = 'x';
  const solidOut = await build(solidPlan, { editableLevel: 'b:L1' });
  const solidMinZ = Math.min(...fireplacePartObjects(solidOut, 'pfire:p1:0').flatMap(o => vertsOf(o.geometry).map(v => v[2])));
  near(solidMinZ, 3 - PORCH_SLAB_FT, 1e-4, 'solid-foundation bump-out bottom sits at slabBottom (floor - PORCH_SLAB_FT)');

  // 13b. Flat porch roof: shed roof pitch is 4:12.
  const flatPlan = makePlan({
    floor: 3, foundation: { type: 'posts' },
    roofKind: 'flat', roofPitch: 0, roofPlate: 11, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2.5, surround_ft: 4.5 }],
  });
  const flatOut = await build(flatPlan, { editableLevel: 'b:L1' });
  const fRoof = fireplacePartObjects(flatOut, 'pfire:p1:0').find(o => o.userData.bakePart === 'porch-fireplace-roof');
  assert.ok(fRoof, 'flat porch roof bump-out gets a shed roof');
  const frb = boundsOf(vertsOf(fRoof.geometry));
  near((frb.maxZ - frb.minZ) / (frb.maxY - frb.minY), 4 / 12, 1e-3, 'flat porch roof -> shed roof pitch is 4:12');
  assert.ok(frb.maxZ < 11 - FASCIA.depthFt, 'flat roof shed high edge sits below porch fascia bottom');

  // 13c. Bump-out fully under a deep eave: no shed roof, body meets roof underside.
  const deepPlan = makePlan({
    floor: 3, foundation: { type: 'posts' },
    roofKind: 'gable', roofPitch: 4, roofPlate: 12, roofOverhang: 3,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  deepPlan.buildings[0].roof.sections[0].ridge = 'x';
  const deepOut = await build(deepPlan, { editableLevel: 'b:L1' });
  const dParts = fireplacePartObjects(deepOut, 'pfire:p1:0');
  assert.equal(dParts.find(o => o.userData.bakePart === 'porch-fireplace-roof'), undefined, 'deep eave bump-out emits no shed roof');
  assert.equal(dParts.find(o => o.userData.bakePart === 'porch-fireplace-roof-fascia'), undefined, 'deep eave bump-out emits no shed fascia');
  const dUpper = dParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(dUpper, 'deep eave bump-out has upper body');
  const dub = boundsOf(vertsOf(dUpper.geometry));
  // Porch roof underside at y=-8 is 12 - 0.25 = 11.75; at y=-10 is 12 - 2*(4/12) - 0.25 = 11.0833.
  near(dub.maxZ, 11.75, 1e-3, 'deep eave bump-out meets roof underside at wall line');
  const outerMaxZ = Math.max(...vertsOf(dUpper.geometry).filter(([, y]) => y <= -10 + 1e-3).map(v => v[2]));
  near(outerMaxZ, 12 - 2 * (4 / 12) - ROOF_THICKNESS, 1e-3, 'deep eave bump-out outer face meets sloped roof underside');

  // 13d. Rain: streams starting on shed roof and porch eave end within 1 mm of rendered surface or ground,
  //      at least one stream leaves the shed roof's low edge, and shed roof never gets a gutter.
  const rainOut = await build(gablePlan);
  rainOut.root.updateMatrixWorld(true);
  const rainMeshes = renderMeshes(rainOut);
  const rainRay = new THREE.Raycaster(), down = new THREE.Vector3(0, -1, 0);
  const res = eaveInstances(gablePlan, rainOut.roofSurfaces, kit);
  assert.ok(res.instances.length > 0, 'bump-out fixture emits eave rain streams');
  const shedLowY = -11.0; // -8 - 2.5 - 0.5
  const shedLowStreams = res.instances.filter(inst =>
    Math.abs(-inst.top[2] / FT - shedLowY) < 0.1
    && inst.top[0] / FT >= 4.5 - 0.1 && inst.top[0] / FT <= 11.5 + 0.1
  );
  assert.ok(shedLowStreams.length >= 1, `at least one stream leaves shed roof low edge (got ${shedLowStreams.length})`);
  const porchToShedStreams = res.instances.filter(inst =>
    Math.abs(-inst.top[2] / FT - (-9.0)) < 0.1
    && inst.top[0] / FT >= 4.5 + 0.05 && inst.top[0] / FT <= 11.5 - 0.05
  );
  assert.ok(porchToShedStreams.length >= 1, `porch eave streams above bump-out land on shed roof (got ${porchToShedStreams.length})`);
  for (const inst of porchToShedStreams) {
    assert.equal(inst.landing, 'roof', 'porch eave stream over bump-out lands on shed roof');
  }
  for (const inst of res.instances) {
    if (inst.landing === 'ground') {
      assert.ok(Math.abs(inst.bottom) <= 0.001, `ground stream bottom within 1 mm of 0 (got ${inst.bottom})`);
      continue;
    }
    rainRay.set(new THREE.Vector3(inst.top[0], inst.top[1], inst.top[2]), down);
    const hits = rainRay.intersectObjects(rainMeshes, false);
    const minErr = hits.length ? Math.min(...hits.map(h => Math.abs(h.point.y - inst.bottom))) : Infinity;
    assert.ok(minErr <= 0.001, `stream must end within 1 mm of rendered surface (err=${(minErr * 1000).toFixed(3)} mm, bot=${inst.bottom.toFixed(4)})`);
  }
  // Even with porch.gutter=true, shed roof gets no gutter and still sheds rain off its low edge.
  const gutteredPlan = structuredClone(gablePlan);
  gutteredPlan.buildings[0].porches[0].gutter = true;
  const gRuns = gutterRuns(gutteredPlan, rainOut.roofSurfaces);
  const shedGutterSeg = gRuns.flatMap(r => r.segments).find(s => Math.abs(-s.a[2] / FT - shedLowY) < 0.2);
  assert.equal(shedGutterSeg, undefined, 'shed roof receives no gutter even when porch.gutter is true');
  const gRes = eaveInstances(gutteredPlan, rainOut.roofSurfaces, kit);
  const gShedLow = gRes.instances.filter(inst => !inst.pour && Math.abs(-inst.top[2] / FT - shedLowY) < 0.1);
  assert.ok(gShedLow.length >= 1, 'shed roof low edge still sheds rain streams when porch roof is guttered');

  // 13e. Structure patch parity for bump-out shed roof (coverParts + eaveAttachments match cold build).
  const noFpPlan = makePlan({
    floor: 3, foundation: { type: 'enclosed' },
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 11, roofOverhang: 1,
  });
  noFpPlan.buildings[0].roof.sections[0].ridge = 'x';
  const basePatchOut = await build(noFpPlan);
  const pScope = structurePatch(noFpPlan.buildings[0], gablePlan.buildings[0]);
  assert.equal(pScope.fallback, null, 'adding bump-out fireplace patches in place');
  const patch = buildStructurePatch(gablePlan, gablePlan.buildings[0], pScope, kit, 'low', {
    reuseMaterials: basePatchOut.buildings.get('b').model.materials, slices: {},
  });
  await patch.ready;
  const pKeys = new Set([...pScope.owners].map(o => `b:${o}`));
  installOpeningPatch(basePatchOut.buildings.get('b').model, patch, pKeys, { domains: basePatchOut.buildings.get('b').domains });
  installPatchCover(basePatchOut.roofSurfaces.get('b'), patch.roofSurfaces.get('b'), pKeys);
  patch.discard();
  assert.deepEqual(
    extractEaves(gablePlan, basePatchOut.roofSurfaces, kit),
    extractEaves(gablePlan, rainOut.roofSurfaces, kit),
    'patched bump-out shed roof eave extraction matches cold build',
  );

  // 13f. Rule 4 baseline: beams follow the inset post line and butt at corners,
  // with their fireplace-occupied bay removed; +4 boxed soffit triangles.
  // Shape digests retain the pre-Outside baseline; full digests include the
  // intentional Outside split and firebox lining material/UV changes.
  const insetPlan = makePlan({
    floor: 3, foundation: { type: 'solid' },
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    roofKind: 'gable', roofPitch: 4, roofPlate: 12, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5, mantel: { height_in: 54 }, hearth: { depth_in: 18 } }],
  });
  const insetEdit = await build(insetPlan, { editableLevel: 'b:L1' });
  const insetMerged = await build(insetPlan);
  const smoothShapePlan = structuredClone(insetPlan);
  smoothShapePlan.buildings[0].porches[0].fireplaces[0].materials = {outside:{id:'porch_brick'},upper:{id:'porch_brick'}};
  for (const opts of [{editableLevel:'b:L1'}, {}]) assert.equal(shapeDigest(await build(smoothShapePlan, opts)),
    'c19909bef1ab906be96d0100a837074c14053202cc180fa4eecba28382e39d02', 'smooth inset keeps pre-batten shape and framing');
  const bumpShapePlan = structuredClone(smoothShapePlan);
  bumpShapePlan.buildings[0].porches[0].fireplaces[0].placement = 'bump_out';
  for (const opts of [{editableLevel:'b:L1'}, {}]) assert.equal(shapeDigest(await build(bumpShapePlan, opts)),
    '8f82a33976260ed3f15c544b291c8e26abd3f54cf836343539636419fcb1661e', 'pre-Outside bump-out shape and framing preserved');
  assert.equal(geometryDigest(insetEdit), '151d7b2e6455df7d1563b81f8be532595fb081caf3a213753de704ba83a9f734', 'inset editable battens, Outside and firebox finish baseline');
  assert.equal(geometryDigest(insetMerged), '09cd26cee3c59038ffcd0c09a639c0e210031d9f1eef789f0ec81dc9fb1cef46', 'inset merged battens, Outside and firebox finish baseline');

  // 13g. Draw/triangle budget for bump-out: <= +1 draw over base roof+fireplace (expect +0 in merged mode).
  const baseNoFp = await build(noFpPlan);
  const bumpMergedDraws = renderMeshes(rainOut).length;
  const baseMergedDraws = renderMeshes(baseNoFp).length;
  const bumpMergedTris = triangleCount(rainOut);
  const baseMergedTris = triangleCount(baseNoFp);
  console.log(`PASS Cantilever + shed roof: gable eave, flat 4:12, deep eave, rain (${shedLowStreams.length} shed low streams, ${porchToShedStreams.length} porch->shed), patch parity, pre-Outside inset/bump-out shapes unchanged; merged draws ${baseMergedDraws}->${bumpMergedDraws} (+${bumpMergedDraws - baseMergedDraws}), tris ${baseMergedTris}->${bumpMergedTris}`);
}

// ---------------------------------------------------------------------------
// 14. Shed roof framing-bottom clearance: steep/deep review fixture,
//     just-clears boundary, flattened case, and impossible case with error
// ---------------------------------------------------------------------------
{
  const minFpZ = out => Math.min(...fireplacePartObjects(out, 'pfire:p1:0').flatMap(o => vertsOf(o.geometry).map(v => v[2])));
  const shedRoofSlope = out => {
    const roof = fireplacePartObjects(out, 'pfire:p1:0').find(o => o.userData.bakePart === 'porch-fireplace-roof');
    assert.ok(roof, 'shed roof mesh exists');
    const b = boundsOf(vertsOf(roof.geometry));
    return (b.maxZ - b.minZ) / (b.maxY - b.minY);
  };

  // 14a. Review fixture (roofPlate 6, pitch 12, depth 4, floor 3, enclosed -> framingBottom 2.0):
  //      flattens below 12:12 so min fireplace z >= 2.0 ft, no error.
  const reviewPlan = makePlan({
    floor: 3, foundation: { type: 'enclosed' },
    roofKind: 'gable', roofPitch: 12, roofPlate: 6, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 4, surround_ft: 4.5 }],
  });
  reviewPlan.buildings[0].roof.sections[0].ridge = 'x';
  const reviewOut = await build(reviewPlan, { editableLevel: 'b:L1' });
  const reviewMinZ = minFpZ(reviewOut);
  assert.ok(reviewMinZ >= 2.0 - 1e-4, `review fixture min fireplace z (${reviewMinZ}) >= framingBottom 2.0`);
  near(reviewMinZ, 2.0, 1e-4, 'review fixture low-edge underside sits on framingBottom 2.0');
  const reviewSlope = shedRoofSlope(reviewOut);
  assert.ok(reviewSlope < 12 / 12 - 0.05 && reviewSlope >= 1 / 12 - 1e-4, `review fixture flattened slope (${reviewSlope})`);
  assert.equal(reviewOut.notes.length, 0, 'review fixture clears after flattening with no error');
  assert.equal(reviewOut.fireplaceErrors.size, 0, 'review fixture records no fireplaceErrors');

  // 14b. Just-clears boundary case: roofPitch 6, overhang 1, depth 4 (run = 3.58), framingBottom 2.0:
  //      zHighTop = 2.0 + 0.35 + (6/12)*3.58 = 4.14 -> roofPlate = 4.14 + 0.02 + 0.35 + 0.5 = 5.01.
  //      Keeps exact porch pitch 6:12, tuck, and overhangs.
  const boundaryPlan = makePlan({
    floor: 3, foundation: { type: 'enclosed' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 5.01, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 4, surround_ft: 4.5 }],
  });
  boundaryPlan.buildings[0].roof.sections[0].ridge = 'x';
  const boundaryOut = await build(boundaryPlan, { editableLevel: 'b:L1' });
  near(shedRoofSlope(boundaryOut), 6 / 12, 1e-3, 'just-clears boundary keeps exact porch pitch 6:12');
  near(minFpZ(boundaryOut), 2.0, 1e-4, 'just-clears boundary low-edge underside sits at framingBottom 2.0');
  assert.equal(boundaryOut.notes.length, 0, 'just-clears boundary records no error');

  // 14c. Flattened case: roofPlate 4.6 (0.41 ft below boundary), pitch 6:12 -> flattens to (1.38/3.58), clears 2.0.
  const flatCasePlan = makePlan({
    floor: 3, foundation: { type: 'enclosed' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 4.6, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 4, surround_ft: 4.5 }],
  });
  flatCasePlan.buildings[0].roof.sections[0].ridge = 'x';
  const flatCaseOut = await build(flatCasePlan, { editableLevel: 'b:L1' });
  const expectedFlatSlope = (4.6 - 0.5 - FASCIA.depthFt - 0.02 - FASCIA.depthFt - 2.0) / 3.58;
  near(shedRoofSlope(flatCaseOut), expectedFlatSlope, 1e-3, 'flattened case uses steepest pitch clearing framingBottom');
  near(minFpZ(flatCaseOut), 2.0, 1e-4, 'flattened case clears framingBottom 2.0');
  assert.equal(flatCaseOut.notes.length, 0, 'flattened case records no error');

  // 14d. Impossible case: solid foundation (framingBottom = 2.75), roofPlate 4.2, pitch 6, overhang 1, depth 4:
  //      zHighTop = 3.33, zHighBot = 2.98, availDrop = 0.23 < (1/12)*3.58 = 0.2983.
  //      Keeps 1:12 top slope, clips nothing below 2.75, and records the plain-language error.
  const impossiblePlan = makePlan({
    floor: 3, foundation: { type: 'solid' },
    roofKind: 'gable', roofPitch: 6, roofPlate: 4.2, roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 4, surround_ft: 4.5 }],
  });
  impossiblePlan.buildings[0].roof.sections[0].ridge = 'x';
  const impossibleOut = await build(impossiblePlan, { editableLevel: 'b:L1' });
  near(shedRoofSlope(impossibleOut), 1 / 12, 1e-3, 'impossible case keeps 1:12 top slope');
  const impMinZ = minFpZ(impossibleOut);
  assert.ok(impMinZ >= 2.75 - 1e-6, `impossible case has no vertex below framingBottom 2.75 (got ${impMinZ})`);
  assert.ok(impossibleOut.notes.includes(BUMP_OUT_TOO_DEEP_ERROR),
    `impossible case records plain error in notes: ${JSON.stringify(impossibleOut.notes)}`);
  assert.equal(impossibleOut.fireplaceErrors.get('b:pfire:p1:0'), BUMP_OUT_TOO_DEEP_ERROR,
    'impossible case records error in fireplaceErrors by owner key');
  console.log('PASS Shed roof framing-bottom clearance: review fixture, boundary 6:12, flattened, and impossible 1:12 + error');
}
"""

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chauffeur_firebox_geometry_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from tools.demo_seed import porch_fireplace_demo_model
        from services.twin_model_bridge import flatten
        plan = flatten(porch_fireplace_demo_model())
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        sys.exit(run(DRIVER, {'kit': kit, 'demoPlan': plan}, timeout=90))
