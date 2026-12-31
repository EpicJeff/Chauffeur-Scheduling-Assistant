"""Edits made with the real editor tools become street plans, on every plan.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_ops_js.py
Four parts run side by side; each edits its plans in one Python process and
hands them to node in one file. --part K runs one of them.
"""
import collections
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from twin_editor_dom import run_node

PARTS = 4
# The editor itself refuses a few places; an operation may never quietly lose its cover.
MINIMUM = {'repaint': 42, 'delete window': 42, 'add window': 42, 'move wall': 42, 'add dormer': 41,
           'add porch': 42, 'add fireplace': 42, 'add outside fireplace': 42, 'add furniture': 42}

DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/static/twin/neighbourhood/'+p).href;
const {templateFromEdit}=await import(file('template_edit.js'));
const {templateProblems,stretchPlan,translatePlan,axisLimit}=await import(file('templates.js'));
const {roomFireplaceError}=await import(pathToFileURL(input.root+'/static/twin/room_fireplaces.js').href);
const near=(a,b,label,by=1e-5)=>assert.ok(Math.abs(a-b)<=by,`${label}: ${a} against ${b}`);
const finite=(v,path='plan')=>{if(typeof v==='number')assert.ok(Number.isFinite(v),path);else if(v&&typeof v==='object')for(const [k,w]of Object.entries(v))finite(w,path+'.'+k);};
// Two records with the same values, to the last digits a re-centring can change.
const alike=(a,b,path)=>{
 if(typeof b==='number')return near(a,b,path);
 if(!b||typeof b!=='object')return assert.equal(a,b,path);
 assert.deepEqual(Object.keys(a),Object.keys(b),path);for(const k of Object.keys(b))alike(a[k],b[k],path+'.'+k);
};
// How far the house was moved: seen on the walls that nobody touched.
const recentred=(base,t,opened,edited)=>{
 const ends=w=>[...w.from,...w.to],by=body=>new Map(body.buildings[0].walls.map(w=>[w.id,ends(w)]));
 const was=by(opened),now=by(edited),first=by(base.plan),last=by(t.plan);
 const still=[...first.keys()].filter(id=>last.has(id)&&now.has(id)&&was.get(id).every((v,i)=>Math.abs(v-now.get(id)[i])<1e-6)
  &&first.get(id).every((v,i)=>Math.abs(v-was.get(id)[i])<1e-6));
 assert.ok(still.length,base.id+' has a wall that did not move');
 const moves=still.map(id=>last.get(id).slice(0,2).map((v,k)=>v-first.get(id)[k]));
 for(const m of moves)near(Math.hypot(m[0]-moves[0][0],m[1]-moves[0][1]),0,base.id+' moved as one');
 return moves[0];
};
const centre=r=>[(r[0]+r[2])/2,(r[1]+r[3])/2];

