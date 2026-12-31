"""Every outside wall of every street house, moved two feet in and two feet out.
On every house a wall also moves in while the one across from it is taken away.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_sweep_js.py
Each move goes through the real editor. The saved outline must hold every
outside wall and no more than the house, or the save must refuse in words. Six
parts run side by side. --part K runs one of them.
"""
import collections
import itertools
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import twin_street_edits as E

PARTS = 6
PAIRS = 80  # of 84: houses with one wall in and the one across gone that must save, at least
# Moves that leave the house open or give it too many steps, however it is
# drawn. Every other move the editor allows must save.
OVERLAP = 'This house cannot be used on the street yet: two doors or windows overlap.'  # They do, in the editor too.
STEPS = 'This outline has too many steps for the street. Simplify the walls and save again.'
REFUSED = {'split_level_c left-w5 -2': STEPS, **dict.fromkeys((
    'contemporary_farmhouse_a main-w1 -2', 'mid_century_a garage-w3-1 -2', 'mid_century_a main-w1 -2', 'mid_century_b main-w1 2',
    'mid_century_b main-w3 2', 'raised_ranch_b main-w1 2', 'suburban_1990s_a main-w1 2', 'suburban_1990s_a main-w3 2',
    'suburban_1990s_e garage-w3-1 -2'), OVERLAP)}

