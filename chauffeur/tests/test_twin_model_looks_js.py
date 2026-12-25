from twin_live_node_rig import run

DRIVER = r"""
const {copyLook, copyScale, modelCopies, lookKey, planLooks} = await import(file('static/twin/model_looks.js'));
const {authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
const {keyInputs} = await import(file('static/twin/bake/key_inputs.js'));
const {LOOK_DEFAULTS, validateNormalMaps} = await import(file('static/twin/model_parts.js'));
assert.equal(LOOK_DEFAULTS.normal_maps,null);
assert.equal(validateNormalMaps(null),null);
assert.throws(() => validateNormalMaps('false'),TypeError);
const {occluderInputs} = await import(file('static/twin/model_parts.js'));
const asset = 'import-test';
const model = {model:asset};
const plan = {
  buildings:[{id:'b', items:[{id:'item',asset},{id:'other',asset,texture_density:64},
    {id:'editor',asset,visible_in:['editor']},{id:'ghost',asset,state:'ghost'},
    {id:'robot',asset,object_kind:'robot_vacuum'}], anchors:[{id:'anchor',asset}],
    openings:[{id:'door',kind:'door',...model},{id:'window',kind:'window',...model},
      {id:'static-garage',kind:'garage',...model},{id:'moving-garage',kind:'garage'}],
    fireplaces:[{id:'room-fire',...model}],
    porches:[{id:'porch',doors:[{id:'porch-door',...model}],fireplaces:[{id:'porch-fire',...model}]}]}],
  site:{fireplaces:[{id:'yard-fire',...model}], furniture:[{id:'furniture',kind:'chair',at:[5,5]}],
    planting:[{id:'plant',asset,at:[12,12]}]},
  light_fixtures:{model:[{id:'fixture',shape:'model',...model,model_frame:{glow:['lit']}}],area:[{id:'light',shape:'area',glow_part:'lit',anchor:{host:{kind:'item',id:'item',building:'b'}}}]},
};
const bed = {id:'bed',polygon:[[25,25],[40,25],[40,35],[25,35]],plants:{mix:'mix',seed:1}};
plan.site.beds = [bed];
const kit = {furniture:{chair:asset},plantMixes:{mix:{id:'mix',revision:1,fill:.8,inset_ft:.5,rows:[
  {id:'a',plant:{asset},height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],weight:1,clump:[1,1]}
]}}};
const copies = modelCopies(plan,kit);
assert.deepEqual(copies.filter(copy=>copy.host.kind !== 'bed_plant').map(copy=>copy.host.kind), ['item','item','opening','opening','opening','room_fireplace',
  'porch_door','porch_fireplace','fixture','furniture','planting','yard_fireplace']);
assert.ok(copies.some(copy=>copy.host.kind === 'bed_plant' && copy.asset === asset && copy.id.startsWith('bed_plant:bed:')));
const proceduralPlan = structuredClone(plan);
Object.defineProperty(proceduralPlan.site,'hardscape',{get(){assert.fail('procedural mix should not inspect scatter obstacles');}});
const proceduralKit = structuredClone(kit);
proceduralKit.plantMixes.mix.rows[0].plant = {preset:'shrub'};
assert.ok(modelCopies(proceduralPlan,proceduralKit).every(copy=>copy.host.kind !== 'bed_plant'));
const copy = copies[0];
assert.deepEqual(copy.glowParts,['lit']);
assert.deepEqual(copies.find(copy=>copy.host.kind === 'fixture').glowParts,['lit']);
const part = (key, opaque=true) => ({key,opaque,has_uv:true});
const record = {model:'model.glb',parts_version:1,parts:['wood','steel','lit','glow','mirror','drape']
  .map(key=>part(key)).concat(part('glass',false)),glow:['glow'],
  materials:{wood:{material:'oak'},mirror:{material:'mirror'},drape:{material:'cloth'}},
  lods:[{name:'lod2.glb',revision:4}],keep_materials:true,texture_density:48};
const materials = {oak:{name:'Oak',revision:1,params:{tint:'#653000'},maps:{color:'oak.png'},recipe_revision:2},
  cloth:{params:{alpha_mode:'cutout'}}};
const enabled = {...copy,piece:{...copy.piece,keep_materials:false}};
const get = (c=enabled,r=record,m=materials) => copyLook(c,r,m);
const look = get().look, signature = lookKey(look);
assert.match(signature,/^[0-9a-f]{32}$/);
assert.deepEqual(look.apart,['drape','glass','glow','lit','mirror']);
assert.equal(look.file,'lod2.glb');
assert.equal(look.density,48);
const correctedRecord = {...record,parts:record.parts.map(part=>part.key === 'glass' ? {...part,opaque:true,alphaCorrected:true} : part)};
assert.ok(!get(enabled,correctedRecord).look.apart.includes('glass'));
const override = {...enabled,piece:{...enabled.piece,model_materials:{drape:{material:'original'}}}};
assert.ok(!get(override).look.apart.includes('drape'));
assert.ok(get(enabled,record,{...materials,cloth:{params:{alpha_mode:'blend'}}}).look.apart.includes('drape'));

assert.equal(get({...enabled,piece:{...enabled.piece,texture_density:8}}).look.density,8);
assert.equal(lookKey(Object.fromEntries(Object.entries(look).reverse())),signature);
for (const field of ['asset','level','file','revision','fix','parts','apart','density']) {
  assert.notEqual(lookKey({...look,[field]:'changed'}),signature,field);
}
for (const [field,value] of Object.entries({revision:2,params:{tint:'#333333'},maps:{color:'other.png'},recipe_revision:3,color:'#888888'})) {
  assert.notEqual(lookKey(get(enabled,record,{...materials,oak:{...materials.oak,[field]:value}}).look),signature,field);
}
assert.equal(lookKey(get(enabled,record,{...materials,oak:{...materials.oak,name:'Renamed'}}).look),signature);
assert.equal(lookKey(get({...enabled,piece:{...enabled.piece,tint:'#000000',rotation:4,casts_shadow:false,emissive:true}}).look),signature);
assert.equal(get(copy).reason,'keep_materials');
assert.equal(get(enabled,null).reason,'missing_record');
assert.equal(get(enabled,{...record,model:null,lods:[]}).reason,'missing_file');
assert.equal(get(enabled,{...record,parts_version:0}).reason,'no_parts_stamp');
assert.equal(get(enabled,{...record,lods:[],triangles:300001,size:[1,1,1]}).reason,'stand_in');
assert.equal(get(enabled,{...record,parts:[part('wood')]}).reason,'no_draw_saving');
assert.equal(get({...enabled,glowParts:[],piece:{...enabled.piece,object_kind:'lamp'}},{...record,glow:[]}).reason,'lamp_without_glow_parts');
const revised = structuredClone(plan);
revised.buildings[0].items[0].own_glow = ['lit'];
revised.buildings[0].items[1].own_glow = ['lit'];
const group = planLooks(revised,{records:{[asset]:{...record,keep_materials:false,texture_density:null}},materials,kit});
assert.equal(group.byCopy.get('b:item'),group.byCopy.get('b:other'));
assert.equal(group.looks.get(group.byCopy.get('b:item')).density,64);
revised.buildings[0].items[1].texture_density = 32;
const tied = planLooks(revised,{records:{[asset]:{...record,keep_materials:false,texture_density:null}},materials,kit});
assert.equal(tied.looks.get(tied.byCopy.get('b:item')).density,32);

const finishRecord = {...record, keep_materials:false, glow:[],
  parts:['wood','steel','stone','mirror','screen','glass','water','wire'].map(key => part(key)),
  materials:{wood:{material:'oak'},steel:{material:'black_metal'},stone:{material:'granite'},
    mirror:{material:'mirror'},screen:{material:'screen'},glass:{material:'glass'},
    water:{material:'water'},wire:{material:'chain_link'}}};
const finishKey = (color, unrelated = '#fff', roughness) => {
  const finishKit = {...kit,materials:{trim:{asset:'oak',color,roughness},granite:{asset:'stone',color:'#121212'},
    door:{color:unrelated}}};
  const planned = planLooks(revised,{records:{[asset]:finishRecord},materials:{...materials,stone:{}},kit:finishKit});
  const key = planned.byCopy.get('b:item');
  assert.deepEqual(planned.looks.get(key)?.apart,['glass','mirror','screen','stone','water','wire']);
  return key;
};
assert.notEqual(finishKey('#123456'),finishKey('#654321'));
assert.equal(finishKey('#123456'),finishKey('#123456','#000'));
assert.notEqual(finishKey('#123456','#fff',.3),finishKey('#123456','#fff',.8));
const changedTrim = structuredClone(revised);
changedTrim.buildings[0].materials = {trim:{color:'#654321'}};
const kitTrim = {...kit,materials:{trim:{asset:'oak',color:'#123456'},granite:{asset:'stone',color:'#121212'}}};
const finishOptions = {records:{[asset]:finishRecord},materials:{...materials,stone:{}},kit:kitTrim};
assert.equal(planLooks(changedTrim,finishOptions).byCopy.get('b:item'),finishKey('#654321'));

for (const placed of modelCopies(revised,kit)) {
  placed.piece.texture_density = 80;
  placed.piece.keep_materials = true;
  placed.piece.normal_maps = true;
}
assert.equal(authoredGeometry(plan),authoredGeometry(revised));
assert.deepEqual(keyInputs({plan}),keyInputs({plan:revised}));
assert.equal(occluderInputs(record),occluderInputs({...record,texture_density:90,keep_materials:false,normal_maps:true}));

const noNormals = {...record,parts:record.parts.map(p => ({...p,has_normal_map:false}))};
const requested = {...enabled,piece:{...enabled.piece,normal_maps:true}};
assert.equal(get(requested,noNormals).look.normals,false);
assert.equal(lookKey(get(requested,noNormals).look),lookKey(get(enabled,noNormals).look));
const normalRecord = {...noNormals,parts:noNormals.parts.map(p => p.key === 'steel' ? {...p,has_normal_map:true} : p)};
assert.equal(get(requested,normalRecord).look.normals,true);
assert.equal(get(enabled,{...normalRecord,normal_maps:true}).look.normals,true);
assert.equal(get({...enabled,piece:{...enabled.piece,normal_maps:false}},{...normalRecord,normal_maps:true}).look.normals,false);

const mapped = {oak:{kind:'material',household:true,revision:12,params:{normal_scale:.5,normal_convention:'dx'},
  maps:{base_color:'a.png',normal:'n.png',orm:'packed.png'}}};
const auto = get(enabled,normalRecord,mapped).look;
const on = get(requested,normalRecord,mapped).look;
assert.equal(auto.normals,true);
assert.equal(auto.parts.steel.normal,true);
assert.equal(auto.parts.wood.normal,false);
assert.equal(on.parts.wood.normal,true);
assert.notEqual(lookKey(auto),lookKey(on));
assert.equal(lookKey(auto),lookKey(get(enabled,{...normalRecord,normal_maps:null},mapped).look));
assert.equal(lookKey(get(requested,normalRecord).look),lookKey(get(enabled,normalRecord).look));
const off = get(enabled,{...normalRecord,normal_maps:false},mapped).look;
const copyOff = get({...enabled,piece:{...enabled.piece,normal_maps:false}},normalRecord,mapped).look;
assert.equal(off.normals,false);
assert.equal(lookKey(off),lookKey(copyOff));
assert.notEqual(lookKey(off),lookKey(auto));
assert.equal(get(enabled,noNormals,mapped).look.normals,false);
const oldStamp = {...noNormals,parts:noNormals.parts.map(p => p.key === 'steel'
  ? {...p,has_normal_map:undefined,triangles:12} : p)};
assert.equal(get(enabled,oldStamp,mapped).look.parts.steel.normal,true);
const changedNormals = {oak:{...mapped.oak,revision:13,params:{normal_scale:.25,normal_convention:'gl'},
  maps:{...mapped.oak.maps,normal:'next.png'}}};
assert.equal(lookKey(get(enabled,noNormals,mapped).look),lookKey(get(enabled,noNormals,changedNormals).look));
assert.notEqual(lookKey(get(requested,noNormals,mapped).look),lookKey(get(requested,noNormals,changedNormals).look));
assert.notEqual(lookKey(get(enabled,noNormals,mapped).look),lookKey(get(enabled,noNormals,
  {oak:{...mapped.oak,maps:{...mapped.oak.maps,orm:'changed.png'}}}).look));

const sized = (scale,mirror_x=false) => ({...enabled,piece:{...enabled.piece,scale,mirror_x}});
assert.equal(get(sized(1)).look.scale,1);
assert.equal(lookKey(get(sized(1.12)).look),lookKey(get(sized(1.16)).look));
assert.notEqual(lookKey(get(sized(1)).look),lookKey(get(sized(2)).look));
assert.equal(lookKey(get(sized(2)).look),lookKey(get(sized(2,true)).look));
const twoSizes = structuredClone(plan);
Object.assign(twoSizes.buildings[0].items[0],{scale:2,texture_density:30,own_glow:['lit']});
Object.assign(twoSizes.buildings[0].items[1],{scale:1,texture_density:55,own_glow:['lit']});
const grouped = planLooks(twoSizes,{records:{[asset]:{...record,keep_materials:false}},materials,kit});
assert.equal(grouped.byCopy.get('b:item'),grouped.byCopy.get('b:other'));
assert.equal(grouped.looks.get(grouped.byCopy.get('b:item')).scale,2);
assert.equal(grouped.looks.get(grouped.byCopy.get('b:item')).density,30);
twoSizes.buildings[0].items[0].normal_maps = false;
const split = planLooks(twoSizes,{records:{[asset]:{...normalRecord,keep_materials:false}},materials,kit});
assert.notEqual(split.byCopy.get('b:item'),split.byCopy.get('b:other'));

const {applyObject,fitOpening} = await import(file('static/twin/objects.js'));
const {fixtureModelTransform} = await import(file('static/twin/model_anchors.js'));
const {fireplaceModelPlacement} = await import(file('static/twin/effects/fireplace_fixtures.js'));
const {roomFireplace,roomFireplaceBodyFrame} = await import(file('static/twin/room_fireplaces.js'));
const {porchFireplace,porchFireplaceFrame} = await import(file('static/twin/porch_fireplaces.js'));
const {yardFireplace,yardFireplaceFrame} = await import(file('static/twin/yard_fireplaces.js'));
const bounds = {size:[2,3,1]}, ft = .3048;
const same = (a,b) => assert.ok(Math.abs(a-b)<1e-8,`${a} vs ${b}`);
const copyOf = (kind,piece,host={}) => ({piece,host:{kind,...host}});
const viewerModel = () => {
  const root = new THREE.Group();
  root.add(new THREE.Mesh(new THREE.BoxGeometry(...bounds.size),new THREE.MeshStandardMaterial()));
  return root;
};
const object = {scale:2,scale_axes:[.6,1.3,1.1],mirror_x:true};
for (const kind of ['item','furniture','planting']) {
  const viewer = applyObject(viewerModel(),object);
  same(copyScale(copyOf(kind,object),bounds),Math.max(...viewer.scale.toArray().map(Math.abs))*ft);
}
const fixture = {...object,at:[0,0,8]};
same(copyScale(copyOf('fixture',fixture),bounds),Math.max(...fixtureModelTransform(fixture,bounds).scale));
for (const kind of ['door','window']) {
  const opening = {kind,width:5,sill:kind==='window'?3:0,head:7};
  same(copyScale(copyOf('opening',opening),bounds),Math.max(...fitOpening(viewerModel(),5,7-opening.sill,.5).scale.toArray())*ft);
}
const gate = {at:[5,0],width_ft:4,height_in:80}, porch = {id:'p',level:'level',polygon:[[0,0],[12,0],[12,9],[0,9]],
  sides:{type:'railing',rail_in:36},doors:[gate]};
const house = {id:'home',levels:[{id:'level',elevation:0,ceiling:9}],porches:[porch],
  rooms:[{id:'room',level:'level',polygon:[[0,-6],[12,-6],[12,0],[0,0]]}],
  walls:[{id:'wall',level:'level',from:[0,-6],to:[12,-6],thickness:.5,exterior:true}]};
same(copyScale(copyOf('porch_door',gate,{building:'home',porch:'p'}),bounds,{buildings:[house]}),
  Math.max(...fitOpening(viewerModel(),4,3,.125).scale.toArray())*ft);
const indoor = {at:4,host:{wall:'wall',side:'left'}}, outdoors = {at:[5,0]};
for (const [kind,piece,parsed,frame] of [
  ['room_fireplace',indoor,roomFireplace(indoor),roomFireplaceBodyFrame(house,indoor)],
  ['porch_fireplace',outdoors,porchFireplace(outdoors),porchFireplaceFrame(house,{...porch,kind:'porch'},outdoors)],
  ['yard_fireplace',outdoors,yardFireplace(outdoors),yardFireplaceFrame(outdoors)],
]) {
  assert.ok(frame,kind);
  const fitted = fireplaceModelPlacement(house,0,0,frame,parsed,bounds,{copySizeMeters:bounds.size});
  same(copyScale(copyOf(kind,piece,{building:'home',porch:'p'}),bounds,{buildings:[house]}),Math.max(...fitted.feetScale)*ft);
}
same(copyScale(copyOf('bed_plant',{size:[4,3,7]}),bounds),3*ft);
{
  const {buildTwin}=await import(file('static/twin/twin_generator.js'));
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  const outline=[[0,0],[40,0],[40,28],[0,28]], row={...record,id:asset,keep_materials:false,size:[.5,.6,.3],files:{'model.glb':{}}};
  rememberImport(row);
  const model=type=>({type,model:asset,upper:{type:'none'}});
  const kitchen={id:'run:0',at:20,host:{wall:'south',side:'left'},elements:[
    {...model('range'),upper:{type:'microwave',model:asset}},model('oven_tower'),model('dishwasher'),model('fridge'),
    {...model('sink'),faucet_model:asset},
  ]};
  const bath={id:'run:1',kind:'bath',at:10,host:{wall:'west',side:'left'},elements:[
    {...model('vanity'),width_in:60,sinks:2,faucet_model:asset,upper:{type:'mirror',model:asset}},
    {type:'shower',variant:'walk_in',width_in:36,fixtures:[{kind:'head',wall:'back',model:asset}]},
    model('toilet'),{...model('tub'),faucet_model:asset},
  ]};
  const builtIn={id:'run:5',kind:'built_in',at:29,host:{wall:'south',side:'left'},top:{height_in:96},
    elements:[{type:'shelves',width_in:24}, {...model('laundry'),width_in:60}]};
  const island={id:'run:6',kind:'island',at:[14,12],rotation:15,host:{floor:'room'},
    elements:[model('rangetop'),{...model('sink'),faucet_model:asset}]};
  const floorTub={id:'run:7',kind:'bath_floor',at:[26,19],host:{floor:'room'},
    elements:[{type:'freestanding_tub',model:asset,variant:'oval',width_in:66,faucet_model:asset}]};
  const redUpper={id:'run:8',kind:'bath',at:28,host:{wall:'west',side:'left'},uppers:{bottom_in:36},
    elements:[{...model('vanity'),upper:{type:'medicine',model:asset}}]};
  const runs={units:'ft',site:{terraces:[]},buildings:[{id:'slots',position:[0,0],levels:[{id:'L',elevation:0,ceiling:9,outline}],
    rooms:[{id:'room',level:'L',polygon:outline}],walls:[
      {id:'south',level:'L',from:[0,0],to:[40,0],height:9,thickness:.5},
      {id:'west',level:'L',from:[0,28],to:[0,0],height:9,thickness:.5},
    ],roof:{sections:[]},runs:[kitchen,bath,{...kitchen,id:'run:2',state:'ghost'},{...bath,id:'run:3',state:'proposal'},
      {...kitchen,id:'run:4',host:{wall:'gone',side:'left'}},builtIn,island,floorTub,redUpper]}]};
  const reads=new Set(), prior=globalThis.fetch;
  const {runError}=await import(file('static/twin/kitchen_runs.js'));
  for (const run of [kitchen,bath,builtIn,island,floorTub,redUpper]) assert.equal(runError(runs.buildings[0],run),null,run.id);
  window.chfBase='http://localhost/';
  globalThis.fetch=async()=>new Response('',{status:404});
  try {
    const generated=buildTwin(runs,{},'low',{viewing:true,looks:{byCopy:new Map(),keyFor:id=>{reads.add(id);return null;}}});
    await generated.ready;
  } finally {globalThis.fetch=prior;}
  const copies=modelCopies(runs,{}).filter(copy=>copy.host.kind==='run_model');
  assert.deepEqual(new Set(copies.map(copy=>copy.id)),reads);
  assert.ok(copies.length>=10,[...reads].join(', '));
  assert.ok(copies.some(copy=>copy.id.includes(':fixture:')));
  assert.ok(copies.some(copy=>copy.id.endsWith(':faucet')));
  assert.ok(copies.some(copy=>copy.host.partFinish&&copyLook(copy,row).reason==='part_finish'));
  for (const [run,index] of [[0,'0:upper'],[1,'0:basin:1'],[1,'0:faucet:1'],[1,'2:toilet'],[1,'3:spout'],
    [5,'1'],[6,'1:faucet'],[7,'0:tub'],[7,'0:filler'],[8,'0:upper']])
    assert.ok(reads.has(`slots:run:${run}:element:${index}`),`generator uses ${run} ${index}`);
  assert.equal(copies.find(copy=>copy.id==='slots:run:8:element:0:upper').host.partFinish,false);
  const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
  const {runModelRecordPlacement}=await import(file('static/twin/run_model_fit.js'));
  const indexed=new Map(copies.map(copy=>[copy.id,copy]));
  const building=runs.buildings[0],level=building.levels[0];
  buildKitchenRuns({THREE,modelSlotsOnly:true,boxGeometry:(...args)=>new THREE.BoxGeometry(...args),
    bakeMatrix:(g,m)=>g.applyMatrix4(m),use(){},buildApplianceModel:slot=>{
      if (!slot.measureOnly) {
        const copy=indexed.get(`slots:${slot.run.id}:element:${slot.index}`);
        assert.equal(copy?.asset,slot.element.model);
        assert.equal(copy?.host.partFinish,!!slot.partFinish);
      }
      return runModelRecordPlacement(row,slot);
    }},{building,runs:building.runs,level,group:new THREE.Group(),tier:'low'});
}
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
