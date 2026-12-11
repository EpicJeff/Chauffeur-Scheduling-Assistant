"""Pure yard sound sources use the visual drivers and resolved lot geometry."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const {soundSources}=await import(file('static/twin/sound/sources.js'));
const square=(x,y,n)=>[[x,y],[x+n,y],[x+n,y+n],[x,y+n]];
const sources=(p,states={},stale=false,weather={},options={})=>soundSources(p,states,stale,weather,{seconds:0,low:true,drivers:new Map(),...options});
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
await test('every authored effect kind, point/line placement and size',()=>{
 const types=['waterfall','sheer','fountain','deck_jet','spa_jet','bubbler','fire','steam','mist'];
 const p={effect_fixtures:types.map((type,i)=>({id:type,type,ref:'absolute',at:[i,0,2],strength:.4}))};
 const rows=sources(p);assert.deepEqual(rows.map(r=>r.type),types);
 for(const [i,r] of rows.entries()){near(r.t,.4);assert.deepEqual(r.at,[i,0,2]);assert.ok(r.size_ft>0);}
 p.effect_fixtures=[{id:'line',type:'waterfall',shape:'line',ref:'absolute',facing:'up',path:[[0,0,3],[0,10,3],[20,10,3]]}];
 const line=sources(p);assert.equal(line.length,4);assert.deepEqual(line.map(r=>r.at),[[0,0,3+1/12],[0,10,3+1/12],[10,10,3+1/12],[20,10,3+1/12]]);
 assert.equal(new Set(line.map(r=>r.id)).size,4);
});
await test('switch, sensor, stale and easing share the effect driver',()=>{
 const p={effect_fixtures:[{id:'jet',type:'fountain',ref:'absolute',at:[0,0,0],entity:'switch.jet',sensor:'sensor.flow',sensor_min:0,sensor_max:100}]};
 const states={'switch.jet':{state:'on'},'sensor.flow':{state:'50'}};
 near(sources(p,states)[0].t,.5);assert.equal(sources(p,states,true).length,0);
 assert.equal(sources(p,{'switch.jet':{state:'off'}}).length,0);assert.equal(sources(p,{}).length,0);
 const drivers=new Map(),opts={drivers,low:false};sources(p,states,false,{},opts);
 states['switch.jet'].state='off';sources(p,states,false,{}, {...opts,seconds:1});
 near(sources(p,states,false,{}, {...opts,seconds:1.5})[0].t,.25);
 assert.equal(sources(p,states,false,{}, {...opts,seconds:2}).length,0);assert.equal(drivers.size,1);
});
await test('pool and spa drive levels, pump nearest house and water height',()=>{
 const p={buildings:[{position:[0,0],levels:[{id:'L',elevation:0,ceiling:8,outline:square(0,0,10)}]}],site:{pool:{id:'pool',polygon:square(20,0,10),elevation:.12,drive:{strength:.6},features:[{id:'spa',kind:'spa',mode:'raised',height:2,polygon:square(22,2,3),drive:{strength:.3}}]}}};
 const rows=sources(p);assert.deepEqual(rows.map(r=>r.type),['pump','pool_surface','pump','pool_surface']);
 near(rows[0].t,.6);near(rows[2].t,.3);assert.deepEqual(rows[0].at,[20,0,0]);assert.deepEqual(rows[1].at,[25,5,-.25]);
 assert.ok(rows[3].at[2]>rows[1].at[2]);
 p.site.pool.drive={entity:'switch.pump'};assert.equal(sources(p,{},true).filter(r=>r.id.includes('pool:pool:')).length,0);
});
await test('wood and gas pits follow emission availability and brightness',()=>{
 const p={site:{fire_pit:[{id:'wood',at:[0,0],entity:'light.pit'},{id:'gas',at:[10,0],fuel:'gas',entity:'switch.gas'}]}};
 const states={'light.pit':{state:'on',attributes:{brightness:128}},'switch.gas':{state:'on'}};
 const rows=sources(p,states);assert.deepEqual(rows.map(r=>r.type),['fire','gas_fire']);assert.ok(rows[0].t>0&&rows[0].t<1);near(rows[1].t,1);
 assert.equal(sources(p,states,true).length,0);assert.equal(sources(p,{}).length,0);
});
await test('rain/mix/hail, dry snow, wind clamp and gust fallback',()=>{
 for(const precip of ['rain','mix','hail']){const r=sources({}, {},true,{precip,rate:.7,windMps:30});assert.deepEqual(r.map(s=>s.type),['rain','wind']);near(r[0].t,.7);near(r[1].t,1);near(r[1].gust,.5);assert.equal(r[0].at,null);}
 assert.equal(sources({}, {},false,{precip:'snow',rate:1,windMps:0}).length,0);
});
await test('a replaced plan and removed fixtures retire cached drivers',()=>{
 const drivers=new Map();sources({effect_fixtures:[{id:'f',type:'fire',at:[1,2,3],ref:'absolute'}]}, {},false,{}, {drivers});
 assert.equal(drivers.size,1);assert.equal(sources({}, {},false,{}, {drivers}).length,0);assert.equal(drivers.size,0);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
