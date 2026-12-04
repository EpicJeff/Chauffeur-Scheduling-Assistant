"""Offline stairwell geometry and real generator batching, with optional --read export."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_twin_untouched_house_js import COMMON
from test_twin_flat_ceilings_js import owner_plan
from twin_editor_dom import run_node

DRIVER = COMMON + r"""
const {flatCeilingPatches, stairwellSoffit, stairHoleEdges} = await import(file('static/twin/twin_ceilings.js'));
const {cutPolygons} = await import(file('static/twin/pool_features.js'));
const near=(a,b,e=.0001)=>assert.ok(Math.abs(a-b)<e,`${a} != ${b}`);
const tris=positions=>Array.from({length:positions.length/9},(_,i)=>[0,3,6].map(j=>positions.slice(i*9+j,i*9+j+3)));
const area=positions=>tris(positions).reduce((s,[a,b,c])=>s+Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2,0);
const area3D=positions=>tris(positions).reduce((sum,[a,b,c])=>sum+new THREE.Vector3(...b).sub(new THREE.Vector3(...a)).cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).length()/2,0);
const flatten=patches=>[...patches.values()].flat();
const hole=[[2,5.5],[14,5.5],[14,2.5],[2,2.5]];
const stair={id:'stair',level:'L1',to_level:'L2',from:[2,4],to:[14,4],width:3,rise_to:9,risers:15,state:'settled'};
const roof={group:'roof',positions:[0,0,25,20,0,25,20,20,25,0,0,25,20,20,25,0,20,25]};
function fixtureStair(){
 const b=building('a');b.base=0;b.porches=[];b.openings=[];b.fixtures=[];
 b.levels=[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,20)}, {id:'L2',elevation:9,ceiling:9,outline:square(0,0,20)}];
 b.walls=['L1','L2'].flatMap(level=>square(0,0,20).map((from,i,p)=>({id:level+'w'+i,level,from,to:p[(i+1)%4],height:9,thickness:.5,exterior:true,state:'settled'})));
 b.rooms=[{id:'r1',level:'L1',polygon:square(0,0,20),state:'settled'},
 {id:'r2',level:'L2',polygon:[[0,0],[20,0],[20,20],[0,20],[0,5.5],[14,5.5],[14,2.5],[0,2.5]],state:'settled'}];
 b.roof.sections=[{id:'roof',kind:'gable',rect:[0,0,20,20],plate:18,pitch:6,ridge:'y',overhang:1,level:'L2'}];
 b.stairs=[structuredClone(stair)];return {buildings:[b],materials:{},site:{}};
}
registerHooks({resolve(spec,ctx,next){if(spec==='without-stair-ceilings')return {url:file('static/twin/twin_generator.js')+'?without-stair-ceilings',shortCircuit:true};return next(spec,ctx);},
 load(url,ctx,next){if(!url.endsWith('?without-stair-ceilings'))return next(url,ctx);
 const r=next(url.split('?')[0],ctx);assert.ok(r.source.includes('// Stairwell ceilings begin'));
 return {...r,source:r.source.replace(/\/\/ Stairwell ceilings begin[\s\S]*?\/\/ Stairwell ceilings end/,'')};}});
const old=await import('without-stair-ceilings');
function positionsFor(out,id,bid=null,kind='stair'){const result=[];out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31)||o.userData.part!=='ceiling')return;
 const pos=o.geometry.attributes.position;
 for(const r of o.userData.snapRanges||[])if(r.pieceId===id&&r.kind===kind&&(!bid||r.buildingId===bid))for(let i=r.start;i<r.start+r.count;i++)result.push(pos.getX(i),-pos.getZ(i),pos.getY(i));
 });return result;}