DRIVER = r"""
import {readFileSync} from 'node:fs';import {pathToFileURL} from 'node:url';import assert from 'node:assert/strict';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/static/twin/neighbourhood/'+p).href;
const {templateFromEdit}=await import(file('template_edit.js'));
const {templateProblems,templateFootprint}=await import(file('templates.js'));
let failed=0;
const near=(p,a,b)=>{const d=b.map((v,k)=>v-a[k]),n=d[0]*d[0]+d[1]*d[1],s=n&&Math.max(0,Math.min(1,((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/n));return Math.hypot(...p.map((v,k)=>v-a[k]-s*d[k]));};
const edges=p=>p.map((v,i)=>[v,p[(i+1)%p.length]]),off=(p,ring)=>Math.min(...edges(ring).map(([a,b])=>near(p,a,b)));
const inside=(ring,p)=>{let found=false;for(const [a,b]of edges(ring))if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1]))found=!found;return found;};
const solid=w=>w.kind!=='separator'&&!['ghost','proposal'].includes(w.state);
const crowded=b=>b.openings.some((o,i)=>o.wall&&b.openings.slice(i+1).some(v=>v.wall===o.wall&&o.head>v.sill&&v.head>o.sill&&Math.abs(o.at-v.at)<(o.width+v.width)/2-1e-5));
const spots=w=>[.02,.25,.5,.75,.98].map(s=>w.from.map((v,k)=>v+(w.to[k]-v)*s));
for(const {base,opened,moves}of input.rows)for(const {wall,by,edited}of moves){
 const where=`${base.id} ${wall} ${by}`;
 let made;try{made=templateFromEdit(base,opened,edited).template;}catch(e){
  if(!/^(The outside walls of this house do not close|This outline has too many steps|This house cannot be used on the street yet)/.test(e.message)){failed++;console.log('FAIL '+where+': '+e.stack.slice(0,400));}
  // Words about doors and windows must be true of the house in the editor.
  else if(/doors or windows overlap/.test(e.message)&&!crowded(edited.buildings[0])){failed++;console.log('FAIL '+where+': refused for windows that do not overlap');}
  else console.log('REFUSED '+JSON.stringify([where,e.message]));continue;}
 try{
  assert.deepEqual(templateProblems(made),[]);
  const b=made.plan.buildings[0],now=edited.buildings[0].walls.filter(solid),was=opened.buildings[0].walls.filter(solid),old=templateFootprint(base);
  const shifts=new Map();// The house is centred again; the shift most walls agree on.
  for(const w of b.walls){const v=now.find(v=>v.id===w.id);if(v){const key=w.from.map((n,k)=>(n-v.from[k]).toFixed(3)).join();shifts.set(key,(shifts.get(key)||0)+1);}}
  const shift=[...shifts].sort((a,b)=>b[1]-a[1])[0][0].split(',').map(Number),foot=templateFootprint(made).map(p=>p.map((v,k)=>v-shift[k]));
  // Every outside wall is on the outline or inside it. One the shipped outline
  // left outside may stay there, unless it is the one that moved out.
  for(const w of now.filter(w=>w.exterior))for(const p of spots(w))if(!inside(foot,p)&&off(p,foot)>.36){
   const v=was.find(v=>v.id===w.id);
   assert.ok(v&&spots(v).some(q=>!inside(old,q)&&off(q,old)>.35)&&!inside(old,p)&&off(p,old)<=Math.max(...spots(v).map(q=>off(q,old)))+.01,'the outline leaves out '+w.id+' at '+p.map(v=>v.toFixed(2)));}
  // And no more than the house: a wall behind each edge, or the shipped edge
  // itself, or another floor over it, or one short step from the moved wall to the wall beside it.
  const others=opened.buildings[0].levels.filter(l=>l.id!==was.find(w=>w.id===wall).level);let steps=0;
  for(const [a,z]of edges(foot)){
   const count=Math.ceil(Math.hypot(z[0]-a[0],z[1]-a[1])*4),bare=Array.from({length:count},(_,i)=>(i+.5)/count).map(s=>a.map((v,k)=>v+(z[k]-v)*s)).filter(p=>!now.some(w=>near(p,w.from,w.to)<.4)&&!others.some(l=>inside(l.outline,p))&&!(off(p,old)<1e-2&&!was.some(w=>w.id===wall&&near(p,w.from,w.to)<.4)));
   if(bare.length){assert.ok(bare.length/4<=6.5,'an edge with no wall behind it '+[a,z].map(p=>p.map(v=>v.toFixed(2)))+' in '+JSON.stringify(foot.map(p=>p.map(v=>+v.toFixed(2)))));steps++;}
  }
  assert.ok(steps<=2,steps+' steps with no wall behind them');
  // The size follows the outline.
  for(const [k,key]of ['frontage_ft','depth_ft'].entries())assert.ok(Math.abs(made[key]-Math.max(...foot.map(p=>p[k]))+Math.min(...foot.map(p=>p[k])))<2e-3,key);
  console.log('SAVED '+where);
 }catch(e){failed++;console.log('FAIL '+where+': '+e.message.slice(0,500));}
}
// A wall that moved in never springs back when the wall across from it goes.
for(const {base,opened,pairs}of input.rows)for(const {wall,gone,edited}of pairs){
 const where=`${base.id} ${wall} in, ${gone} gone`;let made;
 try{made=templateFromEdit(base,opened,edited).template;}catch(e){
  if(/^(The outside walls of this house do not close|This outline has too many steps|This house cannot be used on the street yet)/.test(e.message))console.log('PAIR refused '+where+': '+e.message);
  else{failed++;console.log('FAIL '+where+': '+e.stack.slice(0,400));}continue;}
 try{
  assert.deepEqual(templateProblems(made),[]);
  const was=opened.buildings[0].walls.find(w=>w.id===wall),now=edited.buildings[0].walls.find(w=>w.id===wall),v=made.plan.buildings[0].walls.find(w=>w.id===wall);
  const shift=v.from.map((n,k)=>n-now.from[k]),foot=templateFootprint(made).map(p=>p.map((n,k)=>n-shift[k])),old=templateFootprint(base);
  // Beside its old middle there is ground now, unless another floor stands there.
  const others=opened.buildings[0].levels.filter(l=>l.id!==was.level),middle=w=>w.from.map((n,k)=>(n+w.to[k])/2),back=middle(was),n=[was.to[1]-was.from[1],was.from[0]-was.to[0]],size=Math.hypot(...n);
  const step=middle(now).map((v,k)=>v-back[k]),way=Math.sign(step[0]*n[0]+step[1]*n[1]),spot=back.map((v,k)=>v+way*n[k]/size*.7);
  if(off(back,old)<.36&&!others.some(l=>inside(l.outline,back)||off(back,l.outline)<.4))assert.ok(!inside(foot,spot),'the house still ends where the wall was');
  console.log('PAIR saved '+where+' '+base.frontage_ft+' by '+base.depth_ft+', now '+made.frontage_ft.toFixed(1)+' by '+made.depth_ft.toFixed(1));
 }catch(e){failed++;console.log('FAIL '+where+': '+e.message.slice(0,500));}
}
process.exitCode=failed?1:0;
"""


