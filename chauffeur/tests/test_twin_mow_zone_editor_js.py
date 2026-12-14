"""Execute drawing, both card builders, outline rendering and clipboard with the node rig."""
from twin_live_node_rig import run
from twin_editor_dom import PRELUDE, run_node
from pathlib import Path

DRIVER = r"""
window.twinObjectSchema=JSON.parse(readFileSync(root+'/static/twin/object_schema.json'));
const shell=document.createElement('div');shell.className='editor-shell';document.body.append(shell);
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const {drawSelectionCard,selectionCardLayout}=await import(file('static/twin/editor/selection_card.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const {drawSiteShapeShelf}=await import(file('static/twin/editor/site_shape_shelf.js'));
const {createSiteDrawing}=await import(file('static/twin/editor/site_drawing.js'));
const poly=[[1,1],[8,1],[8,8],[1,8]],zone={id:'zone',name:'Front',polygon:poly,mower:'robot',area:null};
const plan={buildings:[{id:'b',items:[{id:'garage',object_kind:'mower',name:'Garage robot'}]}],site:{mow_zones:[zone],furniture:[
 {id:'robot',object_kind:'mower',name:'Yard robot'},{id:'dock',object_kind:'mower_dock'},{id:'ghost',object_kind:'mower',state:'ghost'}]}};
const requests=[],saved=[];let pending=Promise.resolve(),supported=true;
globalThis.fetch=async url=>{requests.push(url);return{ok:true,json:async()=>supported?{ha:true,supported:true,reason:null,areas:[{key:'switch.front',name:'Front lawn'}]}:{ha:true,supported:false,reason:"This mower's integration can't start by area.",areas:[]}};};
const refs=[{kind:'mow_zones',pieceId:'zone',buildingId:null}],store=createSelection();store.set(refs);
const options={refs,getPlan:()=>plan,getKit:()=>({}),selectionStore:store,canEdit:()=>true,ownSlot:()=>{},
 queue:work=>pending=pending.then(work),op:async op=>{saved.push(op);Object.assign(zone,Object.fromEntries(Object.entries(op).filter(([k])=>!['op','list','id'].includes(k))));},
 applyBatch:async ops=>{saved.push(...ops);for(const op of ops)Object.assign(zone,Object.fromEntries(Object.entries(op).filter(([k])=>!['op','list','id'].includes(k))));},
 report:e=>{throw e;},onSaved:()=>{},removeSelection:()=>{}};
const fields=selectionFields(plan,refs),mower=fields.find(f=>f.key==='mower');assert.ok(mower);
assert.deepEqual(mower.choices.map(o=>o.value),['','robot','garage']);
assert.deepEqual(mower.operations('garage')[0],{op:'update_site_shape',list:'mow_zones',index:0,mower:'garage',area:null});
for(const builder of ['selection','shelf']){
 zone.mower='robot';zone.area=null;supported=true;
 const host=document.createElement('div');document.body.append(host);
 const card=builder==='selection'?drawSelectionCard(host,options):drawSiteShapeShelf(host,{kind:'mow_zones',piece:zone,index:0},options);
 await wait(0);await wait(0);
 assert.ok(host.querySelector('[aria-label="Name"]'));
 const picker=host.querySelector('[aria-label="Mower"]');assert.equal(picker.tagName,'SELECT');
 const area=host.querySelector('[aria-label="Area"]');assert.equal(area.tagName,'SELECT');
 assert.ok(requests.some(url=>url.endsWith('api/house/twin/mowers/robot/areas') && !url.startsWith('/')));
 assert.equal(picker.querySelector('option').disabled,false,'None remains selectable');
 assert.deepEqual([...area.querySelectorAll('option')].map(o=>[o.value,o.textContent]),[['','None'],['switch.front','Front lawn']]);
 area.value='switch.front';area.dispatchEvent(new Event('change'));await pending;
 assert.deepEqual(saved.at(-1),{op:'update_site_shape',list:'mow_zones',...(builder==='selection'?{id:'zone'}:{index:0}),area:'switch.front'});
 picker.value='garage';picker.dispatchEvent(new Event('change'));await pending;
 assert.equal(saved.at(-1).mower,'garage');assert.equal(saved.at(-1).area,null);
 picker.value='';picker.dispatchEvent(new Event('change'));await pending;
 assert.equal(saved.at(-1).mower,null);assert.equal(saved.at(-1).area,null);
 if(card?.update)card.update(selectionCardLayout(plan,refs,options),refs);
 host.remove();
 zone.mower='garage';
 supported=false;
 const unsupported=document.createElement('div');document.body.append(unsupported);
 if(builder==='selection')drawSelectionCard(unsupported,options);else drawSiteShapeShelf(unsupported,{kind:'mow_zones',piece:zone,index:0},options);
 await wait(0);await wait(0);
 assert.match(unsupported.textContent,/This mower's integration can't start by area/);
 assert.equal(unsupported.querySelector('[aria-label="Name"]').disabled,false);
 unsupported.remove();
}
const ops=[],drawing=createSiteDrawing({getPlan:()=>plan,commit:async op=>ops.push(op)});
drawing.start('mow_zones');for(const p of poly)drawing.add(p);await drawing.finish();
assert.deepEqual(ops[0],{op:'add_site_shape',list:'mow_zones',name:'Mowing zone',polygon:poly});
const {sceneRows}=await import(file('static/twin/editor/scene_tree.js'));
assert.ok(sceneRows(plan).some(r=>r.kind==='mow_zones'&&r.id==='zone'));
const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
const batches=[];
const clipboard=createClipboard({getPlan:()=>plan,getModel:()=>plan,getKit:()=>({}),selection:store,
 applyBatch:async ops=>batches.push(ops),canEdit:()=>true});
assert.equal(clipboard.copy(refs).ok,true);
assert.equal((await clipboard.paste()).ok,true);
assert.equal(batches[0][0].op,'add_site_shape');assert.equal(batches[0][0].list,'mow_zones');
assert.equal(batches[0][0].mower,zone.mower);assert.equal(batches[0][0].area,zone.area);
assert.equal(batches[0][0].name,'Front');assert.notEqual(batches[0][0].id,'zone');
const {moveToAction}=await import(file('static/twin/editor/move_to_action.js'));
window.promptInput=async()=> '20, 30';
const move=moveToAction({...options,refs,applyBatch:async ops=>batches.push(ops)});
assert.equal(move.label,'Move to');await move.children[0].run();
const moved=batches.at(-1)[0];assert.equal(moved.list,'mow_zones');
assert.equal(moved.op,'update_site_shape');assert.deepEqual(moved.polygon,poly.map(p=>[p[0]+15.5,p[1]+25.5]));
assert.deepEqual(domErrors,[]);console.log('ok mowing zone drawing and both cards');
"""

