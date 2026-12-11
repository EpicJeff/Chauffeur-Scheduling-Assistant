"""Library Plants: real DOM events, real generator, writes and Properties links."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE = await import('three');
THREE.TextureLoader.prototype.load = function(url, done) {
 const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;
};
const {Tree,TreePreset}=await import('@dgreenheck/ez-tree');
const {mountPlants}=await import(file('static/twin/library_page/plants.js'));
const {mountLibraryPage}=await import(file('static/twin/library_page/page.js'));
const {PLANT_FIELDS,PLANT_GROUPS,COST_WARN_RATIO,cleanOptions,setPlantSpecies}=await import(file('static/twin/plant_species.js'));
const {presetTree}=await import(file('static/twin/twin_yard.js'));
const kit={materials:{},shrubs:['Bush 1'],backdrop_trees:['Pine Medium'],specimen_trees:['Oak Medium']};
const seed={id:'plant-demo',name:'Demo maple',kind:'tree',season:'deciduous',base:'Oak Medium',options:{leaves:{count:2}},revision:1,archived:false};
const clone=x=>structuredClone(x),pause=ms=>new Promise(r=>setTimeout(r,ms));
function harness(extra={}){
 const root=new Element();document.body.append(root);const calls=[],records=new Map([[seed.id,clone(seed)],['plant-old',{...clone(seed),id:'plant-old',name:'Old maple',archived:true}]]);
 let current,disposed=0,draws=0;
 const preview={setModel:o=>{current=o;draws++;},setActive(){},dispose(){disposed++;},captureThumbnail:()=> 'data:image/png;base64,demo'};
 const api=async(path,method='GET',body)=>{
  calls.push({path,method,body:clone(body)});
  if(path==='editor/plants'&&method==='GET')return {species:[...records.values()],revision:1};
  if(path==='materials')return {materials:[]};
  if(path==='editor/library')return {items:[],materials:[]};
  if(path==='editor/plants'&&method==='POST'){const rec={...clone(body),id:'plant-new',revision:1,archived:false};records.set(rec.id,rec);return clone(rec);}
  const id=path.split('/')[2],old=records.get(id);assert.ok(old,path);
  if(path.endsWith('/duplicate')){const rec={...clone(old),id:'plant-copy',name:old.name+' copy',archived:false};records.set(rec.id,rec);return clone(rec);}
  Object.assign(old,clone(body));old.revision++;return clone(old);
 };
 const view=mountPlants(root,{api,kit,initialPlantId:seed.id,createPreview:()=>preview,...extra});
 return {root,view,calls,records,preview,api,get current(){return current;},get draws(){return draws;},get disposed(){return disposed;}};
}
const field=(h,path)=>h.root.querySelector(`[data-plant-field="${path}"]`);
const action=(h,name)=>h.root.querySelector(`[data-action="${name}"]`);
async function change(el,value,type='input'){if(el.type==='checkbox')el.checked=value;else el.value=String(value);await fire(el,type);}
await test('kit_species_archived_and_generated_controls',async()=>{
 const h=harness();try{await h.view.ready;
 for(const id of ['Bush 1','Pine Medium','Oak Medium',seed.id])assert.ok(h.root.querySelector(`[data-plant="${id}"]`),id);
 assert.equal(h.root.querySelector('[data-plant="plant-old"]'),null);
 await change(h.root.querySelector('[data-show-archived]'),true,'change');assert.ok(h.root.querySelector('[data-plant="plant-old"]'));
 assert.deepEqual(h.root.querySelectorAll('[data-plant-group]').map(e=>e.dataset.plantGroup),PLANT_GROUPS);
 for(const f of PLANT_FIELDS){const el=field(h,f.path);assert.ok(el,f.path);
  if(f.enum)assert.deepEqual(el.children.map(e=>e.value),f.enum);
  else if(f.bool)assert.equal(el.type,'checkbox');else if(f.color)assert.equal(el.type,'color');
  else {assert.equal(+el.min,f.min);assert.equal(+el.max,f.max);assert.equal(+el.step,f.step);}
  if(f.level!==undefined)assert.equal(el.closest('[data-plant-level]').dataset.plantLevel,String(f.level));
 }
 await change(field(h,'leaves.count'),3.7);assert.equal(+field(h,'leaves.count').value,4);
 await change(field(h,'leaves.size'),999);assert.equal(+field(h,'leaves.size').value,10);
 await change(field(h,'bark.textured'),false,'change');
 assert.equal(field(h,'bark.tint').value,'#'+TreePreset['Oak Medium'].bark.tint.toString(16).padStart(6,'0'));
 await change(field(h,'leaves.billboard'),'single','change');
 await change(field(h,'bark.tint'),'#246824','change');await change(field(h,'bark.flatShading'),true,'change');
 await click(action(h,'save-plant'));const body=h.calls.at(-1).body;
 assert.equal(body.options.bark.tint,0x246824);assert.equal(body.options.bark.flatShading,true);assert.equal(body.options.leaves.billboard,'single');assert.deepEqual(body.options,cleanOptions(body.options));
 }finally{h.view.stop();}
});
await test('debounced_real_preview_cost_disposal_seed_and_save_signal',async()=>{
 let generated=0,lastMs=0;const h=harness({presetTree:(...args)=>{generated++;const t=performance.now(),tree=presetTree(...args);lastMs=performance.now()-t;return tree;}});
 let signals=0;const onSave=()=>signals++;document.addEventListener('chf-plant-species',onSave);
 try{await h.view.ready;const before=generated,old=h.current;let released=0;old.traverse(o=>{o.geometry?.addEventListener('dispose',()=>released++);});
 const el=field(h,'leaves.count'),start=performance.now();el.value='4';el.dispatchEvent(new Event('input'));el.value='5';el.dispatchEvent(new Event('input'));
 assert.equal(generated,before);tick();assert.equal(generated,before+1);assert.ok(released>=2);
 const cost=h.root.querySelector('[data-plant-cost]');assert.ok(+cost.dataset.triangles>0);assert.ok(+cost.dataset.leafCards>0);assert.ok(+cost.dataset.oakRatio>0);
 console.log('MEASURE edited species '+JSON.stringify({triangles:+cost.dataset.triangles,leafCards:+cost.dataset.leafCards,ratio:+cost.dataset.oakRatio,generateMs:lastMs,inputToRedrawMs:performance.now()-start}));
 const oak=presetTree('Oak Medium',1);let tris=0;oak.traverse(o=>{if(o.isMesh)tris+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;});
 console.log('MEASURE Oak Medium '+JSON.stringify({triangles:tris,leafCards:oak.leavesMesh.geometry.attributes.position.count/4,seed:1}));
 oak.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
 await click(action(h,'shuffle-plant'));tick();await click(action(h,'save-plant'));assert.equal(signals,1);
 const saved=h.calls.filter(c=>c.method==='PATCH').at(-1);assert.equal(saved.path,'editor/plants/'+seed.id);assert.deepEqual(Object.keys(saved.body),['options']);assert.equal(saved.body.options.seed,undefined);
 assert.equal(h.root.querySelector('[data-plant-height-label]').textContent.includes('m'),true);
 assert.ok(h.root.textContent.includes('6 ft'));
 }finally{document.removeEventListener('chf-plant-species',onSave);h.view.stop();assert.equal(h.disposed,1);}
});
await test('creation_from_species_or_preset_duplicate_archive_and_inline_rename',async()=>{
 const h=harness();try{await h.view.ready;
 await click(action(h,'new-plant'));await change(h.root.querySelector('[data-new-plant-name]'),'New maple');await click(action(h,'create-plant'));
 const created=h.calls.find(c=>c.method==='POST');assert.deepEqual(created.body,{name:'New maple',kind:'tree',season:'deciduous',base:'Oak Medium',options:seed.options});
 for(const bad of ['', 'x'.repeat(61)]){await change(h.root.querySelector('[data-plant-name]'),bad);const n=h.calls.length;await click(action(h,'rename-plant'));assert.equal(h.calls.length,n);assert.match(h.root.querySelector('[data-plant-error]').textContent,/1 to 60/);}
 await change(h.root.querySelector('[data-plant-name]'),'Renamed');await click(action(h,'rename-plant'));assert.deepEqual(h.calls.at(-1).body,{name:'Renamed'});
 await click(action(h,'duplicate-plant'));assert.equal(h.calls.at(-1).path,'editor/plants/plant-new/duplicate');
 await click(action(h,'archive-plant'));assert.deepEqual(h.calls.at(-1).body,{archived:true});
 await click(action(h,'archive-plant'));assert.deepEqual(h.calls.at(-1).body,{archived:false});
 await h.view.select('Bush 1');await click(action(h,'new-plant'));await change(h.root.querySelector('[data-new-plant-name]'),'New shrub');await click(action(h,'create-plant'));
 assert.deepEqual(h.calls.at(-1).body,{name:'New shrub',kind:'shrub',season:'deciduous',base:'Bush 1',options:{}});
 }finally{h.view.stop();}
});
await test('cost_warning_threshold_is_advisory',async()=>{
 const h=harness();try{await h.view.ready;const cost=h.root.querySelector('[data-plant-cost]'),warning=h.root.querySelector('[data-plant-warning]');
 assert.equal(warning.hidden,true,'light species has no amber note');
 assert.equal(warning.hidden,+cost.dataset.triangles<=COST_WARN_RATIO*(+cost.dataset.heaviest));
 await change(field(h,'leaves.count'),100);tick();assert.equal(warning.hidden,false,'heavy species has amber note');assert.equal(warning.hidden,+cost.dataset.triangles<=COST_WARN_RATIO*(+cost.dataset.heaviest));assert.equal(action(h,'save-plant').disabled,false);
 }finally{h.view.stop();}
});
await test('saving_preserves_newer_edits_and_failed_flush_can_retry',async()=>{
 let h,release,hold=false,fail=false;
 h=harness({api:(...args)=>Promise.resolve().then(async()=>{
  if(args[1]==='PATCH'){
   if(fail)throw new Error('Offline test');
   if(hold)await new Promise(resolve=>release=resolve);
  }
  return h.api(...args);
 })});
 try{await h.view.ready;await change(field(h,'leaves.count'),3);hold=true;const saving=h.view.flush();await pause(1);
 await change(field(h,'leaves.count'),4);hold=false;release();await saving;await h.view.flush();
 assert.equal(h.calls.filter(c=>c.method==='PATCH').at(-1).body.options.leaves.count,4);
 await change(field(h,'leaves.count'),5);fail=true;await assert.rejects(h.view.flush(),/Offline test/);
 assert.match(h.root.querySelector('[data-plant-error]').textContent,/Offline test/);
 fail=false;await h.view.flush();assert.equal(h.records.get(seed.id).options.leaves.count,5);
 }finally{h.view.stop();}
});
await test('page_plant_deeplink_and_tab_flush',async()=>{
 location.search='?plant='+seed.id;window.twinKit=kit;
 const h=harness();await h.view.ready;h.view.stop();const root=new Element();document.body.append(root);
 const page=mountLibraryPage(root,{api:h.api});try{await page.ready;
 assert.equal(root.querySelector('[data-library-tab="plants"]').getAttribute('aria-selected'),'true');assert.ok(field({root},'leaves.count'));
 await change(field({root},'leaves.count'),7);await click(root.querySelector('[data-library-tab="materials"]'));
 assert.ok(h.calls.some(c=>c.method==='PATCH'&&c.body.options?.leaves.count===7));
 }finally{page.stop();root.remove();location.search='';}
});
await test('properties_species_name_fallback_and_ingress_link',async()=>{
 const {createCards}=await import(file('static/twin/editor/cards.js'));
 const {libraryPlantHref}=await import(file('static/twin/editor/library.js'));
 window.chfBase='/ingress/demo/';assert.equal(libraryPlantHref('plant a&b'),'/ingress/demo/house/library?plant=plant%20a%26b');
 const piece={id:'p',kind:'tree',preset:'Oak Medium',species:seed.id,at:[0,0],height:20,seed:1};const plan={buildings:[],site:{planting:[piece]}};
 const cards=createCards({getPlan:()=>plan,getKit:()=>kit,getLabel:()=> 'Plant',edit:async()=>{},op:async()=>{},canEdit:()=>true,select(){},ask(){}});
 setPlantSpecies({[seed.id]:seed});cards.draw({pieceId:'p',buildingId:null});const host=document.getElementById('piece-card');
 assert.ok(host.textContent.includes(seed.name));assert.equal(host.querySelector('[data-edit-species]').href,libraryPlantHref(seed.id));
 setPlantSpecies({[seed.id]:{...seed,name:'Renamed maple'}});document.dispatchEvent(new CustomEvent('chf-plant-species-changed'));assert.ok(host.textContent.includes('Renamed maple'));
 setPlantSpecies({});cards.draw({pieceId:'p',buildingId:null});assert.ok(host.textContent.includes('Oak Medium'));
 delete piece.species;cards.draw({pieceId:'p',buildingId:null});assert.equal(host.querySelector('[data-edit-species]'),null);cards.dispose();window.chfBase='/';
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=300)
    print(output)
    sys.exit(code if code is not None else 1)
