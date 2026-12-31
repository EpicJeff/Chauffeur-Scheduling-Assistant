"""A colour a person picks on brick shows on the street as the editor shows it.

Run from chauffeur/: python tests/test_twin_neighbourhood_painted_brick_js.py
The repaint goes through the real editor. The saved plan is baked, its light
house built, and the colour each one draws is read from the batches and from
Low, also after the house is opened again. The plans run side by side.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import twin_street_edits as E

# plan: the brick its walls or chimney came with, and that brick's own colour.
PLANS = {'foursquare_a': ('siding', 'brick_buff', '#ffffff'), 'ranch_b': ('siding', 'brick_buff', '#b99870'),
         'tudor_revival_a': ('faces', 'brick_red', '#7d4a3c')}

DRIVER = r"""
const {templateFromEdit}=await import(file('static/twin/neighbourhood/template_edit.js'));
const {templateProblems}=await import(file('static/twin/neighbourhood/templates.js'));
const {buildLightHouse}=await import(file('static/twin/neighbourhood/light_builder.js'));
const {encodeLight,decodeLight,lightBake}=await import(file('static/twin/neighbourhood/light.js'));
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
const {lowHouseSteps}=await import(file('static/twin/neighbourhood/low_houses.js'));
const {FLAT_MATERIAL_COLOURS:FLAT,UNTINTED_MATERIALS:BRICKS}=await import(file('static/twin/neighbourhood/types.js'));
const {resolveHouseParts}=await import(file('static/twin/neighbourhood/houses.js'));
const {writeFileSync}=await import('node:fs');
const {base,opened,painted,brick,own}=input,BLUE='#336699',linear=hex=>new THREE.Color(hex).toArray();
const close=(a,b,by,text)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<=by,text+': '+a.map(v=>v.toFixed(3))+' not '+b.map(v=>v.toFixed(3))));
const type=t=>{const v={id:'t',spec:{template:t.id,delta:[0,0],optional:[],colours:{wall:'#aabbcc',trim:'#eeeeee',door:'#553322',roof:'#334455'}},accentJitter:0};Object.defineProperty(v,'template',{value:t});return v;};
const fit={type:'t',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',trim:'#eeeeee',door:'#553322',roof:'#334455'}},record={id:'h',outline:[[0,0],[1,0],[1,1]]};
const light=async t=>decodeLight(encodeLight(await buildLightHouse(t,kit)));
const isBrick=s=>BRICKS.includes(s.id)&&s.slot==='cladding';
// What the batches draw: the brick map times this. Natural brick is grey and
// near one. The catalogue gives brick no average colour, as in the app, and its
// map arrives after the houses are there.
function drawn(t,baked,house,picks=null){
 const materials=new Map();
 const materialFor=(key,d)=>{const material=new THREE.MeshStandardMaterial({color:'#c3c6c2'});materials.set(material,d);return {material,colour:'#c3c6c2'};};
 const b=createTypeBatches({assign:{h:fit},records:[record],height:()=>0,picksFor:()=>picks,partsFor:()=>resolveHouseParts(house.meshes),materialFor});
 try{
  b.add(type(t),baked);
  const rows=[];
  for(const mapped of [false,true]){
   for(const [m]of materials){m.map=mapped?new THREE.Texture():null;m.color.set(mapped?'#ffffff':'#c3c6c2');m.dispatchEvent({type:'texturesattached'});}
   for(const m of b.meshes)for(const i of m.userData.instances){
    const id=m.userData.materialId,c=m.getColorAt(i.id,new THREE.Color()).multiply(m.material.color).toArray();
    if(!isBrick({slot:m.userData.slot,id}))continue;
    rows.push({id,mapped,colour:mapped?c:c.map((v,k)=>v/linear(FLAT[id])[k])});
   }
  }
  return {rows,draws:b.meshes.length};
 }finally{b.dispose();}
}
function low(t,house,picks=null){
 const steps=lowHouseSteps({selected:{types:[type(t)],assign:{h:fit}},records:[record],height:()=>0,lightFiles:new Map([[t.id,{house}]]),picksFor:()=>picks,litMaterial:new THREE.MeshBasicMaterial(),colourFor:()=>({colour:'#887766'})});
 let n;do{n=steps.next();}while(!n.done);
 const colours=new Set();for(const m of n.value.meshes){const a=m.geometry.attributes.color.array;for(let i=0;i<a.length;i+=3)colours.add([...a.slice(i,i+3)].join());}
 n.value.dispose();return colours;
}
const bytes=c=>c.map(v=>Math.round(v*255)).join();
async function look(t,picks=null){
 const house=await light(t),near=await bakeType(typePlan(type(t),picks?.materials),kit,'high');
 const slots={near:Object.values(near.slots),far:house.meshes.map(m=>m.slot)};
 return {house,slots,near:drawn(t,near,house,picks),far:drawn(t,lightBake(type(t),house),house,picks),low:low(t,house,picks)};
}
const natural=(rows,text)=>{for(const r of rows)if(r.mapped)assert.ok(Math.abs(r.colour[0]-r.colour[1])<1e-6&&r.colour[0]>.93&&r.colour[0]<1.07,text+' '+r.id+' '+r.colour);};
const wears=(rows,hex,id=brick)=>[false,true].every(mapped=>rows.some(r=>r.id===id&&r.mapped===mapped&&r.colour.every((v,i)=>Math.abs(v-linear(hex)[i])<2e-3)));
const flat=(hex,id=brick)=>bytes(linear(hex).map((v,i)=>v*linear(FLAT[id])[i]));
const spread=v=>new Set([-1,0,1].flatMap(a=>[-1,0,1].flatMap(b=>[-1,0,1].map(c=>v.split(',').map((n,k)=>Number(n)+[a,b,c][k]).join()))));
const inLow=(colours,v)=>[...spread(v)].some(x=>colours.has(x));

if(input.first){
 const {template:t,notes}=templateFromEdit(base,opened,painted);assert.deepEqual(notes,[]);assert.deepEqual(templateProblems(t),[]);
 assert.equal(base.natural_bricks,undefined);
 const shipped=await look(base),now=await look(t);
 for(const kind of ['near','far']){
  assert.ok(shipped.slots[kind].every(s=>!('painted'in s)),'a shipped plan has no paint');natural(shipped[kind].rows,'shipped '+kind);
  assert.ok(wears(now[kind].rows,BLUE),kind+' wears the colour: '+JSON.stringify(now[kind].rows));
  assert.ok(now[kind].draws<=shipped[kind].draws,kind+' draws '+now[kind].draws+', was '+shipped[kind].draws);
 }
 assert.ok(inLow(now.low,flat(BLUE)),'Low wears the colour '+[...now.low].join(' | ')+' not '+flat(BLUE));
 assert.ok(!inLow(shipped.low,flat(BLUE)));
 // One house's own colour, picked on its card, wins over the plan.
 const parts=resolveHouseParts(now.house.meshes),part=['wall','wall2'].find(p=>parts.parts.includes(p)&&now.house.meshes.some(m=>m.slot.painted&&parts.partOf(m.slot)===p));
 assert.ok(part,'the card offers the painted brick');
 const card=await look(t,{colours:{[part]:'#cc2211'},materials:{}}),red=linear('#cc2211').map((v,i)=>v/linear(FLAT[brick])[i]);
 for(const kind of ['near','far']){assert.ok(!wears(card[kind].rows,BLUE),kind);assert.ok(card[kind].rows.some(r=>r.mapped&&r.colour.every((v,i)=>Math.abs(v-red[i])<2e-3)),kind+' card '+JSON.stringify(card[kind].rows));}
 assert.ok(inLow(card.low,bytes(linear('#cc2211'))));
 // Another brick from the card is that brick, without the plan's paint.
 if(parts.main.wall.painted){
  const other=brick==='brick_red'?'brick_brown':'brick_red',key=other==='brick_red'?'brick':other,swapped=await look(t,{colours:{},materials:{wall:key}});
  for(const kind of ['near','far']){assert.ok(swapped[kind].rows.some(r=>r.id===other));natural(swapped[kind].rows,'other brick '+kind);}
 }
 writeFileSync(input.output,JSON.stringify(t));console.log('ok painted '+base.id+' near, far, Low and on the card');
}else{
 // Opened again from the saved copy, edited further, and painted back.
 const set=(plan,colour)=>{const p=structuredClone(plan);(function walk(v){if(!v||typeof v!=='object')return;if(v.id===brick&&v.color?.toLowerCase()===BLUE)v.color=colour;Object.values(v).forEach(walk);})(p);return p;};
 assert.deepEqual(templateFromEdit(base,opened,structuredClone(opened)),{template:base,notes:[]});
 const other=structuredClone(opened),b=other.buildings[0];b.openings.splice(b.openings.findIndex(o=>o.kind==='window'),1);
 const again=templateFromEdit(base,opened,other).template,now=await look(again);
 assert.deepEqual(again.natural_bricks,base.natural_bricks);
 for(const kind of ['near','far'])assert.ok(wears(now[kind].rows,BLUE),'saved again '+kind);assert.ok(inLow(now.low,flat(BLUE)));
 for(const colour of [own,'#ffffff','#FFFFFF']){
  const back=templateFromEdit(base,opened,set(opened,colour)).template,house=await light(back);assert.deepEqual(templateProblems(back),[]);
  assert.ok(house.meshes.every(m=>!m.slot.painted),colour+' is the brick itself');
  natural(drawn(back,lightBake(type(back),house),house).rows,'painted back '+colour);assert.ok(!inLow(low(back,house),flat(BLUE)));
  // And from there it can be painted once more.
  const twice=templateFromEdit(back,back.plan,(()=>{const p=structuredClone(back.plan);p.buildings[0].materials.siding={id:brick,color:'#118833'};return p;})()).template;
  const greens=(await light(twice)).meshes.filter(m=>m.slot.painted);if(input.role==='siding')assert.ok(greens.some(m=>m.slot.accent==='#118833'));
 }
 console.log('ok '+base.id+' keeps its paint when opened again, and gives it back');
}
"""


def paint(ident, role, brick):
    def places(b, m):
        if role == 'siding':
            yield from E.repaint(b, m)
        else:
            yield dict(op='batch', ops=[dict(op='set_material', target=dict(building=b['id'], wall=w['id'], side=side),
                                             material=dict(id=brick, color=E.BLUE))
                                        for w in b['walls'] for side, ref in (w.get('faces') or {}).items() if ref.get('id') == brick])
    return places


def main():
    from twin_editor_dom import run_node
    from test_twin_neighbourhood_bake_js import SETUP
    from test_twin_neighbourhood_template_walls_js import reopen
    from twin_neighbourhood_template_gate import template_kit
    import json
    kit = template_kit()

    def node(rows):
        with ThreadPoolExecutor(len(rows)) as pool:
            for code, text in pool.map(lambda row: run_node(SETUP + DRIVER, dict(row, root=ROOT.as_posix(), kit=kit), 170), rows):
                print(text)
                assert code == 0, 'a painted brick is drawn wrong'

    with tempfile.TemporaryDirectory(prefix='painted-brick-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store
        with patch.object(store, 'DATA_DIR', scratch):
            first = []
            for ident, (role, brick, own) in PLANS.items():
                editor = E.Editor(street, store, ident)
                edited = editor.first(paint(ident, role, brick))
                assert edited, (ident, editor.refused)
                first.append(dict(first=True, base=E.built(ident), opened=editor.row['opened'], painted=edited, brick=brick, own=own,
                                  role=role, output=str(Path(scratch) / f'{ident}.json')))
                editor.close()
            node(first)
            saved = [json.loads(Path(row['output']).read_text(encoding='utf-8')) for row in first]
            node([dict(row, first=False, base=t, opened=reopen(street, t)) for row, t in zip(first, saved)])


if __name__ == '__main__':
    main()