function openings(b,label){
 for(const w of b.walls){
  const length=Math.hypot(...w.to.map((v,i)=>v-w.from[i])),oo=b.openings.filter(o=>o.wall===w.id);
  for(const o of oo)assert.ok(o.at-o.width/2>=-1e-5&&o.at+o.width/2<=length+1e-5,label+' opening off its wall '+o.id);
  for(const [i,o]of oo.entries())for(const v of oo.slice(i+1))if(o.head>v.sill+1e-6&&v.head>o.sill+1e-6)
   assert.ok(Math.abs(o.at-v.at)>=(o.width+v.width)/2-1e-5,label+' overlapping '+o.id+' / '+v.id);
 }
}
// A dormer is a record on a roof edge and a flattened roof section. The two
// must describe one dormer, before and after the plan is stretched.
function dormers(b,label,added){
 for(const d of (b.dormers||[]).filter(d=>!['ghost','proposal'].includes(d.state))){
  const s=b.roof.sections.find(s=>s.id===d.id),roof=(b.roofs||[]).find(r=>r.id===d.roof);
  assert.ok(s,label+' dormer section '+d.id);assert.ok(roof,label+' dormer roof '+d.roof);
  const a=roof.area[d.edge],z=roof.area[(d.edge+1)%roof.area.length],length=Math.hypot(z[0]-a[0],z[1]-a[1]);
  const t=[0,1].map(k=>(z[k]-a[k])/length),k=Math.abs(t[0])>.5?0:1;
  near(a[k]+t[k]*d.at,centre(s.rect)[k],label+' dormer position');
  near(s.rect[k+2]-s.rect[k],d.width,label+' dormer width');near(s.pitch,d.pitch,label+' dormer pitch');
  const front=t[k]>0===roof.area.reduce((n,p,i)=>{const q=roof.area[(i+1)%roof.area.length];return n+p[0]*q[1]-p[1]*q[0];},0)>0;
  // A traced dormer may stand back from the eave; the editor's never does.
  if(added.includes(d.id))near(k?s.rect[front?2:0]:s.rect[front?1:3],a[1-k],label+' dormer starts at its eave');
 }
}
// Each part of a porch keeps its place against the porch's own floor.
function porch(before,after,label){
 const parts=p=>[...(p.columns||[]).map(c=>c.at),...(p.stairs||[]).map(s=>s.at),...(p.sides?.skip||[])];
 const corner=(p,q)=>p.polygon.map(v=>Math.hypot(v[0]-q[0],v[1]-q[1]));
 assert.equal(parts(before).length,parts(after).length,label);
 for(const [i,p]of parts(before).entries()){
  const [n,d]=corner(before,p).reduce((best,v,j)=>v<best[1]?[j,v]:best,[0,Infinity]);
  if(d<2)near(corner(after,parts(after)[i])[n],d,label+' part leaves its corner');
 }
}
const counts={},outputs=[],failures=[];
for(const {base,opened,edits}of input.rows){
 assert.deepEqual(templateFromEdit(base,opened,structuredClone(opened)),{template:base,notes:[]},base.id+' unchanged');
 for(const [name,edited]of Object.entries(edits)){
  const label=base.id+' '+name;
  try{
   const {template:t,notes}=templateFromEdit(base,opened,structuredClone(edited));
   if(name==='add furniture'){
    // The editor saved, but nothing the street shows was changed.
    assert.deepEqual({template:t,notes},{template:base,notes:['The items were left out.']},label);
    (counts[name]??={saved:0,stretch:0,fixed:[]}).saved++;continue;
   }
   assert.deepEqual(templateProblems(t),[],label);assert.deepEqual(stretchPlan(t.plan,t,[0,0]),t.plan,label);
   const b=t.plan.buildings[0],was=opened.buildings[0],now=edited.buildings[0];
   const added=kind=>(now[kind]||[]).filter(v=>!(was[kind]||[]).some(o=>o.id===v.id)).map(v=>v.id);
   finite(t);dormers(b,label,added('dormers'));
   if(name==='repaint')assert.equal(b.materials.siding.color,'#336699');
   if(name==='delete window')assert.equal(b.openings.length,base.plan.buildings[0].openings.length-1,label);
   if(name==='add window')assert.ok(b.openings.some(o=>o.id===added('openings')[0]),label);
   if(name==='add dormer')assert.ok(b.roof.sections.some(s=>s.id===added('dormers')[0]),label);
   if(name==='add porch'){
    const id=added('porches')[0],p=b.porches.find(p=>p.id===id);
    assert.ok(p.columns.length>=4,label);assert.ok(b.roof.sections.some(s=>s.roof_group===id),label+' roof');
   }
   assert.deepEqual(notes,name==='add fireplace'?['The indoor fireplace was left out.']:[],label);
   assert.equal((b.fireplaces||[]).length,name==='add outside fireplace'?1:0,label);
   const drawn=(body,where)=>{for(const f of body.fireplaces||[])assert.equal(roomFireplaceError(body,f),null,where);};drawn(b,label);
   // An edit leaves alone every record it did not touch.
   if(name!=='move wall')for(const p of base.plan.buildings[0].porches||[]){
    assert.deepEqual(b.porches.find(v=>v.id===p.id),p,label+' porch '+p.id);
    assert.deepEqual(b.rooms.find(v=>v.id===p.id),base.plan.buildings[0].rooms.find(v=>v.id===p.id),label+' porch floor '+p.id);
   }
   // The whole house may move, to keep a changed outline in the middle.
   const shift=name==='move wall'?recentred(base,t,opened,edited):[0,0];
   const want=translatePlan(base.plan,shift).buildings[0];
   for(const kind of ['chimneys','fixtures','lights']){
    assert.equal(b[kind]?.length,want[kind]?.length,label+' '+kind);
    for(const [i,v]of (want[kind]||[]).entries())alike(b[kind][i],v,label+' '+kind+' '+i);
   }
   let stretched=0;
   for(const [k,axis]of ['x','y'].entries())for(const sign of [-1,1]){
    const limit=axisLimit(t,axis);if(!limit)continue;stretched++;
    const d=[0,0];d[k]=sign*limit*(k?t.depth_ft:t.frontage_ft);
    const p=stretchPlan(t.plan,t,d),q=p.buildings[0],where=label+' '+axis+(sign<0?' narrow':' wide');
    finite(p);drawn(q,where);openings(q,where);dormers(q,where,added('dormers'));
    for(const v of added('porches'))porch(b.porches.find(p=>p.id===v),q.porches.find(p=>p.id===v),where);
    for(const s of q.roof.sections)assert.ok(s.rect[2]>s.rect[0]&&s.rect[3]>s.rect[1],where+' roof '+s.id);
   }
   (counts[name]??={saved:0,stretch:0,fixed:[]}).saved++;if(stretched)counts[name].stretch++;else counts[name].fixed.push(base.id);
   outputs.push({label,template:t});
  }catch(e){failures.push(label+': '+e.message);}
 }
}
writeFileSync(input.output,JSON.stringify(outputs));
console.log('COUNTS '+JSON.stringify(counts));
for(const f of failures)console.log('FAIL '+f);
process.exitCode=failures.length?1:0;
"""


def part(index):
    with tempfile.TemporaryDirectory(prefix='template-ops-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store, twin_plan
        import twin_street_edits as edits
        with patch.object(store, 'DATA_DIR', scratch):
            rows = []
            for ident in sorted(street.builtins())[index::PARTS]:
                editor = edits.Editor(street, store, ident)
                row = dict(base=edits.built(ident), opened=editor.row['opened'], edits={})
                for name, (places, drawn) in edits.CORE.items():
                    plan = editor.first(places, drawn)
                    if plan is None:
                        print(f'REFUSED {name}: {ident}: {editor.refused}')
                    else:
                        row['edits'][name] = plan
                editor.close()
                rows.append(row)
            output = Path(scratch) / 'templates.json'
            code, text = run_node(DRIVER, dict(root=ROOT.as_posix(), rows=rows, output=str(output)))
            print(text)
            assert code is not None, 'Node is required'
            if output.exists():
                for case in json.loads(output.read_text(encoding='utf-8')):
                    plan = case['template']['plan']
                    if twin_plan.normalize(plan) != (plan, []):
                        print('FAIL', case['label'], 'needs repairs', twin_plan.normalize(plan)[1])
                        code = 1
    return code


def main():
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                             env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(PARTS)]
    texts = [job.communicate()[0] for job in jobs]  # All of them, before any check can raise.
    saved, stretch, refused = collections.Counter(), collections.Counter(), collections.Counter()
    for text in texts:
        for line in text.splitlines():
            if line.startswith('COUNTS '):
                for name, row in json.loads(line[7:]).items():
                    saved[name] += row['saved']
                    stretch[name] += row['stretch']
            else:
                print(line)
                if line.startswith('REFUSED '):
                    refused[line[8:].split(':')[0]] += 1
    for name in MINIMUM:
        print(f'{name}: {saved[name]} saved, {stretch[name]} still stretch, {refused[name]} refused by the editor')
    assert all(job.returncode == 0 for job in jobs), 'an edited plan did not save'
    for name, least in MINIMUM.items():
        assert saved[name] >= least, (name, saved[name], least)
    print('ok real edits become street plans')


if __name__ == '__main__':
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[-1])))
    main()
