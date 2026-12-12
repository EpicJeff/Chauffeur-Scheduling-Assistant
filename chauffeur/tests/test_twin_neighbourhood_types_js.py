"""Task 12: pure types and the server's real plan normalizer. Scratch in TEMP."""
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node


def fixtures():
    from tools.demo_seed import neighbourhood_demo
    from services import twin_neighbourhood_houses as houses
    captured = []
    original = houses.record

    def record(*args, **kwargs):
        captured.append(copy.deepcopy(args[4]))
        return original(*args, **kwargs)

    houses.record = record
    try:
        result = {}
        for style in ('plan', 'brick'):
            data = neighbourhood_demo(style)
            result[style] = dict(records=data['houses'], profile=captured[-1])
        return result
    finally:
        houses.record = original


LOADER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {registerHooks} from 'node:module';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/'+p).href;
registerHooks({resolve(spec,ctx,next){
 if(spec==='three')return {url:file('static/vendor/three-r187/three.module.js'),shortCircuit:true};
 if(spec.startsWith('three/addons/'))return {url:file('static/vendor/three-r187/addons/'+spec.slice(13)),shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')?{...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);}});
const {houseTypes,typePlan,fitHouse,palette}=await import(file('static/twin/neighbourhood/types.js'));
"""

DRIVER = LOADER + r"""
const plans=[];
for(const [style,{records,profile}]of Object.entries(input.fixtures))for(const tier of ['high','low']){
 const opts={tier,centre:[0,0],seed:39},a=houseTypes(records,profile,opts);
 assert.deepEqual(a,houseTypes(records,profile,opts));
 assert.deepEqual(a,houseTypes([...records].reverse(),profile,opts),'input order cannot change types');
 assert.ok(a.types.length<=(tier==='high'?16:8));
 const distance=h=>Math.hypot((Math.min(...h.outline.map(p=>p[0]))+Math.max(...h.outline.map(p=>p[0])))/2,(Math.min(...h.outline.map(p=>p[1]))+Math.max(...h.outline.map(p=>p[1])))/2);
 const nearest=[...records].sort((a,b)=>distance(a)-distance(b)||a.id.localeCompare(b.id)).slice(0,12);
 assert.equal(a.types.filter(t=>t.own).length,tier==='high'?12:0);
 if(tier==='high')for(const h of nearest){const t=a.types.find(t=>t.id===a.assign[h.id].type);assert.ok(t.own);assert.equal(t.record.id,h.id);assert.ok(a.assign[h.id].error<1e-7);}
 assert.ok(a.types.some(t=>t.outlineClass==='L'));
 for(const t of a.types){const p=typePlan(t,profile);plans.push(p);assert.equal(p.buildings.length,1);assert.deepEqual(p.site,{});assert.ok(p.buildings[0].rooms.length===0);}
 for(const h of records){const f=a.assign[h.id];assert.ok(f.scale.every(s=>s>=.9&&s<=1.1));assert.match(f.palette.wall,/^#[0-9a-f]{6}$/);assert.deepEqual(palette(h,profile,39),palette(h,profile,39));}
 console.log('ok deterministic types, caps, own outlines and L',style,tier,a.types.length);
}
const profile=input.fixtures.plan.profile,base=structuredClone(input.fixtures.plan.records[0]);
base.id='L';base.local={origin:[0,0],angle_deg:0};base.front=0;
base.outline=[[0,0],[40,0],[40,12],[16,12],[16,30],[0,30]];
const other=structuredClone(base);other.id='rectangle';other.outline=[[0,0],[40,0],[40,30],[0,30]];
const types=houseTypes([base,other],profile,{tier:'low',seed:1}).types;
for(const mirror of [false,true])for(const angle of [0,.51,Math.PI/2]){
 const h=structuredClone(base);h.id='copy';h.local.angle_deg=angle*180/Math.PI;h.local.origin=[100,-90];
 h.outline=base.outline.map(([x,y])=>{x*=mirror?-1:1;return [100+x*Math.cos(angle)-y*Math.sin(angle),-90+x*Math.sin(angle)+y*Math.cos(angle)];});
 // Reversing winding must not turn the street-facing side inward.
 const fit=fitHouse(h,types);assert.equal(fit.type,types.find(t=>t.outlineClass==='L').id);assert.ok(fit.error<1e-7,JSON.stringify(fit));assert.equal(fit.mirror,mirror);
 assert.ok(fit.scale.every(s=>s>=.9&&s<=1.1));
}
const dense=Array.from({length:70},(_,i)=>{const h=structuredClone(other);h.id='dense-'+i;h.local.origin=[i%10*20,Math.floor(i/10)*20];h.outline=h.outline.map(([x,y])=>[x+h.local.origin[0],y+h.local.origin[1]]);return h;});
const d=houseTypes(dense,profile,{tier:'low',seed:7});
for(let i=0;i<dense.length;i++)for(let j=0;j<i;j++)assert.notEqual(JSON.stringify([d.assign[dense[i].id].type,d.assign[dense[i].id].palette]),JSON.stringify([d.assign[dense[j].id].type,d.assign[dense[j].id].palette]));
assert.deepEqual(houseTypes([],profile,{tier:'high'}),{types:[],assign:{}});
const varied=dense.map((r,i)=>{const h=structuredClone(r);h.storeys=1+i%4;h.outline=h.outline.map(([x,y])=>[x*(1+i*.1),y]);h.sections[0].kind=['gable','hip','flat'][i%3];if(i%2)h.openings=[{kind:'garage',edge:0,at_ft:12,width_ft:9,height_ft:7,sill_ft:0,storey:0}];return h;});
for(const tier of ['high','low'])assert.ok(houseTypes(varied,profile,{tier,seed:23}).types.length<=(tier==='high'?16:8),'merge overfull signature clusters');
const oversized=structuredClone(other);oversized.outline=oversized.outline.map(([x,y])=>[x*2,y*2]);assert.deepEqual(fitHouse(oversized,types.filter(t=>t.outlineClass==='rectangle')).scale,[1.1,1.1]);
const garage=structuredClone(types.find(t=>t.outlineClass==='rectangle'));
garage.record.openings=[{kind:'garage',edge:0,at_ft:10,width_ft:9,height_ft:7,sill_ft:0,storey:0}];
plans.push(typePlan(garage,profile));assert.equal(plans.at(-1).buildings[0].openings[0].kind,'garage');
console.log('ok rotated/mirrored exact fitting, dense palette separation, empty input');
console.log('PLANS '+JSON.stringify(plans));
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, dict(root=ROOT.as_posix(), fixtures=fixtures()))
    for line in out.splitlines():
        if line.startswith('PLANS '):
            from services.twin_plan import normalize
            plans = json.loads(line[6:])
            for plan in plans:
                normalized, notes = normalize(plan)
                assert not notes, notes
                b, nb = plan['buildings'][0], normalized['buildings'][0]
                for key in ('walls', 'openings', 'levels', 'porches'):
                    assert len(b[key]) == len(nb[key]), key
                assert len(b['roof']['sections']) == len(nb['roof']['sections'])
            print(f'ok services.twin_plan.normalize: {len(plans)} plans, no dropped parts or notes')
        else:
            print(line)
    sys.exit(1 if code is None else code)