def pairs(editor, b):
    """Two walls that face each other: the first moves in two feet, the second goes."""
    walls = E.outside_walls(b, E.ground(b)['id'])
    for wall in walls:
        axis = 0 if abs(wall['from'][0] - wall['to'][0]) < .01 else 1
        if abs(wall['from'][axis] - wall['to'][axis]) > .01:
            continue
        line = wall['from'][axis]
        across = [w for w in walls if abs(w['from'][axis] - w['to'][axis]) < .01 and abs(w['from'][axis] - line) > 10]
        for gone in across[:1]:
            way = 1 if gone['from'][axis] > line else -1
            for by in (2, -2):
                plan = editor.first(lambda b, m: iter([dict(op='move_wall', wall=wall['id'], by=by)]))
                moved = plan and next((w for w in plan['buildings'][0]['walls'] if w['id'] == wall['id']), None)
                if moved and (moved['from'][axis] - line) * way > 1:
                    plan = editor.first(lambda b, m: iter([dict(op='delete', id=gone['id'])]), keep=True)
                    if plan:
                        yield dict(wall=wall['id'], gone=gone['id'], edited=plan)


def part(index):
    from twin_editor_dom import run_node
    rows = []
    with tempfile.TemporaryDirectory(prefix='template-sweep-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store
        with patch.object(store, 'DATA_DIR', scratch):
            for ident in sorted(street.builtins())[index::PARTS]:
                editor = E.Editor(street, store, ident)
                opened = editor.row['opened']
                body, moves = opened['buildings'][0], []
                for wall in E.outside_walls(body, E.ground(body)['id']):
                    for by in (2, -2):
                        plan = editor.first(lambda b, m: iter([dict(op='move_wall', wall=wall['id'], by=by)]))
                        if plan is None:
                            print(f'NOT ALLOWED {ident} {wall["id"]} {by}: {editor.refused}')
                        else:
                            moves.append(dict(wall=wall['id'], by=by, edited=plan))
                assert moves, ident
                rows.append(dict(base=E.built(ident), opened=opened, moves=moves, pairs=list(itertools.islice(pairs(editor, body), 2))))
                editor.close()
    code, text = run_node(DRIVER, dict(root=ROOT.as_posix(), rows=rows), timeout=300)
    print(text)
    assert code is not None, 'Node is required'
    return code


def main():
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(PARTS)]
    lines = [line for text in [job.communicate()[0] for job in jobs] for line in text.splitlines() if line.strip()]
    kinds = collections.Counter(line.split(' ')[0] for line in lines)
    for line in lines:
        if not line.startswith(('SAVED ', 'NOT ALLOWED ', 'PAIR saved ')):
            print(line)
    plans = {line.split(' ')[1] for line in lines if line.startswith('SAVED ')}
    print(f'{kinds["SAVED"]} moves saved on {len(plans)} plans, {kinds["REFUSED"]} refused, {kinds["NOT"]} not allowed by the editor')
    assert all(job.returncode == 0 for job in jobs), 'a moved wall saved the wrong outline'
    assert len(plans) == 42, len(plans)
    both = {line.split(' ')[2] for line in lines if line.startswith('PAIR ')}
    print(f'{kinds["PAIR"]} houses with one wall moved in and the one across taken away, on {len(both)} plans')
    saved = [line for line in lines if line.startswith('PAIR saved ')]
    print(f'{len(saved)} of them saved')
    assert len(saved) >= PAIRS, 'fewer of these houses save than before'
    assert any(line.startswith('PAIR saved craftsman_d ') and line.endswith('now 36.0 by 47.7') for line in saved), 'craftsman_d saves at its new size'
    refused = dict(json.loads(line[8:]) for line in lines if line.startswith('REFUSED '))
    assert refused == REFUSED, 'the refusals changed'
    print('ok every moved outside wall gives the right outline, or a refusal in words')


if __name__ == '__main__':
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[-1])))
    main()
