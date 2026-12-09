"""Typed live fixture pool; execute the real resolver and mounted live layer in Node.

GPU program-key and sampler proofs live in test_twin_shadowmask_live.py.
"""
import json
import subprocess
import sys
from test_twin_real_lights_js import DRIVER as BASE, run
import test_twin_real_lights_js as harness

DRIVER = BASE[:BASE.index("check('lights_mode_never")] + r"""
const {resolveEmitters} = await import(file('static/twin/live/emitters.js'));
const close = (a,b) => assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
const f = (id,shape,more={}) => ({id:'fixture:'+id,shape,ref:'absolute',at:[2,2,3],...more});
const fixtures = rows => ({markers:[],light_fixtures:{'light.test':rows}});
const reading = {'light.test':{state:'on',attributes:{brightness:128,rgb_color:[255,80,20]}}};
const emitted = rows => resolveEmitters(fixtures(rows),reading,{buildings:[],site:{}});
const typed = scene => {
  const rows={point:[],spot:[],area:[]};
  scene.traverse(o=>{if(o.isPointLight)rows.point.push(o);if(o.isSpotLight)rows.spot.push(o);if(o.isRectAreaLight)rows.area.push(o);});return rows;
};
const candidates = rows => emitted(rows).map(e=>({device:e.fixture_id,emitter:e,at:e.at||e.path[0],position:new THREE.Vector3(...e.position),distance:e.range*FT,intensity:e.brightness,rgb:e.rgb}));
const G = await import(file('static/twin/live/fixture_geometry.js'));
const onSegment = (p,a,b) => new THREE.Line3(a,b).closestPointToPoint(p,true,new THREE.Vector3()).distanceTo(p)<1e-6;
function legPieces(e) {
  const path=e.path.map(G.fixturePoint),pieces=G.linePieces(e);
  const legs=path.slice(1).map((b,i)=>[path[i],b]).filter(([a,b])=>a.distanceTo(b)>0);
  for(const piece of pieces) {
    assert.equal(piece.path.length,2,'each piece is one straight segment');
    const leg=legs.find(([a,b])=>piece.path.every(p=>onSegment(p,a,b)));
    assert.ok(leg,'piece endpoints belong to the same drawn leg');
    const direction=leg[1].clone().sub(leg[0]).normalize();
    assert.ok(new THREE.Vector3(1,0,0).applyQuaternion(piece.rotation).distanceTo(direction)<1e-6);
    const right=new THREE.Vector3(-direction.z,0,direction.x);
    const normal=e.facing==='out'?right:e.facing==='in'?right.negate():new THREE.Vector3(0,e.facing==='up'?1:-1,0);
    assert.ok(new THREE.Vector3(0,0,-1).applyQuaternion(piece.rotation).distanceTo(normal)<1e-6);
    close(piece.width,piece.path[0].distanceTo(piece.path[1]));
    close(piece.height,e.width_in/12*FT);
    assert.ok(piece.position.distanceTo(piece.path[0].clone().lerp(piece.path[1],.5))<1e-6);
  }
  close(pieces.reduce((s,p)=>s+p.width,0),legs.reduce((s,[a,b])=>s+a.distanceTo(b),0));
  for(const [a,b] of legs)assert.ok(pieces.some(p=>p.path.every(v=>onSegment(v,a,b))),'every leg is lit');
  return pieces;
}
check('unequal_l_pieces_stay_on_their_legs',()=>{
  for(const facing of ['out','in','up','down']) {
    const e=emitted([f('unequal','line',{path:[[0,0,4],[3,0,4],[3,11,4]],facing})])[0];
    assert.equal(legPieces(e).length,4);
  }
});
check('u_and_zigzag_budget',()=>{
  assert.equal(G.MAX_LINE_PIECES,8);
  const u=emitted([f('u','line',{path:[[0,0,4],[10,0,4],[10,10,4],[0,10,4]],facing:'out'})])[0];
  const pieces=legPieces(u);assert.equal(pieces.length,G.MAX_LINE_PIECES);
  // Equal shortest pieces: the earliest run loses a piece first.
  assert.equal(pieces.filter(p=>Math.abs(p.position.z)<1e-6).length,2);
  const path=[[0,0,4]];
  for(let i=0;i<10;i++){const p=path.at(-1);path.push([p[0]+(i%2===0?1:0),p[1]+(i%2?1:0),4]);}
  const zig=emitted([f('zig','line',{path,facing:'in'})])[0];
  assert.equal(legPieces(zig).length,10,'one piece per run when runs exceed budget');
});
check('single_run_lines_match_main_bit_for_bit',async()=>{
  const source=mainGeometry.replace(/(from\s*['"])(\.[^'"]+)(['"])/g,(_,a,s,b)=>a+new URL(s,file('static/twin/live/fixture_geometry.js')).href+b);
  const main=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
  for(const length of [24,60])for(const facing of ['up','down','in','out'])for(const split of [false,true]) {
    const path=split?[[0,0,4],[length/3,0,4],[length,0,4]]:[[0,0,4],[length,0,4]];
    const e=emitted([f('long','line',{path,facing})])[0];
    assert.deepEqual(G.linePieces(e),main.linePieces(e));
    assert.equal(G.linePieces(e).length,4);
  }
});
check('exact_twelve_foot_leg_has_three_pieces',()=>{
  for(const origin of [0,1,10,100])for(const bend of [false,true]) {
    const path=[[origin,0,4],[origin+12,0,4]];if(bend)path.push([origin+12,3,4]);
    const e=emitted([f('twelve','line',{path,facing:'down'})])[0];
    assert.equal(G.linePieces(e).filter(p=>Math.abs(p.position.z)<1e-8).length,3);
  }
});
check('palette_t_increases',()=>{
  const e=emitted([f('palette','line',{path:[[0,0,4],[3,0,4],[3,11,4]],facing:'up'})])[0];
  let walked=0,previous=0;
  for(const p of G.linePieces(e)) {
    assert.ok(p.t>previous&&p.t<1);close(p.t,(walked+p.width/2)/(14*FT));
    walked+=p.width;previous=p.t;
  }
});
check('zero_length_legs_are_dropped',()=>{
  const e=emitted([f('duplicates','line',{path:[[0,0,4],[0,0,4],[3,0,4],[3,0,4],[3,11,4]],facing:'down'})])[0];
  assert.equal(legPieces(e).length,4);
  assert.deepEqual(G.linePieces({...e,path:[[0,0,4],[0,0,4]]}),[]);
});
function litLineIndices(scene,pieces) {
  return typed(scene).area.filter(l=>l.intensity>0)
    .map(l=>pieces.findIndex(p=>p.position.distanceTo(l.position)<1e-6)).filter(i=>i>=0).sort((a,b)=>a-b);
}
check('unequal_line_piece_output_breaks_distance_ties_by_width',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});
  const [line]=candidates([f('unequal','line',{path:[[0,0,4],[1,0,4],[1,4,4]],facing:'down'})]);
  const pieces=G.linePieces(line.emitter);assert.equal(pieces.length,2);
  const at=[pieces[0].position.x/FT,-pieces[0].position.z/FT,pieces[0].position.y/FT];
  const panels=candidates(['a','b'].map(id=>f(id,'area',{size_ft:[1,1],facing:'down'})));
  for(const row of panels){row.at=at;row.position.copy(pieces[0].position);row.emitter.output_lm_share=line.emitter.output_lm_share*.3;}
  try {
    const selected=rig.update([line,...panels],at);
    assert.deepEqual([...selected].sort(),['fixture:a','fixture:b'],'panels at 30% output beat the short piece at 20%');
  } finally {rig.stop();}
});
check('line_pool_keeps_neighbours',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});
  const input=candidates([f('u','line',{path:[[0,0,4],[3,0,4],[3,3,4],[0,3,4]],facing:'down'})]);
  try {
    const pieces=G.linePieces(input[0].emitter);
    rig.update(input,[0,1.5,4-2/12]);
    assert.deepEqual(litLineIndices(scene,pieces),[0,1],'equal windows: prefer the one containing the nearest piece, not disconnected ends');
    rig.update(input,[0,2,4-2/12]);
    assert.deepEqual(litLineIndices(scene,pieces),[1,2],'choose the lower summed-distance window');
  } finally {rig.stop();}
});
check('line_pool_minimises_summed_distance_before_nearest_and_earliest_ties',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});
  const select=(path,target)=>{
    const input=candidates([f('folded','line',{path:path.map(([x,y])=>[x,y,4]),facing:'down'})]);
    rig.update(input,[...target,4-2/12]);
    return litLineIndices(scene,G.linePieces(input[0].emitter));
  };
  try {
    assert.deepEqual(select([[-2,0],[2,0],[2,4],[0,4],[0,0],[-2,0]],[0,0]),[0,1],
      'sum actual distances: 0 + sqrt(8) beats 2 + 1, although squared distances would choose the latter');
    assert.deepEqual(select([[-1,0],[2,0],[2,4],[0,4],[0,0],[-2,0]],[0,0]),[3,4],
      'lowest sum wins even when the window excludes the nearest piece');
    assert.deepEqual(select([[0,0],[3,0],[3,3],[0,3],[0,6],[3,6]],[1.5,3]),[1,2],
      'equal sums with the nearest piece in both windows: keep the earliest window');
  } finally {rig.stop();}
});
check('line_pool_competes_by_distance_with_other_area_fixtures',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});
  const input=candidates([
    f('three','line',{path:[[0,0,4],[3,0,4],[3,3,4],[6,3,4]],facing:'down'}),
    f('competitor','area',{at:[0,2,4-2/12],size_ft:[1,1],facing:'down'})]);
  try {
    const pieces=G.linePieces(input[0].emitter);
    const selected=rig.update(input,[0,0,4-2/12]);
    assert.ok(selected.has(input[1].device),'area closer than the second line piece wins its slot');
    assert.deepEqual(litLineIndices(scene,pieces),[0]);
    rig.update(input,[6,3,4-2/12]);
    assert.deepEqual(litLineIndices(scene,pieces),[1,2]);
  } finally {rig.stop();}
});
check('line_pool_window_ties_and_multiple_lines',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'medium'});
  const input=candidates([
    f('u1','line',{path:[[0,0,4],[3,0,4],[3,3,4],[0,3,4]],facing:'down'}),
    f('u2','line',{path:[[0,0,7],[3,0,7],[3,3,7],[0,3,7]],facing:'down'})]);
  try {
    const first=G.linePieces(input[0].emitter),second=G.linePieces(input[1].emitter);
    rig.update(input,[0,1.5,5.5-2/12]);
    assert.deepEqual(litLineIndices(scene,first),[0,1]);
    assert.deepEqual(litLineIndices(scene,second),[0,1],'lines compete by their pieces rather than the nearest line consuming all slots');
  } finally {rig.stop();}
});
check('glow_corner_spheres_and_palette_sections',async()=>{
  const {createFixtureGlow}=await import(file('static/twin/live/fixture_glow.js'));
  const e=emitted([f('corner','line',{path:[[0,0,4],[3,0,4],[3,11,4]],width_in:1})])[0];
  const scene=new THREE.Scene(),glow=createFixtureGlow(scene,e);
  try {
    const pieces=G.linePieces(e),radius=e.width_in/24*FT;
    const tube=new THREE.TubeGeometry(new THREE.LineCurve3(pieces[0].path[0],pieces[0].path[1]),1,radius,8,false);
    const sphere=new THREE.SphereGeometry(radius,8,4);
    const tubeCount=tube.attributes.position.count,sphereCount=sphere.attributes.position.count;
    tube.dispose();sphere.dispose();
    assert.equal(glow.mesh.geometry.attributes.position.count,pieces.length*tubeCount+sphereCount,'one sphere at the bend, none at straight joins or endpoints');
    const palette=[[255,0,0],[0,255,0],[0,0,255]];
    const {paletteColour}=await import(file('static/twin/live/light_colours.js'));
    glow.update(e.rgb,1,true,palette);
    const colors=glow.mesh.geometry.attributes.color;
    let offset=0;
    pieces.forEach((piece,i)=>{
      const count=tubeCount+(i===1?sphereCount:0);
      const color=new THREE.Color().setRGB(...paletteColour(palette,piece.t).map(v=>v/255),THREE.SRGBColorSpace);
      for(let j=offset;j<offset+count;j++)assert.ok(new THREE.Color().fromBufferAttribute(colors,j).toArray().every((v,k)=>Math.abs(v-color.toArray()[k])<1e-6));
      offset+=count;
    });
    assert.equal(offset,colors.count,'palette sections cover every vertex');
  } finally {glow.stop();}
});
check('plain_fixtures_match_pre_model_resolver_byte_for_byte',()=>{
  assert.equal(JSON.stringify(emitted([{"id": "fixture:point", "shape": "point", "ref": "absolute", "at": [2, 2, 3]}, {"id": "fixture:spot", "shape": "spot", "ref": "absolute", "at": [2, 2, 3], "aim": [1, 1, 0]}, {"id": "fixture:area", "shape": "area", "ref": "absolute", "at": [2, 2, 3], "size_ft": [2, 1]}, {"id": "fixture:line", "shape": "line", "ref": "absolute", "at": [2, 2, 3], "path": [[1, 1, 3], [4, 1, 3]]}])), JSON.stringify([{"id": "fixture:point", "shape": "point", "ref": "absolute", "at": [2, 2, 3], "fixture_id": "fixture:point", "entity_id": "light.test", "device_id": "light.test", "legacy": false, "output_lm": 503, "output_fraction": 0.14285714285714285, "output_lm_share": 36.06946778711484, "cd": 2.870317046506607, "rgb": [255, 80, 20], "brightness": 0.5019607843137255, "on": true, "position": [0.6096, 0.9144000000000001, -0.6096], "range": 18}, {"id": "fixture:spot", "shape": "spot", "ref": "absolute", "at": [2, 2, 3], "aim": [1, 1, 0], "cone_deg": 90, "softness": 0.3, "fixture_id": "fixture:spot", "entity_id": "light.test", "device_id": "light.test", "legacy": false, "output_lm": 503, "output_fraction": 0.14285714285714285, "output_lm_share": 36.06946778711484, "cd": 19.59975077698709, "rgb": [255, 80, 20], "brightness": 0.5019607843137255, "on": true, "position": [0.6096, 0.9144000000000001, -0.6096], "range": 18}, {"id": "fixture:area", "shape": "area", "ref": "absolute", "at": [2, 2, 3], "size_ft": [2, 1], "facing": "down", "normal": [0, 0, -1], "fixture_id": "fixture:area", "entity_id": "light.test", "device_id": "light.test", "legacy": false, "output_lm": 503, "output_fraction": 0.2857142857142857, "output_lm_share": 72.13893557422968, "luminance": 123.58334222460782, "rgb": [255, 80, 20], "brightness": 0.5019607843137255, "on": true, "position": [0.6096, 0.9144000000000001, -0.6096], "range": 18}, {"id": "fixture:line", "shape": "line", "ref": "absolute", "at": [2, 2, 2.8333333333333335], "path": [[1, 1, 2.8333333333333335], [4, 1, 2.8333333333333335]], "facing": "down", "normal": [0, 0, -1], "width_in": 0.5, "fixture_id": "fixture:line", "entity_id": "light.test", "device_id": "light.test", "legacy": false, "output_lm": 503, "output_fraction": 0.42857142857142855, "output_lm_share": 108.20840336134452, "luminance": 2966.0002133905878, "rgb": [255, 80, 20], "brightness": 0.5019607843137255, "on": true, "position": [0.6096, 0.8636, -0.6096], "range": 18}]));
});
check('model_points_turn_on_wall_and_share_entity_output',()=>{
  const frame={anchors:[
    {id:'mount',kind:'mount',at:[0,.2,-.1],dir:[0,0,-1]},
    {id:'up',kind:'light',at:[0,.3,.05],dir:[0,1,0],share:1},
    {id:'down',kind:'light',at:[0,.1,.05],dir:[0,-1,0],share:3,cone_deg:60}]};
  const input=f('model','model',{model:'sconce',mount_normal:[1,0,0],rotation_deg:90,model_frame:frame});
  const before=JSON.stringify(input),rows=emitted([input,f('plain','point')]);
  assert.equal(rows.length,3);assert.equal(JSON.stringify(input),before);
  const [up,down,plain]=rows;
  rows.forEach(e=>{assert.equal(e.entity_id,'light.test');assert.equal(e.device_id,'light.test');});
  assert.deepEqual(rows.map(e=>e.output_fraction),[.125,.375,.5]);
  assert.equal(up.model_fixture_id,input.id);assert.equal(down.model_fixture_id,input.id);
  const nearV=(a,b)=>b.forEach((v,i)=>close(a[i],v));
  nearV(up.at,[2+.15/FT,2-.1/FT,3]);nearV(down.at,[2+.15/FT,2+.1/FT,3]);
  nearV(down.aim,[down.at[0],down.at[1]+10,down.at[2]]);
  assert.equal(down.shape,'spot');assert.equal(down.cone_deg,60);assert.equal(down.softness,.3);
  close(up.cd,up.output_lm_share/(4*Math.PI));close(plain.output_lm_share,503*.5*128/255);
});
check('model_fixture_authored_share_multiplies_light_point_share_including_zero',()=>{
  const model=f('weighted','model',{model:'lamp',share:3,model_frame:{anchors:[
    {id:'a',kind:'light',at:[0,0,0]}, {id:'b',kind:'light',at:[0,1,0]}]}});
  assert.deepEqual(emitted([model,f('plain','point',{share:1})]).map(e=>e.output_fraction),[.375,.375,.25]);
  assert.deepEqual(emitted([{...model,share:0},f('plain','point',{share:1})]).map(e=>e.output_fraction),[0,0,1]);
});
check('missing_model_frame_lights_from_lifted_mount_once',()=>{
  const plan={buildings:[{id:'b',base:2,foundation:{mode:'manual',offset_ft:0},levels:[{id:'L',elevation:3}]}],site:{}};
  const fixture=f('missing','model',{ref:'floor',building:'b',level:'L',model:'missing',model_frame:null,offset_ft:1.5});
  const [row]=resolveEmitters(fixtures([fixture]),reading,plan);
  assert.equal(row.shape,'point');assert.deepEqual(row.at,[2,2,9.5]);assert.equal(row.output_fraction,1);
  assert.equal(row.model_fixture_id,fixture.id);assert.equal(row.fixture_id,fixture.id+'#mount');
});
check('quota_respected_per_type_and_tier',()=>{
  for(const [tier,quota] of Object.entries({low:[4,1,2,0],medium:[8,2,4,1],high:[12,4,8,1],max:[16,6,12,1]})){
    const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier});rig.show(true);
    const input=candidates(Array.from({length:20},(_,i)=>f('p'+i,'point',{at:[i,0,3]})).concat(
      Array.from({length:10},(_,i)=>f('s'+i,'spot',{at:[i,0,3],aim:[i,0,0]})),
      Array.from({length:20},(_,i)=>f('a'+i,'area',{at:[i,0,3],size_ft:[2,1],facing:'down'}))));
    rig.update(input,[0,0,0]);const pools=typed(scene);
    for(const [index,type] of ['point','spot','area'].entries()){
      assert.equal(pools[type].length,quota[index],tier+' '+type);assert.equal(pools[type].filter(l=>l.intensity>0).length,quota[index]);
    }
    assert.equal([...pools.point,...pools.spot].filter(l=>l.castShadow&&l.intensity>0).length,quota[3]);
    assert.ok(pools.area.every(l=>!l.castShadow));rig.stop();assert.equal(scene.children.length,0);
  }
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});rig.show(true);
  const line=candidates([f('rope','line',{path:[[0,0,4],[60,0,4]],width_in:.5,facing:'down'})]);
  const selected=rig.update(line,[0,0,0]);const pool=typed(scene).area;
  assert.equal(pool.filter(l=>l.intensity>0).length,2);assert.ok(selected.has('fixture:rope'));
  for(const light of pool){close(light.width,15*FT);close(light.height,.5/12*FT);close(light.intensity,line[0].emitter.luminance);}
  assert.equal(rig.overflow(),true,'two of four pieces are glow only');rig.stop();
});
check('closest_caster_across_types_and_warm_variants',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'high'});rig.show(true);
  const input=candidates([f('near','spot',{at:[1,0,3],aim:[1,0,0]}),f('far','point',{at:[10,0,3]})]);
  rig.update(input,[0,0,0]);let pools=typed(scene);
  assert.ok(pools.spot[0].castShadow);assert.ok(pools.point.every(l=>!l.castShadow));
  const variants=[];rig.warm(()=>variants.push(pools.spot.some(l=>l.castShadow)?'spot':'point'));
  assert.deepEqual(variants,['point','spot']);assert.ok(pools.spot[0].castShadow,'warm restores the caster variant');
  const identities=Object.values(pools).flat().map(l=>l.uuid);
  rig.update(input,[10,0,0]);assert.ok(pools.point[0].castShadow);assert.ok(pools.spot.every(l=>!l.castShadow));
  rig.update([], [0,0,0]);assert.equal(Object.values(pools).flat().filter(l=>l.castShadow).length,1);
  assert.deepEqual(Object.values(typed(scene)).flat().map(l=>l.uuid),identities);rig.stop();
});
check('spot_targets_aim_with_cone_and_penumbra',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});rig.show(true);
  const input=candidates([f('beam','spot',{at:[2,4,6],aim:[8,10,0],cone_deg:60,softness:.7})]);
  rig.update(input,[0,0,0]);const spot=typed(scene).spot[0];
  close(spot.angle,Math.PI/6);close(spot.penumbra,.7);close(spot.intensity,input[0].emitter.cd);
  assert.deepEqual(spot.target.position.toArray(),[8*FT,0,-10*FT]);assert.equal(spot.target.parent,scene);
  assert.deepEqual(spot.position.toArray(),input[0].emitter.position);
  rig.update(candidates([f('narrow','spot',{aim:[8,10,0],cone_deg:10,share:.1}),f('wide','spot',{aim:[8,10,0],cone_deg:90,share:.9})]),[0,0,0]);
  close(spot.angle,Math.PI/4,'at the same distance prefer output, independently of beam concentration');
  rig.stop();assert.equal(scene.children.length,0);
});
check('area_orientation_dimensions_output_and_line_centres',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});rig.show(true);
  const input=candidates([f('panel','area',{at:[2,4,6],size_ft:[4,2],facing:'up',rotation_deg:30})]);
  rig.update(input,[0,0,0]);const area=typed(scene).area.find(l=>l.intensity>0);
  close(area.width,4*FT);close(area.height,2*FT);close(area.intensity,input[0].emitter.luminance);
  const normal=new THREE.Vector3(0,0,-1).applyQuaternion(area.quaternion),width=new THREE.Vector3(1,0,0).applyQuaternion(area.quaternion);
  assert.ok(normal.distanceTo(new THREE.Vector3(0,1,0))<1e-8);
  assert.ok(width.distanceTo(new THREE.Vector3(Math.cos(Math.PI/6),0,-.5))<1e-8);
  assert.deepEqual(area.position.toArray(),[2*FT,6*FT,-4*FT]);
  const line=candidates([f('run','line',{path:[[0,0,6],[60,0,6]],width_in:.5,facing:'down'})]);
  rig.update(line,[0,0,0]);const lights=typed(scene).area;
  close(lights[0].position.x,7.5*FT);close(lights[1].position.x,22.5*FT);
  for(const l of lights){close(l.position.y,(6-2/12)*FT);assert.ok(new THREE.Vector3(0,0,-1).applyQuaternion(l.quaternion).distanceTo(new THREE.Vector3(0,-1,0))<1e-8);}
  rig.stop();
});
check('bent_line_pieces_face_out_on_every_leg',async()=>{
  const {linePieces,fixtureRotation}=await import(file('static/twin/live/fixture_glow.js'));
  for(const facing of ['out','in','down','up']){
    const e=emitted([f('bend','line',{path:[[0,0,4],[8,0,4],[8,8,4]],width_in:.5,facing})])[0];
    const pieces=linePieces(e);assert.equal(pieces.length,4);
    pieces.forEach((piece,i)=>{
      const direction=i<2?new THREE.Vector3(1,0,0):new THREE.Vector3(0,0,-1);
      const width=new THREE.Vector3(1,0,0).applyQuaternion(piece.rotation);
      const normal=new THREE.Vector3(0,0,-1).applyQuaternion(piece.rotation);
      assert.ok(Math.abs(width.y)<1e-6,`${facing} leg ${i}: width stays horizontal`);
      assert.ok(width.distanceTo(direction)<1e-6,`${facing} leg ${i}: width follows its leg`);
      const right=new THREE.Vector3(-direction.z,0,direction.x);
      const expected=facing==='out'?right:facing==='in'?right.negate():new THREE.Vector3(0,facing==='up'?1:-1,0);
      assert.ok(normal.distanceTo(expected)<1e-6,`${facing} leg ${i}: emitting normal follows its leg`);
      assert.ok(Math.abs(normal.dot(direction))<1e-6);
    });
    const straight=emitted([f('straight','line',{path:[[0,0,4],[16,0,4]],width_in:.5,facing})])[0];
    const original=fixtureRotation(straight);
    for(const piece of linePieces(straight))assert.ok(piece.rotation.angleTo(original)<1e-6,'straight-line frame is unchanged');
  }
});
check('legacy_over_quota_is_not_authored_overflow',()=>{
  const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier:'low'});
  const legacy=Array.from({length:6},(_,i)=>({device:'legacy:'+i,at:[i,0,3],position:new THREE.Vector3(i*FT,3*FT,0),distance:10*FT,intensity:1,rgb:[255,255,255],
    ...(i%2?{emitter:{legacy:true,shape:'point'}}:{})}));
  const authored=candidates([f('panel','area',{size_ft:[2,1],facing:'down'})]);
  try{
    const selected=rig.update([...legacy,...authored],[0,0,0]);
    assert.equal(selected.size,5);assert.ok(selected.has('fixture:panel'));
    assert.equal(rig.overflow(),false,'legacy lamps keep the floor wash');
    const distant=candidates([f('distant','point',{at:[100,0,3]})]);
    rig.update([...legacy,...authored,...distant],[0,0,0]);
    assert.equal(rig.overflow(),true,'a legacy slot can still displace an authored light');
  }finally{rig.stop();}
});
check('glow_strip_follows_path_and_state',async()=>{
  const {createFixtureGlow}=await import(file('static/twin/live/fixture_glow.js'));
  const scene=new THREE.Scene(),rows=emitted([f('rope','line',{path:[[0,0,4],[3,0,4],[3,5,4]],width_in:1}),f('screen','area',{size_ft:[4,2],facing:[0,1,0],rotation_deg:20})]);
  const glow=createFixtureGlow(scene,rows[0]);glow.update(rows[0].rgb,rows[0].brightness,true);
  const mesh=scene.children[0];assert.ok(mesh.isMesh);assert.equal(mesh.material.toneMapped,false);assert.equal(mesh.material.lights,undefined);
  mesh.geometry.computeBoundingBox();const box=mesh.geometry.boundingBox;
  for(const [a,b] of [[box.min.x,0],[box.max.x,3*FT+FT/24],[box.min.z,-5*FT],[box.max.z,FT/24],[box.min.y,(4-2/12)*FT-FT/24],[box.max.y,(4-2/12)*FT+FT/24]])assert.ok(Math.abs(a-b)<1e-6);
  const second=createFixtureGlow(scene,rows[0]);second.update(rows[0].rgb,rows[0].brightness,true);
  assert.equal(scene.children[1].material,mesh.material,'one material per colour bucket');
  glow.update(rows[0].rgb,0,true);assert.equal(mesh.visible,false);assert.equal(scene.children[1].visible,true);
  const panel=createFixtureGlow(scene,rows[1]);panel.update(rows[1].rgb,1,true);assert.equal(scene.children[2].geometry.parameters.width,4*FT);
  const plain=scene.children[2].material.color.clone();
  const hot=createFixtureGlow(scene,rows[1],3);hot.update(rows[1].rgb,1,true);
  assert.notEqual(scene.children[3].material,scene.children[2].material);
  plain.toArray().forEach((v,i)=>assert.ok(Math.abs(scene.children[3].material.color.toArray()[i]-3*v)<.02));
  assert.ok(Math.max(...scene.children[3].material.color.toArray())>1,'a glowing view draws the strip above white');
  hot.stop();
  glow.stop();second.stop();panel.stop();assert.equal(scene.children.length,0);
});
check('line_turn_tolerance_is_pinned',async()=>{
  const {hasMultipleLineRuns}=await import(file('static/twin/live/fixture_geometry.js'));
  const bent=deg=>({shape:'line',path:[[0,0,4],[6,6*Math.tan(deg*Math.PI/180),4],[12,0,4]]});
  assert.equal(hasMultipleLineRuns(bent(.001)),false,'a 0.001 degree wobble stays one straight run');
  assert.equal(hasMultipleLineRuns(bent(.1)),true,'a 0.1 degree bend is a turn');
});
check('glow_strip_draws_every_segment_of_straight_lines',async()=>{
  const {createFixtureGlow}=await import(file('static/twin/live/fixture_glow.js'));
  // Tube (1 x 8 segments) = 18 vertices; no joint spheres on a straight line.
  for(const [path,tubes] of [[[[0,0,4],[6,0,4],[12,0,4]],4],[[[0,0,4],[0,0,4],[12,0,4]],3]]){
    const scene=new THREE.Scene(),row=emitted([f('strip','line',{path,width_in:1})])[0];
    const glow=createFixtureGlow(scene,row);const mesh=scene.children[0];
    assert.equal(mesh.geometry.attributes.position.count,tubes*18,JSON.stringify(path));
    mesh.geometry.computeBoundingBox();const box=mesh.geometry.boundingBox;
    assert.ok(Math.abs(box.min.x)<1e-6&&Math.abs(box.max.x-12*FT)<1e-6,'the tube spans the whole line');
    glow.stop();
  }
});
check('mounted_shapes_state_overflow_and_cleanup',async()=>{
  layout.light_fixtures={'light.a1':[f('rope','line',{path:[[0,0,6],[60,0,6]],facing:'down',width_in:.5}),f('beam','spot',{aim:[4,4,0],cone_deg:50,softness:.2}),f('beam2','spot',{at:[10,2,3],aim:[12,4,0]})]};
  const {view,live}=await mounted('low');
  try{
    live.setMode('lights');const pools=typed(view.scene);assert.equal(pools.spot.filter(l=>l.intensity>0).length,1);assert.equal(pools.area.filter(l=>l.intensity>0).length,2);
    const glows=()=>view.scene.children.filter(o=>o.userData.fixtureGlow);assert.equal(glows().length,1);assert.ok(glows()[0].visible);
    assert.ok(!washShown(view,'A'),'authored overflow is glow only, without the legacy room wash');
    assert.ok(document.getElementById('twin-mode-key').textContent.includes('Some lights are shown as glow only on this tier'));
    states['light.a1'].state='off';await live.refresh();assert.ok(!glows()[0].visible);assert.ok(pools.spot.every(l=>l.intensity===0));
    states['light.a1'].state='on';await live.refresh();assert.ok(glows()[0].visible);
    reachable=false;await live.refresh();assert.ok(!glows()[0].visible);
    reachable=true;await live.refresh();live.setMode('climate');assert.ok(!glows()[0].visible);assert.ok([...pools.point,...pools.spot,...pools.area].every(l=>!l.visible));
  }finally{live.stop();delete layout.light_fixtures;delete layout.light_fixtures_meta;reachable=true;}
  assert.ok(!view.scene.children.some(o=>o.userData.fixtureGlow||o.isLight));
});
check('zero_output_has_no_live_light_or_glow',async()=>{
  layout.light_fixtures={'light.a1':[f('zero','area',{size_ft:[2,1],facing:'up'})]};
  layout.light_fixtures_meta={'light.a1':{output_lm:0}};
  const {view,live}=await mounted('low');
  try{
    live.setMode('lights');assert.ok(typed(view.scene).area.every(l=>l.intensity===0));
    assert.ok(view.scene.children.filter(o=>o.userData.fixtureGlow).every(o=>!o.visible));
    assert.equal(live.lights().find(l=>l.fixture_id==='fixture:zero').intensity,0);
  }finally{live.stop();delete layout.light_fixtures;delete layout.light_fixtures_meta;}
});
check('legacy_point_pool_unchanged',async()=>{
  for(const [tier,count,shadows] of [['low',4,0],['medium',8,0],['high',16,2],['max',16,2]]){
    const scene=new THREE.Scene(),rig=R.createRealLights({scene,tier},{fixtures:false}),pools=typed(scene);
    assert.equal(pools.point.length,count);assert.equal(pools.point.filter(l=>l.castShadow).length,shadows);
    assert.equal(pools.spot.length,0);assert.equal(pools.area.length,0);rig.stop();
  }
  const {view,live}=await mounted('low');try{
    live.setMode('lights');const points=typed(view.scene).point;assert.equal(points.length,4);
    assert.deepEqual(realSet(live),['a1','a2','a3','a4']);
    for(const id of realSet(live)){const light=lampAt(view,id);assert.ok(light,id);close(light.intensity,row(live,id).intensity*40);}
    assert.equal(typed(view.scene).spot.length,0);assert.equal(typed(view.scene).area.length,0);
  }finally{live.stop();}
});
check('pit_only_house_keeps_legacy_profile_at_every_tier',async()=>{
  for(const tier of ['low','medium','high','max']) {
    const baseline=makeView(tier),a=await mountLive(baseline,{api});
    const profile=v=>Object.values(typed(v.scene)).map(pool=>[pool.length,pool.filter(l=>l.castShadow).length]);
    const expected=profile(baseline);a.stop();
    const view=makeView(tier);view.plan.site={fire_pit:[{id:'pit',at:[8,5],radius:2,fuel:'gas',entity:'switch.fire'}]};
    states['switch.fire']={state:'on'};
    const live=await mountLive(view,{api});
    try {
      assert.deepEqual(profile(view),expected,tier);
      assert.ok(live.lights().find(l=>l.device==='object:fire_pit:pit').intensity>0,'pit still resolves and emits');
    } finally {live.stop();delete states['switch.fire'];}
  }
});
""" + BASE[BASE.index('let passed = 0;'):]

if __name__ == '__main__':
    main_geometry = subprocess.check_output(['git', 'show', '8203eaff:chauffeur/static/twin/live/fixture_geometry.js'], cwd=harness.ROOT, encoding='utf-8')
    harness.DRIVER = 'const mainGeometry = ' + json.dumps(main_geometry) + ';\n' + DRIVER
    sys.exit(1 if run() else 0)
