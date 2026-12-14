"""Pure yard sound sources use the visual drivers and resolved lot geometry."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const {soundSources}=await import(file('static/twin/sound/sources.js'));
const {musicSources}=await import(file('static/twin/sound/music_sources.js'));
await test('music position refreshes tolerate a browser clock ten seconds behind HA',()=>{
 const p={},layout={markers:[{entity_id:'media_player.song',at:[0,0,4]}]};let now=100000;
 const a={media_title:'Song',media_position:20,media_position_updated_at:new Date(now+10000).toISOString()};
 const states={'media_player.song':{state:'playing',attributes:a}};
 const read=()=>{const rows=[];musicSources(p,layout,states,false,rows,null,()=>now);return rows[0].version;};
 const version=read();
 for(let i=0;i<2;i++){
  for(let second=0;second<9;second++){now+=1000;assert.equal(read(),version,'between refreshes');}
  now+=1000;a.media_position+=10;a.media_position_updated_at=new Date(now+10000).toISOString();
  assert.equal(read(),version,'routine ten second refresh');
 }
 now+=1000;a.media_position+=9;a.media_position_updated_at=new Date(now+10000).toISOString();
 assert.equal(read(),version+1,'a real eight second forward jump still renews');
 assert.equal(read(),version+1,'one renewal per jump');
});
await test('music position jumps renew, normal extrapolation and missing fields do not',()=>{
 const p={},layout={markers:[{entity_id:'media_player.song',at:[0,0,4]}]};let now=100000;
 const a={media_title:'Song',media_position:20,media_position_updated_at:new Date(now).toISOString()};
 const states={'media_player.song':{state:'playing',attributes:a}};
 const read=()=>{const rows=[];musicSources(p,layout,states,false,rows,null,()=>now);return rows[0].version;};
 const version=read();now+=2000;assert.equal(read(),version);
 a.media_position=22;a.media_position_updated_at=new Date(now).toISOString();assert.equal(read(),version);
 now+=1000;a.media_position=33;a.media_position_updated_at=new Date(now).toISOString();assert.equal(read(),version+1);
 assert.equal(read(),version+1,'one jump produces one renewal');
 now+=1000;a.media_position=24;a.media_position_updated_at=new Date(now).toISOString();assert.equal(read(),version+2,'backwards jump');
 delete a.media_position;now+=1000;assert.equal(read(),version+2);
 a.media_position=1000;delete a.media_position_updated_at;assert.equal(read(),version+2);
 a.media_position_updated_at='invalid';assert.equal(read(),version+2);
});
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
await test('cached sources reuse output rows and weather rows across frames without leaking driver internals',()=>{
 const p={effect_fixtures:[{id:'line',type:'waterfall',shape:'line',ref:'absolute',path:[[0,0,2],[20,0,2]]}],site:{pool:{id:'pool',polygon:square(20,0,10),drive:{strength:.6}}}};
 const drivers=new Map(),opts={drivers,low:true},weather={precip:'rain',rate:.7,windMps:3};
 const first=sources(p,{},false,weather,opts),refs=new Map(first.map(r=>[r.id,r]));
 let calls=0;const entry=drivers.get('effect:line'),update=entry.drive.update;entry.drive.update=(...args)=>{calls++;return update(...args);};
 const next=sources(p,{},false,{...weather,rate:.4}, {...opts,seconds:1});assert.equal(calls,1,'one driver update for all line points');assert.equal(next,first,'reuse candidate output array');
 for(const row of next){assert.equal(row,refs.get(row.id));assert.equal('d' in row,false);assert.equal('pit' in row,false);}
 near(next.find(r=>r.type==='rain').t,.4);sources(p,{},false,{},opts);
 const restored=sources(p,{},false,weather,opts);assert.equal(restored.find(r=>r.type==='rain'),refs.get('weather:rain'));
});
await test('layout fans and live machines append to yard sources; quiet rows are skipped',()=>{
 const fan={device_id:'f',kind:'fan',entity_id:'fan.f',at:[2,3,4],yard:true};
 const p={},layout={devices:[fan],markers:[fan]},states={'fan.f':{state:'on'}};
 const machines=[{id:'mower:m',type:'mower',at:[5,6,0],t:1,size_ft:1,indoor:false},
  {id:'garage:b:o',type:'garage_door',at:[0,0,0],t:.001,size_ft:8,indoor:false},
  {id:'quiet',type:'mower',t:0}];
 const rows=sources(p,states,false,{}, {layout,machines});assert.deepEqual(rows.map(r=>r.type),['fan','mower']);
 assert.equal(rows[1],machines[0]);assert.equal(sources(p,states,true,{}, {layout,machines}).length,1);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
