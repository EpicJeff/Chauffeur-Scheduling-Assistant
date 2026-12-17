"""Real window units, tier budgets, batching and bake invariants (Node)."""
import json
import os
import sys
import tempfile
from test_twin_untouched_house_js import COMMON, ROOT, run_node

DRIVER = COMMON.replace('const G=await import', r"""
registerHooks({load(url,ctx,next){const result=next(url,ctx);
 if(url===file('static/twin/window_unit.js'))return {...result,source:String(result.source).replace(
  'g.translate(x, y, z);', 'g.translate(x, y, z); globalThis.captureWindow?.(part, g);').replace(
  'if (!WINDOW_TYPES.includes(type))', 'globalThis.captureUnit?.({width,height,type,grille,grilleRows,grilleCols}); if (!WINDOW_TYPES.includes(type))')};
 return result;
}});
const G=await import""") + r"""
const W=await import(file('static/twin/window_unit.js'));
const types=['double_hung','single_hung','casement','slider','awning','fixed','picture'];
const grilles=['none','colonial','prairie','top_only'],tiers=['high','medium','low'];
const make=(opts={})=>W.buildWindowUnit({width:3,height:5,material:part=>new THREE.MeshStandardMaterial({name:part}),...opts});
const triangles=g=>g.children.reduce((n,o)=>n+o.geometry.index.count/3,0);
const rows=opts=>{const rows=[];globalThis.captureWindow=(part,g)=>{g.computeBoundingBox();rows.push({part,box:g.boundingBox.clone(),geometry:g.clone()});};
 try{make(opts);}finally{delete globalThis.captureWindow;}return rows;};
const centre=b=>b.getCenter(new THREE.Vector3()),size=b=>b.getSize(new THREE.Vector3());
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
const panes=opts=>rows(opts).filter(r=>r.part==='pane');
const bars=opts=>{const all=rows(opts),ps=all.filter(r=>r.part==='pane');
 return all.filter(r=>r.part==='window_frame'&&size(r.box).z<.05&&ps.some(p=>
  r.box.min.x>=p.box.min.x-1e-5&&r.box.max.x<=p.box.max.x+1e-5&&r.box.min.y>=p.box.min.y-1e-5&&r.box.max.y<=p.box.max.y+1e-5));};
const paneHashes=opts=>make(opts).children.filter(o=>o.userData.part==='pane').map(o=>[hash(o.geometry.attributes.position),hash(o.geometry.index)]);
assert.deepEqual(W.WINDOW_TYPES,types);assert.deepEqual(W.GRILLES,grilles);
for(const type of types)for(const grille of grilles)for(const tier of tiers){
 await test(`window:${type}:${grille}:${tier}`,()=>{
  const g=make({type,grille,tier}),ps=panes({type,grille,tier});
  assert.ok(g.isGroup);assert.equal(g.children.length,2);assert.equal(new Set(g.children.map(o=>o.userData.part)).size,2);
  assert.equal(ps.length,['double_hung','single_hung','slider'].includes(type)?2:1);
  for(const o of g.children){assert.ok(['window_frame','pane'].includes(o.userData.part));assert.equal(o.material.name,o.userData.part);
   const vertices=o.geometry.attributes.position;
   assert.ok([...vertices.array].every(Number.isFinite));assert.equal(!!o.geometry.userData.bakeExcluded,o.userData.part==='window_frame');
   for(let i=0;i<vertices.count;i++)assert.ok(Math.abs(vertices.getZ(i))<=.11,`${type}:${grille}:${tier} depth ${vertices.getZ(i)}`);}
  for(const p of ps)near(size(p.box).z,.025);
  assert.deepEqual(paneHashes({type,grille,tier}),paneHashes({type,tier:'high'}));
  if(tier==='low')assert.equal(bars({type,grille,tier}).length,0);
  const bounds=new THREE.Box3().setFromObject(g);near(bounds.min.x,-1.5);near(bounds.max.x,1.5);near(bounds.min.y,0);near(bounds.max.y,5);
  if(type==='double_hung'&&grille==='colonial')assert.ok(triangles(g)<={high:400,medium:200,low:100}[tier],`${tier}: ${triangles(g)}`);
  if(['none','colonial'].includes(grille))console.log(`WINDOW_TRIANGLES ${type} ${tier} ${grille} ${triangles(g)}`);
 });
}
await test('sash_dimensions_offsets_stops_and_fallbacks',()=>{
 const hung=panes({});hung.sort((a,b)=>centre(a.box).y-centre(b.box).y);
 near(centre(hung[0].box).z,-.65/12);near(centre(hung[1].box).z,.65/12);
 near(size(hung[0].box).x,3-2*2.25/12);near(hung[0].box.min.y,2.25/12);
 near(hung[1].box.max.y,5-2.25/12);
 const slider=panes({type:'slider'}).sort((a,b)=>centre(a.box).x-centre(b.box).x);
 near(centre(slider[0].box).z,.65/12);near(centre(slider[1].box).z,-.65/12);
 const tracks=rows({type:'slider'}).filter(r=>r.part==='window_frame');
 assert.ok(Math.min(...tracks.filter(r=>centre(r.box).z>0).map(r=>r.box.min.z))>
  Math.max(...tracks.filter(r=>centre(r.box).z<0).map(r=>r.box.max.z)));
 near(size(panes({type:'awning'})[0].box).y,5-3/12-2.25/12);
 for(const [type,stop] of [['fixed',.75/12],['picture',.5/12]]){
  near(size(panes({type})[0].box).x,3-2*stop);assert.equal(rows({type}).filter(r=>r.part==='window_frame').length,8);
 }
 assert.deepEqual(paneHashes({type:'unknown'}),paneHashes({}));
 assert.equal(triangles(make({grille:'unknown'})),triangles(make()));
});
// Count indexed faces, not unused BoxGeometry vertices left after removing caps.
const endTriangles=(row,axis,direction)=>{
 const g=row.geometry,p=g.attributes.position,n=g.attributes.normal,edge=row.box[direction>0?'max':'min'][['x','y','z'][axis]];let count=0;
 for(let i=0;i<g.index.count;i+=3){const ids=[0,1,2].map(j=>g.index.getX(i+j));
  if(ids.every(id=>Math.abs(p.getComponent(id,axis)-edge)<1e-5&&n.getComponent(id,axis)*direction>.99))count++;
 }return count;
};
for(const type of ['double_hung','single_hung','slider'])for(const tier of tiers)
 await test(`meeting_member_ends_capped:${type}:${tier}`,()=>{
  const members=rows({type,tier}).filter(r=>r.part==='window_frame');let checked=0;
  for(const row of members){const s=size(row.box);
   // Stiles span the sash height, rails span the clear width between stiles.
   const axis=s.y>s.x?1:0,coord=axis===1?'y':'x',outer=axis===1?[0,5]:[-1.5,1.5];
   for(const direction of [-1,1]){
    const edge=row.box[direction>0?'max':'min'][coord];
    if(Math.abs(edge-outer[direction>0?1:0])<1e-5)continue;
    // Rail ends joined to a stile on the outer jamb side remain hidden.
    if(axis===0&&(type!=='slider'||direction!==Math.sign(-centre(row.box).x)))continue;
    assert.equal(endTriangles(row,axis,direction),2,`${type} ${coord}${direction} at ${edge}`);checked++;
   }
  }
  assert.equal(checked,4);
 });
await test('colonial_auto_explicit_prairie_and_top_sash_grilles',()=>{
 const ps=panes({});
 for(const p of ps){const s=size(p.box);assert.equal(Math.round(s.x/(10/12)),3);assert.equal(Math.round(s.y/(10/12)),3);}
 const auto=bars({grille:'colonial'});
 // Two vertical bars and two horizontal rows split into three spans, per face/sash.
 assert.equal(auto.length,2*2*(2+2*3));
 assert.equal(bars({grille:'colonial',grilleRows:2,grilleCols:2}).length,2*2*(1+1*2));
 for(const type of types){
  const top=bars({type,grille:'top_only'}),all=bars({type,grille:'colonial'});
  if(type.endsWith('_hung')){assert.equal(top.length,all.length/2);assert.ok(top.every(r=>r.box.min.y>2.5));}
  else assert.equal(top.length,all.length);
 }
 const prairie=bars({grille:'prairie'});
 for(const p of ps){const z=centre(p.box).z,s=size(p.box),c=centre(p.box);
  const vertical=prairie.filter(r=>Math.abs(centre(r.box).z-z)<.05&&Math.abs(size(r.box).y-s.y)<1e-5);
  assert.equal(vertical.length,4);for(const b of vertical)near(Math.abs(centre(b.box).x-c.x),s.x/2-.25);
 }
});
const windowPlan=(extra={})=>{const p=fixture(),b=p.buildings[0];p.buildings=[b];
 b.openings=[{id:'units',wall:'L1w0',kind:'window',at:10,width:9,sill:2,head:7,panels:3,state:'settled',...extra}];return p;};
const generate=async(p,tier='high',module=G)=>{const out=module.buildTwin(p,kit(),tier);await out.ready;out.root.updateMatrixWorld(true);return out;};
const parts=out=>out.pickObjects.get('a:units').userData.partObjects.map(p=>p.object);
await test('package_centres_types_transom_grid_and_budget',async()=>{
 for(const tier of tiers){
  const baseline=await generate(windowPlan({width:8}),tier);
  const equalNull=await generate(windowPlan({width:8,unit_widths:null,unit_types:null,transom:null}),tier);
  assert.deepEqual(parts(baseline).map(o=>[hash(o.geometry.attributes.position),hash(o.geometry.index)]),
   parts(equalNull).map(o=>[hash(o.geometry.attributes.position),hash(o.geometry.index)]),'absent and null packages preserve geometry');
  const calls=[];globalThis.captureUnit=o=>calls.push(o);
  let out;
  try{out=await generate(windowPlan({width:8,unit_widths:[2,4,2],unit_types:[null,'picture',null],
   grille:'colonial',transom:{height_ft:1.25,grille:'match'}}),tier);}finally{delete globalThis.captureUnit;}
  assert.equal(calls.length,6);
  const main=calls.filter(o=>o.type!=='fixed'),lights=calls.filter(o=>o.type==='fixed');
  assert.deepEqual(main.map(o=>o.type),['double_hung','picture','double_hung']);
  for(const [i,o] of main.entries()){near(o.width,[2,4,2][i]-.16);near(o.height,5-1.25-.16);}
  assert.deepEqual(lights.map(o=>o.grilleCols),[2,5,2]);
  assert.ok(lights.every(o=>o.grille==='colonial'&&o.grilleRows===1),'match uses one colonial row');
  for(const o of lights)near(o.height,1.25-.16);
  const objects=parts(out),ps=objects.filter(o=>o.userData.part==='pane');assert.equal(ps.length,6);
  assert.deepEqual(ps.map(o=>{o.geometry.computeBoundingBox();return Math.round(centre(o.geometry.boundingBox).x*100)/100;}),[7,7,10,10,13,13]);
  const frames=objects.filter(o=>o.userData.part==='window_frame');
  for(const x of [8,12])assert.ok(frames.some(o=>{o.geometry.computeBoundingBox();const b=o.geometry.boundingBox;return Math.abs(centre(b).x-x)<1e-5&&Math.abs(size(b).y-5)<1e-5;}),'full-height mullion at '+x);
  const segments=frames.filter(o=>{o.geometry.computeBoundingBox();const b=o.geometry.boundingBox;return Math.abs(centre(b).y-(windowPlan().buildings[0].base+7-1.25))<1e-5&&Math.abs(size(b).y-.16)<1e-5&&Math.abs(size(b).z-.22)<1e-5;});
  assert.equal(segments.length,3,'one transom bar per unit');
  segments.sort((a,b)=>centre(a.geometry.boundingBox).x-centre(b.geometry.boundingBox).x);
  for(const [i,o] of segments.entries()){
   near(centre(o.geometry.boundingBox).x,[7,10,13][i]);near(size(o.geometry.boundingBox).x,[2,4,2][i]-.16);
   near(o.geometry.boundingBox.min.x,[6.08,8.08,12.08][i]);near(o.geometry.boundingBox.max.x,[7.92,11.92,13.92][i]);
  }
  assert.equal(rendered(out).length,rendered(baseline).length,'transom adds no draws');
  const packageOut=await generate(windowPlan({width:8,unit_widths:[2,4,2],transom:{height_ft:1.25,grille:'colonial'}}),tier);
  const tris=out=>rendered(out).reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
  const windowTris=out=>parts(out).reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
  console.log('PACKAGE_BUDGET '+JSON.stringify({tier,baseline:{draws:rendered(baseline).length,triangles:tris(baseline),windowTriangles:windowTris(baseline)},package:{draws:rendered(packageOut).length,triangles:tris(packageOut),windowTriangles:windowTris(packageOut)}}));
 }
 for(const grille of ['none','prairie','top_only']){
  const calls=[];globalThis.captureUnit=o=>calls.push(o);
  try{await generate(windowPlan({grille,transom:{height_ft:1.25,grille:'match'}}));}finally{delete globalThis.captureUnit;}
  assert.ok(calls.filter(o=>o.type==='fixed').every(o=>o.grille==='none'),'no match on non-colonial units');
 }
});
await test('slider_match_counts_both_sashes',async()=>{
 assert.equal(W.windowGrilleColumns({width:3.84,height:3.59,type:'slider'}),4);
 assert.equal(W.windowGrilleColumns({width:3.84,height:3.59,type:'slider',grilleCols:3}),6);
 const calls=[];globalThis.captureUnit=o=>calls.push(o);
 try{await generate(windowPlan({panels:1,width:4,window_type:'slider',grille:'colonial',transom:{height_ft:1.25,grille:'match'}}));}finally{delete globalThis.captureUnit;}
 assert.equal(calls.find(o=>o.type==='fixed').grilleCols,4);
});
await test('package_fields_change_geometry_key_but_window_grilles_do_not',async()=>{
 const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
 const base=authoredGeometry(windowPlan());
 for(const field of [{unit_widths:[2,5,2]},{unit_types:[null,'picture',null]},{transom:{height_ft:1.25,grille:'none'}}])
  assert.notEqual(authoredGeometry(windowPlan(field)),base);
 assert.equal(authoredGeometry(windowPlan({grille:'colonial',grille_rows:2,grille_cols:3})),base);
 assert.notEqual(authoredGeometry(windowPlan({transom:{height_ft:1.25,grille:'none'}})),authoredGeometry(windowPlan({transom:{height_ft:1.25,grille:'colonial'}})));
});
await test('reversed_wall_keeps_upper_sash_exterior_and_outward_winding',async()=>{
 const p=windowPlan({panels:1,width:3}),wall=p.buildings[0].walls.find(w=>w.id==='L1w0');
 [wall.from,wall.to]=[wall.to,wall.from];
 // The front wall's exterior is world +z, opposite its reversed local +z: sign=-1.
 const localZ=new THREE.Vector3(wall.to[0]-wall.from[0],0,wall.from[1]-wall.to[1]).normalize()
  .cross(new THREE.Vector3(0,1,0));
 assert.equal(Math.sign(localZ.z),-1);
 const objects=parts(await generate(p)),pane=objects.find(o=>o.userData.part==='pane');
 const g=pane.geometry,pos=g.attributes.position,upper=[],lower=[];
 g.computeBoundingBox();const meeting=centre(g.boundingBox).y;
 const jamb=objects.find(o=>{o.geometry.computeBoundingBox();return o.userData.part==='window_frame'&&Math.abs(size(o.geometry.boundingBox).z-.22)<1e-5;});
 const trackCentre=centre(jamb.geometry.boundingBox).z;
 for(let i=0;i<pos.count;i++)(pos.getY(i)>meeting?upper:lower).push(pos.getZ(i));
 assert.ok(upper.length&&lower.length);
 near((Math.min(...upper)+Math.max(...upper))/2,trackCentre+.65/12);
 near((Math.min(...lower)+Math.max(...lower))/2,trackCentre-.65/12);
 for(const o of objects.filter(o=>['pane','window_frame'].includes(o.userData.part))){
  const g=o.geometry,p=g.attributes.position,n=g.attributes.normal;
  for(let i=0;i<g.index.count;i+=3){const ids=[0,1,2].map(j=>g.index.getX(i+j)),vs=ids.map(id=>new THREE.Vector3().fromBufferAttribute(p,id));
   const cross=vs[1].clone().sub(vs[0]).cross(vs[2].clone().sub(vs[0])).normalize();
   for(const id of ids)assert.ok(cross.dot(new THREE.Vector3().fromBufferAttribute(n,id))>.99,'inverted triangle');
   // On each pane's z faces, normals point away from its own track centre.
   if(o===pane&&Math.abs(n.getZ(ids[0]))>.99){const cy=vs.reduce((s,v)=>s+v.y,0)/3,cz=trackCentre+(cy>meeting?.65/12:-.65/12);
    assert.ok((vs[0].z-cz)*n.getZ(ids[0])>0,'inward pane face');}
  }
 }
});
await test('generator_units_full_height_mullions_no_cap_and_legacy_default',async()=>{
 for(const n of [3,7])for(const type of types){
  const out=await generate(windowPlan({panels:n,window_type:type})),objects=parts(out);
  const ps=objects.filter(o=>o.userData.part==='pane');assert.equal(ps.length,n);
  let paneCount=0;
  for(let i=0;i<n;i++){
   const o=ps[i];o.geometry.computeBoundingBox();const b=o.geometry.boundingBox;near(centre(b).x,5.5+9*(i+.5)/n);
   paneCount+=o.geometry.index.count/36;
  }
  assert.equal(paneCount,n*(['double_hung','single_hung','slider'].includes(type)?2:1));
  const frames=objects.filter(o=>o.userData.part==='window_frame');
  assert.ok(frames.every(o=>o.geometry.userData.bakeExcluded));
  for(let i=1;i<n;i++)assert.ok(frames.some(o=>{o.geometry.computeBoundingBox();const b=o.geometry.boundingBox;
   return Math.abs(centre(b).x-(5.5+9*i/n))<1e-5&&Math.abs(size(b).y-5)<1e-5&&Math.abs(size(b).x-.16)<1e-5;}));
  const sashes=frames.filter(o=>{o.geometry.computeBoundingBox();return Math.abs(size(o.geometry.boundingBox).y-(5-.16))<1e-5;});assert.equal(sashes.length,n);
  for(const o of sashes){o.geometry.computeBoundingBox();near(size(o.geometry.boundingBox).y,5-.16);}
 }
 const signatures=[];
 for(const extra of [{},{split:'double_hung'},{window_type:'double_hung'}])signatures.push(parts(await generate(windowPlan(extra))).map(o=>hash(o.geometry.attributes.position)));
 assert.deepEqual(signatures[0],signatures[1]);assert.deepEqual(signatures[1],signatures[2]);
});
await test('grilles_keep_draws_materials_and_baked_receivers',async()=>{
 for(const tier of tiers){let first;
  for(const grille of grilles){const p=windowPlan({grille}),out=await generate(p,tier);
   const draws=rendered(out).length,materials=new Set(rendered(out).map(o=>o.material.name));
   const receivers=meshes(out).filter(A.atlasMesh);
   assert.ok(parts(out).filter(o=>o.userData.part==='pane').every(o=>!o.geometry.userData.bakeExcluded));
   assert.ok(!receivers.some(o=>o.userData.snapRanges?.some(r=>r.pieceId==='units'&&r.part==='window_frame')));
   assert.ok(receivers.some(o=>o.userData.snapRanges?.some(r=>r.pieceId==='units'&&r.part==='casing')));
   const key=A.buildAtlas(out.root,p,layout).key;
   const current=[draws,[...materials].sort(),key];if(!first)first=current;else assert.deepEqual(current,first);
  }
 }
});
await test('other_opening_kinds_keep_legacy_geometry',async()=>{
 for(const kind of ['slider','bifold']){
  const out=await generate(windowPlan({kind,split:'double_hung'})),objects=parts(out);
  assert.equal(objects.filter(o=>o.userData.part==='pane').length,1);
  const pane=objects.find(o=>o.userData.part==='pane');pane.geometry.computeBoundingBox();
  near(size(pane.geometry.boundingBox).x,9-.16);near(size(pane.geometry.boundingBox).y,5-.16);
  assert.equal(objects.filter(o=>o.userData.part==='window_frame').length,7);
  assert.ok(objects.every(o=>!!o.geometry.userData.bakeExcluded===(o.userData.part==='window_frame')));
 }
 const passage=await generate(windowPlan({kind:'passage'}));
 assert.equal(passage.pickObjects.get('a:units')?.userData.partObjects?.length||0,0);
});
await test('batched_sashes_still_occlude_and_accept_existing_frame_material_slots',async()=>{
 const {modelOccluderMeshes}=await import(file('static/twin/bake/model_occluder_meshes.js'));
 for(const tier of tiers){
  const p=windowPlan({grille:'colonial',materials:{window_frame:{id:'choice'}}}),out=await generate(p,tier);
  const frameParts=parts(out).filter(o=>o.userData.part==='window_frame');
  assert.ok(frameParts.every(o=>o.material.userData.materialId==='choice'));
  const frames=meshes(out).filter(o=>o.geometry.userData.bakeExcluded&&o.userData.snapRanges?.some(r=>r.pieceId==='units'&&r.part==='window_frame'));
  assert.ok(frames.length);assert.ok(frames.every(o=>!A.atlasMesh(o)));
  const occluders=modelOccluderMeshes(out.root,p,new THREE.Vector3(3,2,3),100);
  assert.ok(occluders.some(o=>o.userData.modelCopyId==='opening:a:units'&&o.userData.part==='window_frame'));
 }
});
await test('household_atlas_equal_on_all_tiers_with_and_without_grilles',async()=>{
 const keys=[];
 for(const grille of ['none','colonial','prairie','top_only'])for(const tier of tiers){
  const p=structuredClone(input.household);for(const b of p.buildings)for(const o of b.openings||[])if(o.kind==='window')o.grille=grille;
  const out=await generate(p,tier);keys.push(A.buildAtlas(out.root,p,layout).key);
 }
 assert.equal(new Set(keys).size,1,`household atlas keys: ${keys.join(', ')}`);
 console.log(`HOUSEHOLD_ATLAS_KEY ${keys[0]} (three tiers, four grilles)`);
});
await test('household_high_draw_budget_with_and_without_grilles',async()=>{
 const calls=root=>{let n=0;root.traverseVisible(o=>{if(o.isMesh&&!o.layers.isEnabled(31))n+=Array.isArray(o.material)?o.geometry.groups.filter(g=>o.material[g.materialIndex]?.visible).length:Number(o.material.visible);});return n;};
 for(const grille of ['none','colonial'])for(const viewing of [false,true]){
  const p=structuredClone(input.householdDrawPlan);
  for(const b of p.buildings)for(const o of b.openings||[])if(o.kind==='window')o.grille=grille;
  const out=G.buildTwin(p,input.householdKit,'high',{viewing});await out.ready;
  const draws=calls(out.root);assert.equal(draws,viewing?84:53);
  console.log(`HOUSEHOLD_DRAWS high ${viewing?'viewer':'editor'} ${grille} ${draws}`);
 }
});
finish();
"""

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_windows_')
    sys.path.insert(0, str(ROOT))
    from services import twin_model_bridge as bridge
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    household = bridge.flatten(bridge.assemble(fixture)[0])
    household_kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    household_kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'household': household,
                                  'householdDrawPlan': fixture, 'householdKit': household_kit}, timeout=300)
    print(output)
    sys.exit(code or 0)
