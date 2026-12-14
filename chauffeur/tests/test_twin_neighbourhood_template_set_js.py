"""Every attributed template: normalize, real build, rigid details and bake gates.

Plain script; Node and Python scratch are confined to TEMP.
"""
import json
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.twin_plan import normalize
from tools.neighbourhood_template import compile_trace, derive_openings
from twin_editor_dom import run_node
from test_twin_neighbourhood_template_proof_js import GATES
from test_twin_neighbourhood_types_js import LOADER

# Photo evidence, deliberately independent of the trace compiler. Cross gables
# are named because a main street-facing gable is not itself a cross gable.
EVIDENCE = {
    'suburban_1990s_a': dict(garage=[9, 16], dormers=[], cross=['body-cross'], columns=4),
    'suburban_1990s_b': dict(garage=[9, 9, 9], dormers=[], cross=[], columns=2),
    'suburban_1990s_c': dict(garage=[9, 9], dormers=['front-dormer'], cross=[], columns=0,
                           piers=['main-w2', 'main-w6']),
    'suburban_1990s_d': dict(garage=[9, 16], dormers=[], cross=['nested-cross', 'entry-cross'], columns=0),
    # The broad lower living roof is a continuous primary run. Its blank right
    # wall can lengthen; the upper attached gable and portico remain rigid.
    'suburban_1990s_e': dict(garage=[10], dormers=[], cross=['living-cross', 'upper-cross'], columns=2,
                           continuous=['living-cross']),
}

