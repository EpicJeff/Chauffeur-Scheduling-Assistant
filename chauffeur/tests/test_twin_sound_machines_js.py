"""Machine sounds share live placement and climate policy; rows stay cached."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
globalThis.zoneResolves=0;
registerHooks({load(url,ctx,next){const result=next(url,ctx);
 if(url===file('static/twin/live/climate.js'))return {...result,source:String(result.source).replace(
  'export function resolveClimateZones(layout, states, stale = false) {',
  'export function resolveClimateZones(layout, states, stale = false) { globalThis.zoneResolves++;')};
 return result;}});
const {machineSources}=await import(file('static/twin/sound/machines.js'));
const {markerLotPoint}=await import(file('static/twin/live/marker_position.js'));
const square=(x,y,n)=>[[x,y],[x+n,y],[x+n,y+n],[x,y+n]];
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const plan={revision:1,buildings:[{id:'b',position:[20,30],rotation:90,base:2,
 levels:[{id:'L',elevation:10,ceiling:9}],rooms:[
 {id:'r',level:'L',polygon:square(0,0,4)}, {id:'s',level:'L',polygon:square(4,0,4),floor_offset_ft:1}]}]};
const fan={device_id:'f',entity_id:'fan.f',kind:'fan',building:'b',level:'L',at:[18,32,18],placed:true};
const layout={devices:[fan,{entity_id:'climate.c',placed:true,building:'b',level:'L',room:'r'}],markers:[fan],
 rooms:[{building:'b',level:'L',room:'r'},{building:'b',level:'L',room:'s'}]};
const states={'fan.f':{state:'on',attributes:{percentage:40}},'climate.c':{state:'heat',attributes:{hvac_action:'heating'}}};
const out=[],read=(p=plan,l=layout,s=states,stale=false)=>{out.length=0;machineSources(p,l,s,stale,out);return out;};
await test('fan uses the exact live marker point, percentage, off and stale',()=>{
 const f=read().find(r=>r.type==='fan');assert.deepEqual(f.at,markerLotPoint(plan,fan));near(f.t,.4);
 assert.equal(f.indoor,true);assert.equal(f.size_ft,1);
 for(const value of [0,undefined,'50',-1]){states['fan.f'].attributes.percentage=value;near(read().find(r=>r.type==='fan').t,1);}
 states['fan.f'].state='off';assert.equal(read().some(r=>r.type==='fan'),false);
 states['fan.f'].state='on';assert.equal(read(plan,layout,states,true).length,0);
 assert.equal(read(plan,layout,{}).length,0);
 assert.equal(read(plan,{devices:[{entity_id:'fan.unplaced',kind:'fan'}]}, {'fan.unplaced':{state:'on'}}).length,0);
});
await test('HVAC uses resolved zone rooms, transformed polygon centroids and ceilings',()=>{
 const rows=read().filter(r=>r.type==='hvac');assert.deepEqual(rows.map(r=>r.id),['hvac:b:r','hvac:b:s']);
 for(const [i,r] of rows.entries()){near(r.at[0],18);near(r.at[1],32+i*4);near(r.at[2],20.5);
  assert.deepEqual(r.level,{building:'b',level:'L'});assert.equal(r.indoor,true);assert.equal(r.t,1);}
 states['climate.c'].attributes.hvac_action='cooling';assert.equal(read().filter(r=>r.type==='hvac').length,2);
 for(const action of ['idle','off']){states['climate.c'].attributes.hvac_action=action;assert.equal(read().some(r=>r.type==='hvac'),false);}
 states['climate.c'].attributes.hvac_action='heating';states['climate.c'].state='off';assert.equal(read().some(r=>r.type==='hvac'),false);
 states['climate.c'].state='heat';
 const scoped={...layout,climate_zones:{'climate.c':{scope:'rooms',rooms:[],except:[]}}};
 assert.deepEqual(read(plan,scoped).filter(r=>r.type==='hvac').map(r=>r.id),['hvac:b:r']);
});
await test('a combined light and fan reads the first fan entity and keeps device identity and marker',()=>{
 const device={...fan,device_id:'combo',entity_id:'light.combo',kind:'light',entities:['light.combo','fan.combo','fan.other']};
 const marker={...device,at:[19,33,18]};
 const l={devices:[device],markers:[marker]},s={'light.combo':{state:'off'},'fan.combo':{state:'on',attributes:{percentage:65}},'fan.other':{state:'on'}};
 const row=read(plan,l,s)[0];assert.equal(row.id,'fan:combo');assert.equal(row.device_id,'combo');
 assert.deepEqual(row.at,markerLotPoint(plan,marker));near(row.t,.65);
 s['fan.combo'].state='off';assert.equal(read(plan,l,s).length,0);
 s['fan.combo'].state='on';s['fan.combo'].stale=true;assert.equal(read(plan,l,s).length,0);
});
await test('unchanged frames reuse rows and positions; state pushes retain geometry',()=>{
 const refs=new Map(read().map(r=>[r.id,r])),positions=new Map(out.map(r=>[r.id,r.at]));
 const resolves=zoneResolves;
 for(let i=0;i<50;i++)for(const row of read()){assert.equal(row,refs.get(row.id));assert.equal(row.at,positions.get(row.id));}
 assert.equal(zoneResolves,resolves,'no allocating climate resolve on unchanged frames');
 states['fan.f']={state:'on',attributes:{percentage:70}};near(read().find(r=>r.type==='fan').t,.7);
 assert.equal(out.find(r=>r.type==='fan'),refs.get('fan:f'));
 const revised={...layout,markers:[{...fan,at:[19,32,18]}]};assert.notEqual(read(plan,revised)[0],refs.get('fan:f'));
 const old=out[0];plan.revision++;assert.notEqual(read(plan,revised)[0],old);
});
await test('inferred HVAC action follows mutable thermostat inputs and per-entity stale',()=>{
 const state=states['climate.c'];state.attributes={current_temperature:66,temperature:70};state.state='heat';
 assert.equal(read().filter(r=>r.type==='hvac').length,2);
 state.attributes.current_temperature=72;assert.equal(read().some(r=>r.type==='hvac'),false);
 state.attributes.current_temperature=66;assert.equal(read().filter(r=>r.type==='hvac').length,2);
 state.stale=true;assert.equal(read().some(r=>r.type==='hvac'),false);delete state.stale;
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
