"""Which part of a street house each finish is, and what a pick does (colours.js).

Run from chauffeur/: python tests/test_twin_neighbourhood_colours_js.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_twin_neighbourhood_types_js import LOADER
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const C=await import(file('static/twin/neighbourhood/colours.js'));
const L=await import(file('static/twin/neighbourhood/light.js'));
const fs=await import('node:fs');
let failed=0;
const test=async(name,fn)=>{try{await fn();console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
const s=(slot,id,accent)=>({slot,id,role:slot,...(accent?{accent}:{})});
const row=(slot,area)=>({slot,area});
const TRIM=s('trim','painted_trim'),LAP=s('cladding','lap_siding_smooth'),SHINGLE=s('roof','architectural_shingle');

await test('records keep what is valid and drop the rest',()=>{
  assert.deepEqual(C.cleanPicks({colours:{wall:'#AABBCC',door:'red',chimney:'#000000'},materials:{wall:'stucco',roof:'brick',door:'brick'}}),
    {colours:{wall:'#aabbcc'},materials:{wall:'stucco'}});
  for(const bad of [null,undefined,4,'x',[],{},{colours:[]},{colours:{wall:3}},{materials:{wall:'__proto__'}}])assert.equal(C.cleanPicks(bad),null);
});
await test('one choice per look',()=>{
  assert.ok(C.MATERIAL_CHOICES.wall.includes('stucco'));assert.ok(!C.MATERIAL_CHOICES.wall.includes('plaster'));
  assert.equal(C.MATERIAL_CHOICES.wall.length,11);assert.equal(C.MATERIAL_CHOICES.roof.length,6);
});
await test('area comes out in square feet',()=>{
  const m=.3048;assert.ok(Math.abs(C.meshAreaFt2({position:[0,0,0,10*m,0,0,10*m,9*m,0,0,9*m,0],index:[0,1,2,0,2,3]})-90)<1e-6);
});
await test('fixed colours give way to their own part only',()=>{
  const dark=s('trim','painted_trim','#223344'),h=C.houseParts([row(LAP,900),row(TRIM,300),row(dark,60),row(s('door','painted_trim','#aa1111'),20),row(SHINGLE,900)]);
  assert.deepEqual(h.parts,['wall','trim','trim2','door','roof']);
  const picks={colours:{trim:'#ffffff',door:'#00ff00'},materials:{}};
  assert.equal(C.pickedFinish(TRIM,h,picks).colour,'#ffffff');assert.equal(C.pickedFinish(dark,h,picks).colour,null);
  assert.equal(C.pickedFinish(s('door','painted_trim','#aa1111'),h,picks).colour,'#00ff00');
  assert.deepEqual(C.pickedFinish(LAP,h,picks),{id:LAP.id,colour:null});assert.deepEqual(C.pickedFinish(LAP,h,null),{id:LAP.id,colour:null});
});
await test('a brick chimney is not a second wall colour, and brick keeps its own',()=>{
  const brick=s('cladding','brick_red'),h=C.houseParts([row(LAP,900),row(brick,250),row(TRIM,300),row(SHINGLE,900)]);
  assert.ok(!h.parts.includes('wall2'));
  assert.equal(C.pickedFinish(brick,h,{colours:{wall:'#112233',wall2:'#445566'}}).colour,null);
  const b=C.houseParts([row(brick,900),row(LAP,200),row(TRIM,300),row(SHINGLE,900)]);
  assert.deepEqual(b.parts,['wall','wall2','trim','roof']);
  assert.equal(C.pickedFinish(brick,b,{colours:{wall:'#112233'}}).colour,null);
  assert.deepEqual(C.pickedFinish(brick,b,{colours:{wall:'#112233'},materials:{wall:'painted_brick'}}),{id:'brick_painted',colour:'#112233'});
  assert.equal(C.pickedFinish(s('porch','beadboard'),b,{colours:{wall:'#112233'}}).colour,null);
});
await test('a material moves the main finish only, and the foundation stays',()=>{
  const batten=s('cladding','board_and_batten'),h=C.houseParts([row(LAP,900),row(batten,200),row(TRIM,300),row(SHINGLE,900)]);
  const picks={colours:{wall:'#112233'},materials:{wall:'board_and_batten',roof:'slate'}};
  assert.deepEqual(C.pickedFinish(LAP,h,picks),{id:'board_and_batten',colour:'#112233'});
  assert.deepEqual(C.pickedFinish(batten,h,picks),{id:'board_and_batten',colour:null});
  assert.deepEqual(C.pickedFinish({...batten,part:'wall'},h,picks),{id:'board_and_batten',colour:'#112233'});
  assert.equal(C.pickedFinish(SHINGLE,h,picks).id,'slate_roof');
  for(const id of ['brick_red','concrete_floor_02','painted_trim'])assert.deepEqual(C.pickedFinish(s('foundation',id),h,picks),{id,colour:null});
});
await test('a plain garage door follows the trim until it is picked',()=>{
  const door=s('garage','painted_trim'),h=C.houseParts([row(LAP,900),row(TRIM,300),row(door,100),row(SHINGLE,900)]);
  assert.equal(C.pickedFinish(door,h,{colours:{trim:'#ffffff'}}).colour,'#ffffff');
  assert.equal(C.pickedFinish(door,h,{colours:{trim:'#ffffff',garage:'#111111'}}).colour,'#111111');
  assert.equal(C.pickedFinish(s('garage','painted_trim','#333333'),h,{colours:{trim:'#ffffff'}}).colour,null);
});
await test('every finish of every shipped plan is on the card or listed as not offered',()=>{
  const dir='static/twin/neighbourhood/light/',seen=new Set();let plans=0;
  for(const name of fs.readdirSync(dir).filter(n=>n.endsWith('.bin'))){
    const house=L.decodeLight(fs.readFileSync(dir+name)),rows=house.meshes.map(m=>row(m.slot,C.meshAreaFt2(m))),h=C.houseParts(rows);plans++;
    for(const part of ['wall','trim','door','roof'])assert.ok(h.parts.includes(part),`${house.id} has no ${part}`);
    const used=new Set();
    for(const {slot,area} of rows){const part=h.partOf(slot);
      if(part){used.add(part);assert.ok(h.parts.includes(part),`${house.id}: ${JSON.stringify(slot)} is ${part}, not offered`);continue;}
      const why=slot.slot==='glass'?'glass':slot.naturalFloor?'floor':['concrete_floor_02','wood_planks'].includes(slot.id)?'slab':slot.slot==='foundation'?'foundation'
        :slot.slot==='porch'&&slot.accent?'porch piece in a fixed colour':slot.slot==='cladding'&&slot.accent?'third wall finish':null;
      assert.ok(why,`${house.id}: ${JSON.stringify(slot)} ${area.toFixed(0)} sq ft is neither offered nor listed`);seen.add(why);
    }
    for(const part of h.parts)assert.ok(used.has(part),`${house.id} offers ${part} with nothing to colour`);
    if(process.env.SHOW)console.log(house.id,h.parts.join(' '),JSON.stringify(h.main));
  }
  assert.equal(plans,42);console.log('not offered: '+[...seen].join(', '));
});
if(failed)process.exit(1);
"""


def test_street_house_parts():
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code is None:
        return
    assert code == 0


if __name__ == '__main__':
    test_street_house_parts()
