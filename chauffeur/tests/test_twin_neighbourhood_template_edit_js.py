"""Street edits use real server round trips, without household data."""
import os
import sys
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from twin_editor_dom import run_node

DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/static/twin/neighbourhood/'+p).href;
const {templateFromEdit}=await import(file('template_edit.js'));
const {templateProblems,stretchPlan,translatePlan,templateFootprint,axisLimit,pickTemplate,pickShrunkTemplate}=await import(file('templates.js'));
const outputs=[],fixedBoth=[];
function check(t,label){
 if(t.fixed_axes?.length===2)fixedBoth.push(label);
 assert.deepEqual(templateProblems(t),[],label);
 assert.deepEqual(stretchPlan(t.plan,t,[0,0]),t.plan);
 for(const [k,axis]of ['x','y'].entries())for(const sign of [-1,1]){
  const d=[0,0];d[k]=sign*axisLimit(t,axis)*(k?t.depth_ft:t.frontage_ft);
  const p=stretchPlan(t.plan,t,d),b=p.buildings[0];
  for(const w of b.walls){
   const length=Math.hypot(...w.to.map((v,i)=>v-w.from[i]));
   const oo=b.openings.filter(o=>o.wall===w.id);
   for(const o of oo){assert.ok(o.at-o.width/2>=-1e-5,label+' opening start '+o.id);assert.ok(o.at+o.width/2<=length+1e-5,label+' opening end '+o.id+' '+JSON.stringify({d,length,o,zones:t.elastic}));}
   for(const [i,o]of oo.entries())for(const v of oo.slice(i+1))if(o.head>v.sill+1e-6&&v.head>o.sill+1e-6)
    assert.ok(Math.abs(o.at-v.at)>=(o.width+v.width)/2-1e-5,label+' overlapping '+o.id+' / '+v.id);
  }
 }
 outputs.push({label,template:t});
}
for(const row of input.rows){
 const {base,opened}=row;
 assert.deepEqual(templateFromEdit(base,opened,structuredClone(opened)),{template:base,notes:[]},base.id+' unchanged');
 if(input.repeatOnly)continue;
 const renamed=structuredClone(opened);renamed.buildings[0].name='A new label';
 assert.deepEqual(templateFromEdit(base,opened,renamed).template,base);
 if(base.id==='neo_traditional_b'){
  const e=structuredClone(opened);e.buildings[0].roof.sections[0].pitch+=1;
  const result=templateFromEdit(base,opened,e).template;
  assert.equal(axisLimit(result,'y'),axisLimit(base,'y'),'the unchanged narrow authored axis stays free');
 }
 // A small edit costs a house nothing else: no part goes, no stretch is lost.
 for(const [label,edit]of Object.entries({
  siding:b=>{b.materials.siding={...b.materials.siding,color:'#123456'};},
  narrower:b=>{b.openings.find(o=>o.kind==='window').width-=.1;},
  fewer:b=>{b.openings.splice(b.openings.findIndex(o=>o.kind==='window'),1);},
 })){
  const e=structuredClone(opened),want=structuredClone(base.plan);edit(e.buildings[0]);edit(want.buildings[0]);
  const {template}=templateFromEdit(base,opened,e),a=template.plan.buildings[0],b=want.buildings[0];
  for(const kind of ['walls','openings','porches','rooms','chimneys','fixtures','levels'])
   assert.deepEqual((a[kind]||[]).map(v=>v.id).sort(),(b[kind]||[]).map(v=>v.id).sort(),base.id+' '+label+' '+kind);
  assert.deepEqual(a.roof,b.roof,base.id+' '+label+' roof');
  assert.equal(a.materials.siding.color,b.materials.siding.color);
  for(const key of ['fixed_axes','max_stretch','class','frontage_ft','depth_ft','fit_outline'])assert.deepEqual(template[key],base[key],base.id+' '+label+' '+key);
 }
 if(base.id==='saltbox_a'){
  const e=structuredClone(opened),b=e.buildings[0];b.roof.sections=b.roof.sections.filter(s=>s.id!=='rear-porch');
  const porch=templateFromEdit(base,opened,e).template.plan.buildings[0].porches.find(p=>p.id==='rear-porch');
  assert.ok(porch&&!porch.roof,'a porch outlives its roof');
 }
 if(!['cape_cod_a','colonial_c','suburban_1990s_a','ranch_b','modern_box_a','dutch_colonial_a'].includes(base.id))continue;
 const edits={
  pitch:b=>{b.roof.sections[0].pitch+=1;},
  remove:b=>{b.openings.splice(b.openings.findIndex(o=>o.kind==='window'),1);},
  colour:b=>{b.walls[0].faces={...b.walls[0].faces,right:{...b.materials.siding,...b.walls[0].faces?.right,color:'#123456'}};},
  reorder:b=>{b.walls.reverse();},
  wall:b=>{
   const w=b.walls.filter(w=>w.exterior&&base.plan.buildings[0].walls.some(v=>v.id===w.id&&JSON.stringify([v.from,v.to])===JSON.stringify([w.from,w.to])))
    .sort((a,b)=>Math.hypot(...b.to.map((v,k)=>v-b.from[k]))-Math.hypot(...a.to.map((v,k)=>v-a.from[k])))[0];
   const ends=[...w.from,...w.to],axis=Math.abs(w.to[0]-w.from[0])>1e-5?1:0;
   const delta=(w.from[axis]+w.to[axis])/2<0?-2:2;
   // Move the full straight wall run, including its joined garage segment.
   for(const v of b.walls.filter(v=>v.level===w.level)){
    const old=[structuredClone(v.from),structuredClone(v.to)];
    for(const key of ['from','to'])if(Math.abs(v[key][axis]-ends[axis])<1e-5)v[key][axis]+=delta;
    if(v.footprint)v.footprint=v.footprint.map(p=>{const i=Math.hypot(...p.map((n,k)=>n-old[0][k]))<=Math.hypot(...p.map((n,k)=>n-old[1][k]))?0:1;return p.map((n,k)=>n+v[i?'to':'from'][k]-old[i][k]);});
   }
   for(const room of b.rooms.filter(r=>r.level===w.level))for(const p of room.polygon||[])if(Math.abs(p[axis]-ends[axis])<1e-5)p[axis]+=delta;
  },
  dormer:b=>{const s=structuredClone(b.roof.sections[0]);s.id='added-dormer';s.roof_group='added-dormer';s.rect=[-2,-2,2,2];b.roof.sections.push(s);},
  window:b=>{
   let target;
   for(const [k,axis]of ['x','y'].entries())for(const [a,z]of base.elastic?.[axis]||[])for(const w of b.walls){
    const at=(a+z)/2,len=Math.hypot(...w.to.map((v,i)=>v-w.from[i]));
    if(w.exterior&&!/garage/.test(w.id)&&Math.abs(w.to[k]-w.from[k])>10&&at>Math.min(w.from[k],w.to[k])+.5&&at<Math.max(w.from[k],w.to[k])-.5){target={w,at:len*(at-w.from[k])/(w.to[k]-w.from[k])};break;}
   }
   assert.ok(target,base.id+' window in an authored zone');const {w,at}=target;
   const o=structuredClone(b.openings.find(o=>o.kind==='window'));o.id='added-window';o.wall=w.id;o.width=.5;o.at=at;o.head=(w.height??b.levels.find(l=>l.id===w.level).ceiling)-.1;o.sill=o.head-.4;b.openings.push(o);
  },
 };
 if(base.id==='cape_cod_a')edits.moveDormer=b=>{const s=b.roof.sections.find(s=>/dormer/.test(s.id));s.rect[0]+=.25;s.rect[2]+=.25;};
 for(const [label,edit]of Object.entries(edits)){
  const e=structuredClone(opened);edit(e.buildings[0]);
  let result;try{result=templateFromEdit(base,opened,e);}catch(error){throw new Error(base.id+' '+label+': '+error.message);}
  assert.deepEqual(result.notes,[]);check(result.template,base.id+' '+label);
  if(label==='colour')assert.equal(result.template.accent_finishes.filter(p=>p.join('.')==='buildings.0.walls.0.faces.right').length,1);
  if(label==='reorder')for(const path of base.accent_finishes||[]){
   let before=base.plan,after=result.template.plan;const expected=[];
   for(const k of path){const next=Array.isArray(before)&&before[k]?.id?after.findIndex(v=>v.id===before[k].id):k;expected.push(next);before=before[k];after=after[next];}
   assert.ok(result.template.accent_finishes.some(p=>JSON.stringify(p)===JSON.stringify(expected)));assert.deepEqual(after,before);
  }
 }
 const moved=structuredClone(opened);moved.buildings[0].position=[7,7];check(templateFromEdit(base,opened,moved).template,base.id+' moved');
 const extra=structuredClone(opened);extra.buildings.push({...structuredClone(extra.buildings[0]),id:'other'});extra.garden={beds:[]};
 assert.deepEqual(templateFromEdit(base,opened,extra).notes,['Other buildings were left out.','The garden was left out.']);
 const missing=structuredClone(opened);missing.buildings=[];assert.throws(()=>templateFromEdit(base,opened,missing),/house|building/i);
 const turned=structuredClone(opened);turned.buildings[0].rotation=90;assert.throws(()=>templateFromEdit(base,opened,turned),/turn|street/i);
 const stepped=structuredClone(opened);stepped.buildings[0].footprint=[[-20,-15],[20,-15],[20,15],[15,15],[15,-5],[5,-5],[5,15],[-5,15],[-5,-5],[-15,-5],[-15,15],[-20,15]];
 assert.throws(()=>templateFromEdit(base,opened,stepped),/too many steps/);
 const fixed=structuredClone(base);fixed.fixed_axes=['x','y'];delete fixed.max_stretch;fixed.elastic={x:[],y:[]};delete fixed.stretch;
 assert.deepEqual(templateProblems(fixed),[]);assert.ok(pickTemplate([fixed],templateFootprint(fixed),'test'));assert.ok(pickShrunkTemplate([fixed],templateFootprint(fixed).map(p=>p.map(v=>v*.85)),'test'));
 assert.deepEqual(stretchPlan(fixed.plan,fixed,[0,0]),fixed.plan);assert.throws(()=>stretchPlan(fixed.plan,fixed,[1,0]));
}
writeFileSync(input.output,JSON.stringify(outputs));
console.log('ok 42 unchanged plans, six edit families, finishes, refusals and fixed axes');
if(!input.repeatOnly)console.log('Edits fixed both ways: '+JSON.stringify(fixedBoth));
"""


def main():
    with tempfile.TemporaryDirectory(prefix='template-edit-', ignore_cleanup_errors=True) as scratch:
        with patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
            from services import twin_street_houses as street, twin_store as store, twin_plan
            with patch.object(store, 'DATA_DIR', scratch):
                rows = [dict(base=json.loads(path.read_text(encoding='utf-8')),
                             opened=street.open_work(ident, 'original')['opened'])
                        for ident, path in street.builtins().items()]
                output = Path(scratch) / 'results.json'
                code, text = run_node(DRIVER, dict(root=ROOT.as_posix(), rows=rows, output=str(output)))
                print(text)
                assert code == 0
                import base64
                again = []
                for case in json.loads(output.read_text(encoding='utf-8')):
                    t = case['template']
                    normalized, notes = twin_plan.normalize(t['plan'])
                    assert (normalized, notes) == (t['plan'], []), (case['label'], notes)
                    row = street.open_work(t['id'])
                    light = (street.ASSETS / 'light' / (t['id'] + '.bin')).read_bytes()
                    street.save_copy(t['id'], dict(round=row['round'], generation=row['generation'], template=t,
                        light=base64.b64encode(light).decode(), thumbnail=None))
                    reopened = street.open_work(t['id'], 'copy')
                    assert reopened['template'] == t
                    assert street.open_work(t['id'])['template'] == t
                    again.append(dict(base=t, opened=reopened['opened']))
                print('ok edited plans normalize and save as copies')
                from tools.neighbourhood_template import compile_trace, axis_limit
                trace = json.loads((street.ASSETS / 'templates/cape_cod_a.trace.json').read_text(encoding='utf-8'))
                trace['fixed_axes'] = ['x', 'y']
                trace['elastic'] = {'x': [], 'y': []}
                trace.pop('max_stretch', None)
                fixed = compile_trace(trace)
                assert fixed['fixed_axes'] == ['x', 'y'] and 'max_stretch' not in fixed
                assert axis_limit(fixed, 'x') == axis_limit(fixed, 'y') == 0
                for axes in ([], ['x', 'x'], ['z'], ['x', 'y', 'x']):
                    try:
                        compile_trace(dict(trace, fixed_axes=axes))
                    except ValueError:
                        pass
                    else:
                        raise AssertionError('Invalid fixed axes accepted')
                code, text = run_node(DRIVER, dict(root=ROOT.as_posix(), rows=again,
                    output=str(output), repeatOnly=True))
                print(text)
                assert code == 0


if __name__ == '__main__':
    main()