if __name__ == '__main__':
    code = run(DRIVER)
    if code:
        raise SystemExit(code)
    code, output = run_node(PRELUDE + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
const THREE=await import('three'),poly=[[20,0],[30,0],[30,10],[20,10]];
const plan={buildings:[],site:{terraces:[{polygon:poly,height:4,blend:0}]},materials:{}};
const before=authoredGeometry(plan);
plan.site.mow_zones=[{id:'zone',name:'Lawn',mower:null,area:null,polygon:poly}];
assert.equal(authoredGeometry(plan),before,'zone changes never alter bake geometry');
const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);document.body.append(shell);
const view=await mountTwin(host,{plan,kit:{materials:{}},tier:'low',bake:false});
try {
 view.setSelection({selected:{kind:'mow_zones',id:'zone',building:null},hover:null,room:null});
 view.scene.updateMatrixWorld(true);
 const lines=[];view.scene.traverse(o=>{if(o.isLine&&o.userData.isHover===false)lines.push(o);});
 assert.equal(lines.length,1);assert.equal(lines[0].castShadow,false);
 const p=new THREE.Vector3().fromBufferAttribute(lines[0].geometry.attributes.position,0).applyMatrix4(lines[0].matrixWorld);
 assert.ok(Math.abs(p.x-20*.3048)<1e-6);assert.ok(Math.abs(p.y-4.06*.3048)<1e-6);
 view.setSelection({selected:null,hover:null,room:null});
 assert.equal(lines[0].parent,null);console.log('ok thin editor outline and unchanged bake key');
}finally{view.dispose();shell.remove();}
// Both editor paths follow a slope even when the saved corners miss its edge.
const {groundAt}=await import(file('static/twin/twin_ground.js'));
const slopePoly=[[20,0],[30,0],[30,10],[20,10],[20,0]],padEdge=24.25;
const slopePlan={buildings:[],materials:{},site:{
 terraces:[{polygon:[[padEdge,-2],[28,-2],[28,12],[padEdge,12]],height:3}],
 mow_zones:[{id:'mow',polygon:slopePoly}],yard_rooms:[{id:'yard',polygon:slopePoly}]}};
const slopeShell=new Element();slopeShell.className='editor-shell';const slopeHost=new Element();slopeShell.append(slopeHost);document.body.append(slopeShell);
const slopeView=await mountTwin(slopeHost,{plan:slopePlan,kit:{materials:{}},tier:'low',bake:false});
try{
 for(const [kind,id] of [['mow_zones','mow'],['yard_rooms','yard']])for(const hover of [false,true]){
  const pick={kind,id,building:null};slopeView.setSelection({selected:hover?null:pick,hover:hover?pick:null,room:null});
  const lines=[];slopeView.scene.traverse(o=>{if(o.isLine&&o.userData.pieceId===id&&o.userData.isHover===hover)lines.push(o);});
  assert.equal(lines.length,1);const p=lines[0].geometry.attributes.position;assert.ok(p.count>5);
  let crossing=false;
  for(let i=0;i<p.count;i++){
   assert.ok(Math.abs(p.getY(i)-(groundAt(slopeView.plan,p.getX(i),-p.getZ(i))+.06))<1e-4);
   if(Math.abs(p.getX(i)-padEdge)<3e-6&&Math.abs(p.getZ(i))<1e-6)crossing=true;
   if(i)assert.ok(Math.hypot(p.getX(i)-p.getX(i-1),p.getZ(i)-p.getZ(i-1))<=1.00001,'samples stay in edge order');
  }
  assert.ok(crossing);assert.deepEqual([p.getX(0),p.getY(0),p.getZ(0)],[p.getX(p.count-1),p.getY(p.count-1),p.getZ(p.count-1)]);
 }
 console.log('ok sloped mowing and yard selection and hover loops');
}finally{slopeView.dispose();slopeShell.remove();}
""", {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    raise SystemExit(code)
