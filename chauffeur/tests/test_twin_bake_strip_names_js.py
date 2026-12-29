"""Named strip reasons and the missing-bake viewer message through real runtime entry points."""
import sys
import test_twin_bake_runtime_js as R

DRIVER = R.RUNTIME_SETUP + r"""
const {staleLightStatus}=await import(file('static/twin/bake/runtime.js'));
const output=d=>d.host.querySelectorAll('output')[0];
const opts=extra=>({mode:'manual',display:false,poll:0,host:new Node('div'),view:{round:42},...extra});
const ready=d=>until(()=>/^Lighting /.test(output(d)?.textContent),'editor ready');
await check('one_two_and_three_named_lights_and_grid_reasons',async()=>{
 const names=new Map([['one','Fire pit'],['two','Porch']]),reasons=new Map([['one','model shadows changed'],['two','page damaged']]);
 assert.deepEqual(staleLightStatus([],names,reasons),{text:'Lighting out of date',title:''});
 assert.deepEqual(staleLightStatus(['one'],names,reasons),{text:'Lighting out of date: Fire pit (model shadows changed)',title:''});
 assert.equal(staleLightStatus(['one','two'],names,reasons).text,'Lighting out of date: Fire pit (model shadows changed), Porch (page damaged)');
 assert.deepEqual(staleLightStatus(['one','two','fallback'],names,reasons),{text:'Lighting out of date: 3 lights',title:'Fire pit (model shadows changed)\nPorch (page damaged)\nfallback (inputs changed)'});
 assert.equal(staleLightStatus(['one'],names,new Map([['one','grid out of date']]),true).text,'Lighting grid out of date: Fire pit (grid out of date)');
 const markers=[{...k1,name:'Kitchen ceiling'},{...k2,name:'Kitchen trim'},{...h1,name:'Hall'},{...c1,name:'Changing room'}];
 const d=await context('high',null,markers,opts());
 try{
  await ready(d);assert.equal(output(d).textContent,'Lighting out of date: 4 lights');
  assert.equal(output(d).title,'Kitchen ceiling (never baked)\nKitchen trim (never baked)\nHall (never baked)\nChanging room (never baked)');
  await d.controller.start();const m=d.server.manifests.get(d.controller.state().key);
  m.lights.k1.occluders='old-shadow';await d.controller.refresh();
  assert.equal(output(d).textContent,'Lighting out of date: Kitchen ceiling (model shadows changed)');assert.equal(output(d).title,'');
  m.lights.k1.occluders=d.controller.packing().entries.k1.occluders;
  delete m.lights.k2.gridRule;await d.controller.refresh();
  assert.equal(output(d).textContent,'Lighting grid out of date: Kitchen trim (grid out of date)');
  d.view.round=43;await d.controller.refresh();assert.equal(output(d).textContent,'Lighting out of date since your edits');
 }finally{d.controller.stop();}
});
await check('yard_object_light_ids_use_their_own_plan_names',async()=>{
 const plan=structuredClone(job.plan);
 plan.site={...plan.site,furniture:[{id:'yard-lamp',name:'Patio lamp'}],
  fire_pit:{id:'pit',name:'Fire pit',at:[...k1.at.slice(0,2)],radius:2},
  yard_rooms:[...(plan.site?.yard_rooms || []),{id:'yard-lamp',name:'Patio room',polygon:[[0,0],[4,0],[4,4],[0,4]]}]};
 const d=await context('high',null,[],opts({plan}));
 try{
  // These are the material tags made by the yard furniture and fire-pit builders.
  for(const [index,id] of ['site:yard-lamp','fire_pit:pit'].entries()){
   const material=new THREE.MeshStandardMaterial();
   material.userData.objectLight={id,fire:index===1,fireLightAt:[0,0,0]};
   const mesh=new THREE.Mesh(new THREE.BoxGeometry(.1,.1,.1),material);
   mesh.position.set(k1.at[0]+index,k1.at[2],-k1.at[1]);d.out.root.add(mesh);
  }
  await ready(d);
  assert.deepEqual(d.controller.state().stale,['object:site:yard-lamp','object:fire_pit:pit']);
  assert.equal(output(d).textContent,'Lighting out of date: Patio lamp (never baked), Fire pit (never baked)');
 }finally{d.controller.stop();}
});
await check('viewer_missing_manifest_parent_only_ingress_link_and_log_once',async()=>{
 const log=console.info,lines=[];console.info=(...args)=>lines.push(args.join(' '));
 try{
  for(const who of ['parent','child','panel','kiosk']){
   location.search=['panel','kiosk'].includes(who)?'?'+who+'=true':'';
   const d=await context('high',null,[],{mode:'readonly',parent:who!=='child',poll:0,host:new Node('div'),
    api:(path,init,next)=>who==='child'&&path==='api/house/bakes'?Promise.resolve(new Response('{}',{status:403})):next(path,init)});
   location.search='';
   try{
    await until(()=>!d.controller.state().checking,'viewer manifest read');await d.controller.refresh();await sleep(100);
    const links=d.host.querySelectorAll('a');assert.equal(links.length,who==='parent'?1:0);
    if(links.length){assert.equal(links[0].textContent,'This house has no baked lighting yet. Bake and publish in the house editor.');assert.equal(links[0].href,'../house/editor');}
    if(who==='parent'){d.view.bakedViewer={displayed:true};d.controller.showStatus();assert.equal(d.host.querySelectorAll('a').length,0);d.view.bakedViewer.displayed=false;d.controller.showStatus();assert.equal(d.host.querySelectorAll('a').length,1);}
    assert.deepEqual(d.controller.fresh(),[]);assert.equal(d.server.writes().length,0);
    assert.equal(lines.filter(line=>line===`House lighting: no bake at ${d.controller.state().key}`).length,1);
    lines.length=0;
   }finally{d.controller.stop();}
  }
 }finally{location.search='';console.info=log;}
});
await check('unverified_latest_key_never_claims_publish_complete',async()=>{
 const d=await context('high',null,null,opts());let next;
 try{
  await ready(d);await d.controller.start();const key=d.controller.state().key;
  const m=d.server.manifests.get(key),other='a'.repeat(32);d.server.manifests.delete(key);d.server.manifests.set(other,m);
  for(const [address,bytes] of [...d.server.pages])if(address.startsWith(key+'/'))d.server.pages.set(other+address.slice(key.length),bytes);
  for(const [address,bytes] of [...d.server.grids])if(address.startsWith(key+'/'))d.server.grids.set(other+address.slice(key.length),bytes);
  next=await context('high',d.server,null,opts());await ready(next);
  assert.deepEqual(next.controller.state().stale,[],'cheap lighting can match an older atlas');
  assert.equal(next.controller.state().complete,false,'Publish still needs the current atlas');
  assert.equal(await next.controller.key(),key);assert.equal(next.controller.state().complete,false);
  await next.controller.start();assert.equal(next.controller.state().key,key);assert.equal(next.controller.state().complete,true);
 }finally{next?.controller.stop();d.controller.stop();}
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
"""
if __name__ == '__main__':
    R.DRIVER = DRIVER
    sys.exit(R.run())