function counts(out){const m=rendered(out);return {draws:m.length,ceilingDraws:m.filter(o=>o.userData.part==='ceiling').length,materialCount:new Set(m.map(o=>o.material.uuid)).size,materials:[...new Set(m.map(o=>o.material.name))].sort()};}
await test('flat_patch_area_line_and_room_overlap',()=>{
 const p=flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[],fallbackGroup:'roof'}));near(area(p),36,.01);
 for(const t of tris(p))for(const v of t)near(v[2],18);
 const covered=flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[hole],fallbackGroup:'roof'}));assert.equal(covered.length,0);
 near(area(flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[square(2,2.5,6,3)],fallbackGroup:'roof'}))),18,.01);
});
await test('flat_patch_follows_low_roof_and_closes_steps',()=>{
 const low={group:'roof',positions:[0,0,14,20,0,24,20,20,24,0,0,14,20,20,24,0,20,14],offset:0};
 const p=flatten(flatCeilingPatches({polygon:hole},[low],18,{fallbackGroup:'roof'}));near(area(p),36,.01);
 for(const t of tris(p))for(const v of t)near(v[2],Math.min(18,14+v[0]/2));
});
await test('sloped_endpoints_constant_clearance_rotated_width_and_closures',()=>{
 for(const [from,to] of [[[2,4],[14,4]],[[4,2],[4,14]],[[2,2],[10.485281374,10.485281374]]]){
 const s={...stair,from,to};const result=stairwellSoffit(s,9,18,8.2);
 near(area(result.soffit),36,.01);assert.ok(result.sides.length&&result.foot.length);
 near(area3D(result.sides),2*12*((9+18)/2-8.2),.01);near(area3D(result.foot),3*(9-8.2),.01);
 const dx=to[0]-from[0],dy=to[1]-from[1],len2=dx*dx+dy*dy;
 for(const t of tris(result.soffit))for(const v of t){const u=((v[0]-from[0])*dx+(v[1]-from[1])*dy)/len2;near(v[2],9+9*u);}
 for(let i=0;i<5;i++){
 const u=i/4,point=[from[0]+dx*u,from[1]+dy*u];
 const triangle=tris(result.soffit).find(t=>{const signs=t.map((a,j)=>{const b=t[(j+1)%3];return (b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]);});return signs.every(v=>v>=-1e-6)||signs.every(v=>v<=1e-6);});assert.ok(triangle);
 const [a,b,c]=triangle,den=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const v=((point[0]-a[0])*(c[1]-a[1])-(point[1]-a[1])*(c[0]-a[0]))/den;
 const w=((b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]))/den;
 const nosing=9*u+9/stair.risers;
 near(a[2]+v*(b[2]-a[2])+w*(c[2]-a[2])-nosing,9-9/stair.risers);
 }
 const faces=[...tris(result.sides),...tris(result.foot)];
 for(const t of tris(result.soffit))for(const v of t)assert.ok(faces.some(t=>t.some(p=>p.every((n,i)=>Math.abs(n-v[i])<.01))),'soffit edge closed');
 assert.ok(faces.flat().some(p=>Math.abs(p[2]-8.2)<.01));
 }
 const unequal=stairwellSoffit(stair,8,19,8.2);assert.ok(unequal.sides.every(Number.isFinite));
 near(Math.min(...tris(unequal.soffit).flat().map(p=>p[2])),8);near(Math.max(...tris(unequal.soffit).flat().map(p=>p[2])),19);
});
await test('floor_cut_edges_cover_thickness_and_face_hole_for_both_windings',()=>{
 for(const poly of [hole,[...hole].reverse()]){
 const p=stairHoleEdges(poly,8.2,9);assert.equal(tris(p).length,8);
 for(let edge=0;edge<4;edge++){
 const ts=tris(p).slice(edge*2,edge*2+2),a=poly[edge],b=poly[(edge+1)%4];
 for(const xy of [a,b])for(const z of [8.2,9])assert.ok(ts.flat().some(v=>Math.hypot(v[0]-xy[0],v[1]-xy[1],v[2]-z)<.01));
 for(const [a,b,c] of ts){const normal=[(b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]),(b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2])];
 assert.ok(normal[0]*(8-a[0])+normal[1]*(4-a[1])>0,'normal faces hole');}
 }
 }
});
await test('generator_stair_patch_room_overlap_sloped_and_no_upper_footprint',async()=>{
 const p=fixtureStair();let out=await build(p),pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(pos.length);
 for(const v of tris(pos).flat())if(v[2]>10)near(v[2],18);
 p.buildings[0].rooms[1].polygon=square(0,0,20);out=await build(p);near(area(positionsFor(out,'stair')),0,.01);
 p.buildings[0].stairs[0].ceiling='sloped';out=await build(p);near(area(positionsFor(out,'stair')),36,.01);
 p.buildings[0].stairs[0].ceiling='flat';p.buildings[0].levels[1].outline=square(16,16,4);p.buildings[0].rooms[1].polygon=square(16,16,4);
 p.buildings[0].walls=p.buildings[0].walls.filter(w=>w.level==='L1');out=await build(p);pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(tris(pos).flat().some(v=>v[2]>18.1),'vaulted opening follows roof');
 p.buildings[0].levels.pop();p.buildings[0].rooms.pop();delete p.buildings[0].stairs[0].to_level;
 out=await build(p);pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(tris(pos).flat().some(v=>v[2]>18.1),'no target storey uses roof underside');
});
await test('generator_low_roof_caps_flat_patch_and_every_crossed_floor_has_edges',async()=>{
 const p=fixtureStair(),b=p.buildings[0];b.roof.sections[0].plate=11;b.roof.sections[0].ridge='x';
 let out=await build(p),pos=positionsFor(out,'stair');near(area(pos),36,.01);
 const depth=.25*Math.hypot(1,.5)+.02;
 for(const t of tris(pos).filter(t=>area(t.flat())>1e-8))for(const v of t)near(v[2],Math.min(18,11+.5*Math.min(v[1],20-v[1])-depth));
 const multi=fixtureStair(),mb=multi.buildings[0];
 mb.levels.push({id:'L3',elevation:18,ceiling:9,outline:square(0,0,20)});
 mb.rooms.push({id:'r3',level:'L3',polygon:structuredClone(mb.rooms[1].polygon),state:'settled'});
 mb.stairs[0].rise_to=18;mb.stairs[0].to_level='L3';mb.stairs[0].to=[20,4];
 mb.roof.sections[0].plate=27;mb.roof.sections[0].level='L3';
 out=await build(multi);pos=positionsFor(out,'stair');
 const vertical=tris(pos).filter(t=>area(t.flat())<1e-8);
 for(const floor of [9,18])for(const z of [floor-.8,floor])assert.ok(vertical.flat().some(v=>Math.abs(v[2]-z)<.01),`floor ${floor} closed to ${z}`);
});
await test('household_and_owner_batches_and_materials_unchanged',async()=>{
 for(const [name,p] of [['fixture',fixtureStair()],['household',input.household],['owner',input.owner]]){
 if(!p){console.log('SKIP owner export absent; pass --read');continue;}
 const before=counts(await build(p,kit(),old)),out=await build(p),after=counts(out);
 console.log(JSON.stringify({name,before,after}));assert.deepEqual(after,before,'no extra draws or material names');
 const sloped=structuredClone(p);for(const b of sloped.buildings)for(const s of b.stairs||[])s.ceiling='sloped';
 const slopedCounts=counts(await build(sloped));console.log(JSON.stringify({name,sloped:slopedCounts}));
 assert.deepEqual(slopedCounts,before,'sloped ceilings keep the existing draw/material budget');
 let eligible=0,closed=0;
 for(const b of p.buildings)for(const s of b.stairs||[]){
 const pos=positionsFor(out,s.id,b.id);assert.ok(pos.every(Number.isFinite));
 const upper=b.levels.find(l=>l.id===s.to_level)||b.levels.find(l=>Math.abs(l.elevation-s.rise_to)<1e-5);
 const {stairOpening}=await import(file('static/twin/twin_ceilings.js'));
 const opening=stairOpening(s);
 const roomPositions=(b.rooms||[]).filter(r=>r.level===upper?.id).flatMap(r=>positionsFor(out,r.id,b.id,'room'));
 // A retained low roof can already close part of a legacy stair below its
 // authored head height. Count those actual upstairs ceiling faces too.
 const overhead=tris([...pos,...roomPositions]).filter(t=>area(t.flat())>1e-8).map(t=>t.map(v=>v.slice(0,2)));
 const missing=cutPolygons(opening,overhead).reduce((sum,poly)=>sum+Math.abs(poly.reduce((s,a,i)=>{const q=poly[(i+1)%poly.length];return s+a[0]*q[1]-a[1]*q[0];},0))/2,0);
 eligible++;if(missing<.01)closed++;
 console.log(JSON.stringify({fixture:name,stair:eligible,closureArea:area(pos),roomArea:area(roomPositions),missing,rise:s.rise_to,height:pos.length?[Math.min(...tris(pos).flat().map(v=>v[2])),Math.max(...tris(pos).flat().map(v=>v[2]))]:null}));
 assert.ok(missing<.01,`${name} building stair has ${missing} sq ft without an overhead closure`);
 }
 console.log(`${name}: stair openings with closure=${closed}, generated=${eligible}, stored stairs=${p.buildings.reduce((n,b)=>n+(b.stairs||[]).length,0)}`);
 if(name==='owner')assert.ok(closed>0,'owner building stairs closed');
 if(name==='fixture'){
 const explicit=structuredClone(p);explicit.buildings[0].stairs[0].ceiling='flat';assert.deepEqual(signature(out),signature(await build(explicit)));
 explicit.buildings[0].stairs[0].ceiling='sloped';assert.deepEqual(counts(await build(explicit)),before);
 }
 }
});
await test('porch_and_open_air_target_unchanged',async()=>{
 for(const kind of ['porch','open_air']){
 const p=fixtureStair();p.buildings[0].levels[1].kind=kind;
 assert.deepEqual(signature(await build(p)),signature(await build(p,kit(),old)));
 }
 const p=fixtureStair();p.buildings[0].rooms[1].kind='porch';p.buildings[0].porches=[{id:'porch',level:'L2',floor:9,polygon:square(0,0,20)}];
 assert.deepEqual(signature(await build(p)),signature(await build(p,kit(),old)));
});
finish();
"""


def owner_with_finishes(path):
    """Keep structural finish references, without forwarding labels or assets."""
    plan = owner_plan(path)
    raw = json.loads(path.read_text(encoding='utf-8-sig'))
    model = raw.get('model', raw)

    def reference(value):
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if k in ('id', 'color', 'uv')}

    def finishes(target, source):
        if isinstance(source.get('materials'), dict):
            target['materials'] = {role: reference(ref) for role, ref in source['materials'].items()}
        for field in ('ceiling_material', 'floor_material', 'wall_material'):
            if isinstance(source.get(field), dict):
                target[field] = reference(source[field])

    finishes(plan, model)
    for building in plan['buildings']:
        source = next(b for b in model['buildings'] if b['id'] == building['id'])
        finishes(building, source)
        for field in ('levels', 'rooms', 'walls', 'stairs'):
            sources = {p['id']: p for p in source.get(field, [])}
            for piece in building.get(field, []):
                finishes(piece, sources.get(piece.get('id'), {}))
    return plan


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--read', type=Path)
    args = parser.parse_args()
    household = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    owner = owner_with_finishes(args.read) if args.read and args.read.is_file() else None
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'household': household, 'owner': owner}, timeout=240)
    print(output)
    sys.exit(code if code is not None else 1)
