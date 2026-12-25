from twin_live_node_rig import run

DRIVER = r"""
const {copyLook, modelCopies, lookKey, planLooks} = await import(file('static/twin/model_looks.js'));
const {authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
const {keyInputs} = await import(file('static/twin/bake/key_inputs.js'));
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

for (const placed of modelCopies(revised,kit)) {
  placed.piece.texture_density = 80;
  placed.piece.keep_materials = true;
}
assert.equal(authoredGeometry(plan),authoredGeometry(revised));
assert.deepEqual(keyInputs({plan}),keyInputs({plan:revised}));
assert.equal(occluderInputs(record),occluderInputs({...record,texture_density:90,keep_materials:false}));
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