# Starts empty for new templates. These verified exceptions are constrained by
# photo apertures/structural breaks, never derived records (report.md has the
# interval calculation). With 2 or 3 equal-share lines, these are the best X
# compression fractions retaining 1 ft on both sides of each blank run.
STRETCH_EXCEPTIONS = {
    'suburban_1990s_b': (2.625 / 72.2, 'junction-chimney / living-pair; sidelight-right / porch column'),
    'suburban_1990s_c': (5.7 / 65, 'left corner / wing-front; wing-front / wing return'),
    'suburban_1990s_d': (6 / 53.6, 'left corner / wing-pair; wing-pair / entry-cross'),
    'suburban_1990s_e': (5.1 / 44.6, 'upper left corner / upper-small-left; living-narrow-right / upper-cross'),
}

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {bakeType,SLOTS,disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
""" + GATES + r"""
let passed=0,failed=0;const variants=[];
const test=async(name,fn)=>{try{await fn();passed++;console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
const bounds=pp=>[Math.min(...pp.map(p=>p[0])),Math.min(...pp.map(p=>p[1])),Math.max(...pp.map(p=>p[0])),Math.max(...pp.map(p=>p[1]))];
const corners=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
for(const template of input.templates){
 const plan=template.plan,b=plan.buildings[0],label=template.id,evidence=input.evidence[label];
 await test(label+' header / footprint / source',()=>{
  assert.deepEqual(T.templateProblems(template),[]);assert.ok(evidence,'add photo evidence table row');
  assert.equal(T.outlineClass(T.templateFootprint(template)),template.class);
  const r=bounds(b.walls.flatMap(w=>[w.from,w.to]));close(r[2]-r[0],template.frontage_ft);close(r[3]-r[1],template.depth_ft);
  const inside=(p,poly)=>{let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
   const a=poly[j],d=poly[i],dx=d[0]-a[0],dy=d[1]-a[1],l=Math.hypot(dx,dy);
   if(l&&Math.abs((p[0]-a[0])*dy-(p[1]-a[1])*dx)<1e-6&&((p[0]-a[0])*dx+(p[1]-a[1])*dy)>=-1e-6&&((p[0]-d[0])*dx+(p[1]-d[1])*dy)<=1e-6)return true;
   if((a[1]>p[1])!==(d[1]>p[1])&&p[0]<(d[0]-a[0])*(p[1]-a[1])/(d[1]-a[1])+a[0])hit=!hit;
  }return hit;};
  for(const w of b.walls)for(const p of [w.from,w.to])assert.ok(inside(p,b.levels.find(l=>l.id===w.level).outline),w.id+' agrees with level outline');
  const s=template.source;assert.match(s.url,/^https:\/\//);assert.ok(s.licence&&s.note&&Number.isInteger(s.era));
  assert.match(s.photo.url,/^https:\/\//);assert.ok(s.photo.licence&&s.photo.author);
  assert.deepEqual(T.stretchPlan(plan,template.stretch,[0,0]),plan);
 });
 await test(label+' stretch range and derived window size',()=>{
  const exception=input.stretchExceptions[label];
  assert.ok(template.max_stretch>=.15||exception,label+' must reach 15% or name its evidenced constraint');
  if(exception){assert.ok(exception[1]);assert.ok(template.max_stretch<=exception[0]+1e-8);assert.ok(template.max_stretch>=exception[0]-.00002,'use the best safe range');console.log('STRETCH EXCEPTION '+label+' '+JSON.stringify(exception));}
  // The proof's 1.5 ft gable vent is a mirrored vent using a window surrogate;
  // the front-window donor rule applies to wall windows, not that vent.
  for(const o of b.openings)if(o.id.startsWith('derived-')&&o.kind==='window'&&o.wall)assert.ok(o.width>=2,o.id+' derived width >= 2 ft');
 });
 await test(label+' authored cuts clear details and breaks',()=>{
  const clear=(pp,radius=0)=>{const r=bounds(pp);for(const [axis,k]of [['x',0],['y',1]])for(const line of template.stretch[axis])assert.ok(r[k+2]+radius<=line-1+1e-7||r[k]-radius>=line+1-1e-7,`feature ${r} radius ${radius} at ${axis}=${line}`);};
  for(const w of b.walls){clear([w.from]);clear([w.to]);}
  for(const o of b.openings){
   if(o.wall){const w=b.walls.find(w=>w.id===o.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);clear([-1,1].map(sign=>w.from.map((v,k)=>v+(w.to[k]-v)*(o.at+sign*o.width/2)/l)));}
   else{const s=b.roof.sections.find(s=>s.id===o.section),k=s.ridge==='x'?1:0,p=[s.rect[0],s.rect[1]];p[k]=o[k?'y':'x'];clear([-1,1].map(sign=>p.map((v,i)=>v+(i===k?sign*o.width/2:0))));}
  }
  for(const s of b.roof.sections){for(const p of corners(s.rect))clear([p]);if(s.dormer_of||evidence.dormers.includes(s.roof_group||s.id)||/cross|bay/.test(s.id)&&!evidence.continuous?.includes(s.id))clear(corners(s.rect));}
  for(const p of b.porches){for(const v of p.polygon)clear([v]);for(const c of p.columns)clear([c.at],Math.max(c.size,c.base_size||0)/2);for(const s of p.stairs)clear([[s.at[0]-s.width_ft/2,s.at[1]-6],[s.at[0]+s.width_ft/2,s.at[1]]]);}
  for(const c of b.chimneys||[])clear([c.at.map((v,k)=>v-c.size_ft[k]/2),c.at.map((v,k)=>v+c.size_ft[k]/2)]);
  for(const f of b.fixtures||[])if(f.rect)clear(corners(f.rect));
 });
 const limit=template.max_stretch??.25;
 for(const [sx,sy]of [[0,0],[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[1,1],[-1,1],[1,-1]]){
  const delta=[sx*limit*template.frontage_ft,sy*limit*template.depth_ft],p=T.stretchPlan(plan,template.stretch,delta),c=p.buildings[0];
  variants.push(p);
  if(label!=='suburban_1990s_a')await test(label+' fitted cuts clear details and breaks '+[sx,sy],()=>{
   const lines={x:template.stretch.x.map(v=>T.stretchValue(v,template.stretch.x,delta[0])),y:template.stretch.y.map(v=>T.stretchValue(v,template.stretch.y,delta[1]))};
   const clear=(pp,radius=0)=>{const r=bounds(pp);for(const [axis,k]of [['x',0],['y',1]])for(const line of lines[axis])assert.ok(r[k+2]+radius<=line-1+1e-6||r[k]-radius>=line+1-1e-6,`feature ${r} radius ${radius} at ${axis}=${line}`);};
   for(const w of c.walls){clear([w.from]);clear([w.to]);}
   for(const o of c.openings)if(o.wall){const w=c.walls.find(w=>w.id===o.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);clear([-1,1].map(sign=>w.from.map((v,k)=>v+(w.to[k]-v)*(o.at+sign*o.width/2)/l)));}
   for(const s of c.roof.sections){for(const p of corners(s.rect))clear([p]);if(s.dormer_of||evidence.dormers.includes(s.roof_group||s.id)||/cross|bay/.test(s.id)&&!evidence.continuous?.includes(s.id))clear(corners(s.rect));}
   for(const p of c.porches){for(const v of p.polygon)clear([v]);for(const col of p.columns)clear([col.at],Math.max(col.size,col.base_size||0)/2);for(const s of p.stairs)clear([[s.at[0]-s.width_ft/2,s.at[1]-6],[s.at[0]+s.width_ft/2,s.at[1]]]);}
   for(const chimney of c.chimneys||[])clear([chimney.at.map((v,k)=>v-chimney.size_ft[k]/2),chimney.at.map((v,k)=>v+chimney.size_ft[k]/2)]);
   for(const f of c.fixtures||[])if(f.rect)clear(corners(f.rect));
  });
  await test(label+' real build / rigid parts '+[sx,sy],async()=>{
   for(const o of b.openings){const n=c.openings.find(n=>n.id===o.id);assert.deepEqual([n.kind,n.width,n.sill,n.head],[o.kind,o.width,o.sill,o.head]);if(n.wall){const w=c.walls.find(w=>w.id===n.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);assert.ok(n.at-n.width/2>=-1e-6&&n.at+n.width/2<=l+1e-6,n.id+' within wall');}}
   for(let i=0;i<b.porches.length;i++){assert.deepEqual(c.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]),b.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]));assert.deepEqual(c.porches[i].stairs.map(v=>[v.width_ft,v.riser_in,v.tread_in]),b.porches[i].stairs.map(v=>[v.width_ft,v.riser_in,v.tread_in]));}
   for(const s of b.roof.sections.filter(s=>s.dormer_of||evidence.dormers.includes(s.roof_group||s.id)||/cross|bay/.test(s.id)&&!evidence.continuous?.includes(s.id))){const n=c.roof.sections.find(n=>n.id===s.id);close(n.rect[2]-n.rect[0],s.rect[2]-s.rect[0]);close(n.rect[3]-n.rect[1],s.rect[3]-s.rect[1]);}
   for(const chimney of b.chimneys||[]){const n=c.chimneys.find(n=>n.id===chimney.id);assert.deepEqual(n.size_ft,chimney.size_ft);assert.equal(n.top_ft,chimney.top_ft);}
   const out=buildTwin(p,input.kit,'high',{viewing:true});
   try{await out.ready;assert.deepEqual(out.errors||[],[]);const rows=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(let p=o;p;p=p.parent)if(p.visible===false)return;rows.push(...(o.userData.snapRanges||o.geometry.userData.snapRanges||[o.userData]));});
    for(const o of c.openings)assert.ok(rows.some(r=>r.pieceId===o.id),o.id+' actual geometry');
    const doors=c.openings.filter(o=>o.kind==='garage');assert.deepEqual(doors.map(o=>o.width).sort((a,b)=>a-b),evidence.garage);
    assert.deepEqual([...new Set(c.roof.sections.filter(s=>s.dormer_of||evidence.dormers.includes(s.roof_group||s.id)).map(s=>s.roof_group||s.id))].sort(),evidence.dormers);
    assert.deepEqual(c.roof.sections.filter(s=>/cross/.test(s.id)).map(s=>s.id).sort(),[...evidence.cross].sort());
    for(const s of c.roof.sections.filter(s=>s.dormer_of||evidence.dormers.includes(s.roof_group||s.id)||evidence.cross.includes(s.id)))assert.ok(rows.some(r=>r.pieceId===s.id),s.id+' actual roof geometry');
    assert.equal(c.porches.reduce((n,p)=>n+p.columns.length,0),evidence.columns);
    assert.equal(new Set(rows.filter(r=>r.kind==='porch_post'&&r.part==='column').map(r=>r.pieceId)).size,evidence.columns,'built column geometry');
    for(const id of evidence.piers||[]){assert.ok(rows.some(r=>r.pieceId===id),id+' built brick pier');assert.equal(c.walls.find(w=>w.id===id).cladding_split.material.id,'brick_red');}
    if(c.porches.some(p=>p.stairs.length))assert.ok(rows.some(r=>/stair/.test(r.kind||'')||/stair/.test(r.part||r.bakePart||'')),'built stair geometry');
   }finally{disposeBuiltTwin(out);}
  });
  if(sx===sy)await test(label+' bake quality / walls / roofs '+[sx,sy],async()=>{
   const bake=await bakeType(p,input.kit,'high');
   try{const world=structuredClone(p),body=world.buildings[0],base=body.base||0;
    // Bake stores world metres as Float32. Probe a floor on that same plane,
    // rather than a fraction of a micrometre below an upward-rounded floor.
    for(const l of body.levels)l.elevation=Math.fround((l.elevation+base)*.3048)/.3048;
    for(const s of body.roof.sections)s.plate+=base;body.base=0;
    console.log('METRICS '+JSON.stringify({id:label,fit:[sx,sy],triangles:Object.values(bake.source).reduce((n,g)=>n+tri(g),0),draws:Object.keys(bake.source).length}));
    quality(bake,label);continuity(bake.source,world,label);roofContinuity(bake.source,world,label);
   }finally{bake.dispose();}
  });
 }
}
console.log(`${passed} template-set checks passed; ${failed} failed`);
console.log('PLANS '+JSON.stringify(variants));if(failed)process.exitCode=1;
"""


def window_unit_regressions():
    trace = json.loads((ROOT / 'static/twin/neighbourhood/templates/suburban_1990s_a.trace.json').read_text(encoding='utf-8'))

    def windows(t, level):
        result = derive_openings(t)
        rows = [o for wall, oo in result['openings'].items() if wall.startswith(level+'-w')
                for o in oo if o.get('derived') == 'rule' and o['kind'] == 'window']
        assert rows, level+' needs derived windows to exercise donor selection'
        return {(o['width'], o['sill'], o['head']) for o in rows}

    # A narrower eligible front unit must not beat the more frequent width.
    changed = deepcopy(trace)
    changed['openings']['main-w2'][0]['width'] = 2
    assert windows(changed, 'main') == {(3, 2, 7)}
    # Wide sidelights/transoms are excluded too, even when their width wins.
    changed = deepcopy(trace)
    for row, label in zip(changed['openings']['main-w2'], ('wide-sidelight', 'wide-transom')):
        row.update(id=label, width=4)
    assert windows(changed, 'main') == {(3, 2, 7)}
    # No eligible front unit on this storey: reuse the house's qualifying unit.
    changed = deepcopy(trace)
    for wall, rows in changed['openings'].items():
        if wall.startswith('upper-'):
            for row in rows:
                if row.get('derived') != 'rule' and row['kind'] == 'window':
                    row['width'] = 1.5
    assert windows(changed, 'upper') == {(3, 2, 7)}
    # No qualifying house window: a real 3 x 4.5 ft default, with its own height.
    for rows in changed['openings'].values():
        for row in rows:
            if row.get('derived') != 'rule' and row['kind'] == 'window':
                row['width'] = 1.5
    assert windows(changed, 'main') == {(3, 3, 7.5)}
    print('ok 4 window donor frequency / exclusions / house fallback / default regressions', flush=True)


def main():
    window_unit_regressions()
    paths = sorted((ROOT / 'static/twin/neighbourhood/templates').glob('*.json'))
    templates = [json.loads(p.read_text(encoding='utf-8')) for p in paths if not p.name.endswith('.trace.json')]
    assert set(EVIDENCE) <= {t['id'] for t in templates}, 'four new traced templates are required'
    assert set(STRETCH_EXCEPTIONS) <= {t['id'] for t in templates}, 'remove stale stretch exceptions'
    for t in templates:
        assert normalize(t['plan']) == (t['plan'], []), t['id']
        trace_path = ROOT / f'static/twin/neighbourhood/templates/{t["id"]}.trace.json'
        trace = json.loads(trace_path.read_text(encoding='utf-8'))
        assert compile_trace(trace) == t, f'{t["id"]}: offline compiler must reproduce the template'
        derived = derive_openings(trace)
        for wall, rows in trace['openings'].items():
            evidenced = [o for o in rows if o.get('derived') != 'rule']
            assert [o for o in derived['openings'][wall] if o.get('derived') != 'rule'] == evidenced
        assert all(o.get('derived') == 'rule' for rows in derived['openings'].values()
                   for o in rows if o['id'].startswith('derived-'))
    from services import twin_house_saves, twin_store
    from services.twin_model_bridge import flatten
    from tools.neighbourhood_template import refresh_house_exports
    exports = 0
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_set_') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
        for path in (ROOT / 'tests/fixtures').glob('neighbourhood_template_suburban_1990s_a*.house.json'):
            (Path(scratch) / path.name).write_bytes(path.read_bytes())
        for t in templates:
            refresh_house_exports(t, Path(scratch))
        for path in sorted(Path(scratch).glob('*.house.json')):
            document = json.loads(path.read_text(encoding='utf-8'))
            assert document == json.loads((ROOT / 'tests/fixtures' / path.name).read_text(encoding='utf-8')), path.name
            saved = twin_house_saves.upload(path.read_bytes(), None)
            assert not saved['notes'], (path.name, saved['notes'])
            uploaded = flatten(twin_house_saves.download(saved['save']['id'])['model'])
            openings = lambda p: [(o['id'], o['kind'], o['width'], o['sill'], o['head'])
                                  for b in p['buildings'] for o in b['openings']]
            assert openings(uploaded) == openings(document['model']), path.name
            exports += 1
    print(f'ok {exports} demo house exports reproduce and pass upload/download validation', flush=True)
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), templates=templates, kit=kit, evidence=EVIDENCE,
                                       stretchExceptions=STRETCH_EXCEPTIONS), timeout=900)
    for line in output.splitlines():
        if not line.startswith('PLANS '):
            print(line)
    assert code is not None, 'Node is required'
    plans = json.loads(next(line[6:] for line in output.splitlines() if line.startswith('PLANS ')))
    for p in plans:
        assert normalize(p) == (p, []), p['buildings'][0]['id']
    print(f'ok {len(templates)} authored and {len(plans)} stretched plans preserve all normalized records and ids')
    return code


if __name__ == '__main__':
    sys.exit(main())
