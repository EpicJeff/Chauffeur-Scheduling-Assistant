"""A wall drawn in the editor stands on the street, near and far.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_wings_js.py
Rooms, single walls, moved and replaced outside walls go through the real
editor. The saved plan is baked and its light house built, and the wall surface
on each face that can be seen is measured, foot by foot. Four parts run side by
side. --part K runs one of them. --root DIR takes the page code from elsewhere.
"""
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

PARTS = 4
WING = [[32.65, -6], [42.65, -6], [42.65, 2], [32.65, 2]]
# plan: what is drawn on it. The owner's wing first.
CASES = [('colonial_c', 'wing'), ('saltbox_a', 'room'), ('ranch_b', 'room'), ('colonial_c', 'upstairs'),
         ('colonial_c', 'lone wall'), ('ranch_b', 'moved out'), ('saltbox_a', 'moved out'), ('colonial_c', 'replaced'),
         ('ranch_b', 'replaced'), ('craftsman_b', 'upstairs'), ('ranch_b', 'painted room'), ('saltbox_a', 'lone wall')]


def within(poly, p):
    found = False
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]):
            found = not found
    return found


def outward(b, wall):
    """The wall's direction, the way out, and its length."""
    a, c = wall['from'], wall['to']
    length = math.dist(a, c)
    along = [(c[i] - a[i]) / length for i in (0, 1)]
    out = [along[1], -along[0]]
    middle = [(a[i] + c[i]) / 2 + out[i] * .5 for i in (0, 1)]
    outline = next(l['outline'] for l in b['levels'] if l['id'] == wall['level'])
    return along, [-v for v in out] if within(outline, middle) else out, length


def clear(b, polygon):
    """No house, porch or porch roof where the new piece goes."""
    xs, ys = zip(*polygon)
    box = [min(xs), min(ys), max(xs), max(ys)]
    points = [[box[0] + (box[2] - box[0]) * i / 8, box[1] + (box[3] - box[1]) * j / 8] for i in range(1, 8) for j in range(1, 8)]
    taken = [l['outline'] for l in b['levels']] + [p['polygon'] for p in b.get('porches') or []]
    return not any(within(poly, p) for poly in taken for p in points)


def strips(b, level, width, depth):
    """A stretch of an outside wall and the ground in front of it."""
    for wall in E.outside_walls(b, level):
        along, out, length = outward(b, wall)
        if width > length - 2:
            continue
        for share in (.5, .3, .7):
            start = max(1, min(length - width - 1, length * share - width / 2))
            p, q = ([wall['from'][i] + along[i] * s for i in (0, 1)] for s in (start, start + width))
            polygon = [p, q, *([v[i] + out[i] * depth for i in (0, 1)] for v in (q, p))]
            if clear(b, polygon):
                yield wall, polygon


def draw(ident, name, editor):
    """Edit the opened house. Returns the plan and the middle of what is new."""
    b = editor.plan()['buildings'][0]
    ground, top = E.ground(b)['id'], max(b['levels'], key=lambda l: l['elevation'])['id']
    if name in ('wing', 'room', 'painted room', 'upstairs'):
        level = top if name == 'upstairs' else ground
        rooms = [WING] if name == 'wing' else [p for _, p in strips(b, level, 10, 8)]
        plan = editor.first(lambda b, m: (dict(op='draw_room', level=level, polygon=p) for p in rooms))
        assert plan, (ident, name, editor.refused)
        room = editor.saved['polygon']
        middle = [sum(p[i] for p in room) / 4 for i in (0, 1)]
        far = max(fresh(b, plan['buildings'][0]), key=lambda w: math.dist(middle_of(w), middle_of(dict(zip(('from', 'to'), room[:2])))))
        plan = editor.first(lambda b, m: iter([dict(op='add_opening', wall=far['id'], kind='window', at=math.dist(far['from'], far['to']) / 2,
                                                    width=2, sill=3, head=6)]), keep=True)
        if name == 'painted room':
            plan = editor.first(lambda b, m: iter([dict(op='set_material', target=dict(wall=far['id'], side=side),
                                                        material=dict(id='brick_red', color='#ffffff'))
                                                   for side in [facing(far, middle)]]), keep=True)
        return plan, middle
    if name == 'lone wall':
        rows = [(p[3], w) for w, p in strips(b, ground, 2, 10)]
        plan = editor.first(lambda b, m: (dict(op='add_wall', level=ground, **{'from': [v + (n - v) for v, n in zip(p, foot(w, p))], 'to': p}) for p, w in rows))
        return plan, None
    if name == 'moved out':
        def places(b, m):
            for wall in E.outside_walls(b, ground):
                along, out, _ = outward(b, wall)
                for by in (3, -3):
                    yield dict(op='move_wall', wall=wall['id'], by=by)
        def further(now, op):
            wall = next(w for w in b['walls'] if w['id'] == op['wall'])
            moved = next((w for w in now['walls'] if w['id'] == op['wall']), None)
            out = outward(b, wall)[1]
            return moved and sum((middle_of(moved)[i] - middle_of(wall)[i]) * out[i] for i in (0, 1)) > 2
        plan = editor.first(places, further)
        box = [f(p[i] for l in b['levels'] for p in l['outline']) for f in (min, max) for i in (0, 1)]
        return plan, [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
    # An outside wall taken away, and three new ones four feet further out.
    for wall in E.outside_walls(b, ground):
        along, out, _ = outward(b, wall)
        a, c = wall['from'], wall['to']
        p, q = ([v[i] + out[i] * 4 for i in (0, 1)] for v in (a, c))
        if not clear(b, [a, c, q, p]):
            continue
        editor.reset()
        steps = [dict(op='delete', id=wall['id']), *(dict(op='add_wall', level=ground, **{'from': s, 'to': t}) for s, t in ((a, p), (p, q), (q, c)))]
        plan = [editor.first(lambda b, m, step=step: iter([step]), keep=True) for step in steps]
        if all(plan):
            return plan[-1], [(a[i] + q[i]) / 2 for i in (0, 1)]
    raise AssertionError((ident, name, editor.refused))


def foot(wall, p):
    a, c = wall['from'], wall['to']
    d = [c[i] - a[i] for i in (0, 1)]
    t = sum((p[i] - a[i]) * d[i] for i in (0, 1)) / (d[0] ** 2 + d[1] ** 2)
    return [a[i] + d[i] * t for i in (0, 1)]


def middle_of(wall):
    return [(wall['from'][i] + wall['to'][i]) / 2 for i in (0, 1)]


def fresh(was, now):
    """Walls that are new, or stand somewhere else."""
    old = {w['id'].split('~')[0]: w for w in was['walls']}
    def moved(w):
        p, first = middle_of(w), old.get(w['id'].split('~')[0])
        return first is None or math.dist(p, foot(first, p)) > 2
    return [w for w in now['walls'] if w.get('kind') != 'separator' and moved(w)]


def facing(wall, middle):
    """The side of the wall away from this point."""
    a, c = wall['from'], wall['to']
    m = middle_of(wall)
    return 'right' if (m[0] - middle[0]) * (c[1] - a[1]) - (m[1] - middle[1]) * (c[0] - a[0]) > 0 else 'left'


DRIVER = r"""
const {templateFromEdit}=await import(file('static/twin/neighbourhood/template_edit.js'));
const {templateProblems,templateFootprint}=await import(file('static/twin/neighbourhood/templates.js'));
const {inside}=await import(file('static/twin/neighbourhood/template_outline.js'));
const {buildLightHouse}=await import(file('static/twin/neighbourhood/light_builder.js'));
const FT=.3048;let failed=0;
const nearParts=b=>Object.entries(b.source).map(([key,g])=>({slot:g.userData.slot.slot,id:g.userData.slot.id,position:g.attributes.position.array,index:g.index.array}));
const farParts=h=>h.meshes.map(m=>({slot:m.slot.slot,id:m.slot.id,position:m.position,index:m.index}));
const length=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
// Wall surface on one face of a wall, in its own frame: [u, z, area] clipped to
// one box, only from triangles that really look that way.
function surface(parts,w,side,[u0,u1,z0,z1],id){
 const n=length(w),d=w.to.map((v,k)=>(v-w.from[k])/n),half=(w.thickness||.5)/2,way=side==='right'?1:-1;let sum=0;
 for(const p of parts)if(['cladding','foundation'].includes(p.slot)&&(!id||p.id===id))for(let i=0;i<p.index.length;i+=3){
  const t=[0,1,2].map(k=>{const j=p.index[i+k]*3,q=[p.position[j]/FT-w.from[0],-p.position[j+2]/FT-w.from[1]];return [q[0]*d[0]+q[1]*d[1],(q[0]*d[1]-q[1]*d[0])*way,p.position[j+1]/FT];});
  if(t.some(v=>Math.abs(v[1]-half)>.15))continue;
  let poly=t.map(v=>[v[0],v[2]]);
  // Anticlockwise seen from the right of the wall is the front of a triangle.
  const turn=poly.reduce((s,a,m)=>{const b=poly[(m+1)%3];return s+a[0]*b[1]-a[1]*b[0];},0);if(turn*way<=0)continue;
  for(const [k,limit,sign]of [[0,u0,1],[0,u1,-1],[1,z0,1],[1,z1,-1]]){
   const next=[];poly.forEach((a,m)=>{const b=poly[(m+1)%poly.length],x=(a[k]-limit)*sign,y=(b[k]-limit)*sign;
    if(x>=0)next.push(a);if((x>=0)!==(y>=0)){const s=x/(x-y);next.push(a.map((v,c)=>v+(b[c]-v)*s));}});poly=next;if(!poly.length)break;
  }
  if(poly.length>2)sum+=Math.abs(poly.reduce((s,a,m)=>{const b=poly[(m+1)%poly.length];return s+a[0]*b[1]-a[1]*b[0];},0))/2;
 }
 return sum/((u1-u0)*(z1-z0));
}
// How well each foot of a wall is covered, away from its ends, corners with
// other walls, and its openings.
function columns(b,w){
 const n=length(w),d=w.to.map((v,k)=>(v-w.from[k])/n),level=b.levels.find(l=>l.id===w.level),z=(b.base||0)+(level.elevation||0);
 const joints=b.walls.filter(v=>v!==w&&v.level===w.level&&v.kind!=='separator').flatMap(v=>[v.from,v.to]).filter(p=>Math.abs((p[0]-w.from[0])*d[1]-(p[1]-w.from[1])*d[0])<1).map(p=>(p[0]-w.from[0])*d[0]+(p[1]-w.from[1])*d[1]);
 const holes=b.openings.filter(o=>o.wall===w.id).map(o=>[o.at-o.width/2-.5,o.at+o.width/2+.5]);
 for(const f of b.fireplaces||[])if(f.host?.wall===w.id)holes.push([f.at-4,f.at+4]);
 const out=[];for(let u=.6;u+.8<n-.5;u+=.8)if(!joints.some(j=>j>u-.6&&j<u+1.4)&&!holes.some(([a,c])=>a<u+.8&&c>u))out.push([u,u+.8,z+1,z+5]);
 return out;
}
const point=(w,u)=>w.from.map((v,k)=>v+(w.to[k]-v)*u/length(w));
async function build(t){
 const plan=structuredClone(t.plan);plan.buildings[0].id=t.id;plan.neighbourhoodType={id:t.id,template:t.id};
 const bake=await bakeType(plan,kit,'high');try{return {near:nearParts(bake).map(p=>({...p,position:p.position.slice(),index:p.index.slice()})),far:farParts(await buildLightHouse(t,kit))};}finally{bake.dispose();}
}
for(const {base,opened,edited,name,faces,painted}of input.rows)try{
 const where=base.id+' '+name,{template:t,notes}=templateFromEdit(base,opened,edited),b=t.plan.buildings[0],now=edited.buildings[0];
 assert.deepEqual(notes,[]);assert.deepEqual(templateProblems(t),[]);
 const house=await build(t),shipped=await build(base),wrong=[];let seen=0,kept=0;
 const at=b.walls.find(w=>w.id===faces[0].wall),was=now.walls.find(w=>w.id===faces[0].wall),shift=at.from.map((v,k)=>v-was.from[k]);
 // Every face that can be seen of what was drawn or moved.
 for(const {wall,sides}of faces){
  const w=b.walls.find(w=>w.id===wall),e=now.walls.find(w=>w.id===wall);assert.ok(w,'saved '+wall);
  for(const key of ['from','to'])assert.ok(Math.hypot(...w[key].map((v,k)=>v-shift[k]-e[key][k]))<1e-4,wall+' stands where it was drawn');
  assert.equal(w.thickness,e.thickness,wall+' keeps its thickness');
  const spots=columns(b,w);assert.ok(spots.length,wall+' has clear wall to look at');
  for(const kind of ['near','far'])for(const side of sides)for(const spot of spots){
   const c=surface(house[kind],w,side,spot);seen++;if(c<.97)wrong.push(`${kind} ${wall} ${side} at ${spot[0].toFixed(1)}: ${c.toFixed(2)}`);
  }
  if(painted===wall)for(const kind of ['near','far'])assert.ok(surface(house[kind],w,sides[0],spots[0],'brick_red')>.97,wall+' keeps its paint '+kind);
  // Its windows are there too, and near the house the wall is open behind them.
  for(const o of b.openings.filter(o=>o.wall===wall&&o.kind==='window')){
   const z=(b.base||0)+(b.levels.find(l=>l.id===w.level).elevation||0),glass=house.near.concat(house.far).filter(p=>p.slot==='glass');
   assert.ok(glass.length);
   assert.ok(surface(house.near,w,sides[0],[o.at-o.width*.3,o.at+o.width*.3,z+o.sill+1,z+o.head-1])<.02,'near window of '+wall+' is open');
   assert.ok(surface(house.near,w,sides[0],[o.at-o.width*.4,o.at+o.width*.4,z+1,z+o.sill-.6])>.97,'near wall under the window of '+wall);
   assert.ok(house.far.length&&(await windowsOf(t)).includes(o.id),'far window of '+wall);
  }
 }
 // And no hole opens in what was there: each foot of an untouched outside wall
 // is covered as well as in the shipped house.
 const first=base.plan.buildings[0];
 for(const w of first.walls.filter(w=>w.exterior&&w.kind!=='separator'))for(const side of ['left','right'])for(const spot of columns(first,w)){
  const p=point(w,(spot[0]+spot[1])/2);
  if(!now.walls.some(v=>v.level===w.level&&v.kind!=='separator'&&!faces.some(f=>f.wall===v.id)&&Math.abs((v.to[0]-v.from[0])*(w.to[1]-w.from[1])-(v.to[1]-v.from[1])*(w.to[0]-w.from[0]))<1e-3*length(v)*length(w)&&onLine(p,v)))continue;
  if(b.walls.some(v=>v.level===w.level&&[v.from,v.to].some(q=>Math.hypot(...q.map((n,k)=>n-shift[k]-p[k]))<1.2)))continue;
  // A wall moved over it from the taller floor beside it: now inside the house.
  const n=length(w),out=side==='right'?.5:-.5,q=[p[0]+shift[0]+(w.to[1]-w.from[1])/n*out,p[1]+shift[1]-(w.to[0]-w.from[0])/n*out],own=b.levels.find(l=>l.id===w.level);
  if(name==='moved out'&&b.levels.some(l=>l!==own&&l.elevation<=own.elevation+4&&l.elevation+l.ceiling>=own.elevation+own.ceiling&&inside(l.outline,q)))continue;
  const moved={...w,from:w.from.map((v,k)=>v+shift[k]),to:w.to.map((v,k)=>v+shift[k])};
  for(const kind of ['near','far']){const a=surface(shipped[kind],w,side,spot),c=surface(house[kind],moved,side,spot);kept++;if(c<Math.min(a,1)-.03)wrong.push(`${kind} hole in ${w.id} ${side} at ${spot[0].toFixed(1)}: ${c.toFixed(2)}, was ${a.toFixed(2)}; `+JSON.stringify(b.walls.filter(v=>v.level===w.level&&onLine(point(moved,(spot[0]+spot[1])/2),v)).map(v=>[v.id,v.from,v.to,v.exterior,v.outside_faces])));}
 }
 // The size is the size of the whole house, with what was drawn.
 const foot=templateFootprint(t);
 if(name!=='lone wall')for(const {wall}of faces){const w=b.walls.find(w=>w.id===wall);for(const p of [w.from,w.to])
  assert.ok(p.every((v,k)=>v>=Math.min(...foot.map(q=>q[k]))-.36&&v<=Math.max(...foot.map(q=>q[k]))+.36),wall+' is inside the measured size');}
 assert.deepEqual(wrong,[],where);
 // The house editor draws a wall no differently: it never writes these marks.
 assert.ok(now.walls.every(w=>!('outside_faces'in w)));
 // Saving again changes nothing, and new paint leaves every wall as it was.
 assert.deepEqual(templateFromEdit(t,t.plan,structuredClone(t.plan)),{template:t,notes:[]},where+' saved again');
 const repainted=structuredClone(t.plan);repainted.buildings[0].materials.siding={...repainted.buildings[0].materials.siding,color:'#123456'};
 assert.deepEqual(templateFromEdit(t,t.plan,repainted).template.plan.buildings[0].walls,b.walls,where+' painted and saved again');
 console.log(`STANDS ${where}: ${t.frontage_ft.toFixed(1)} by ${t.depth_ft.toFixed(1)} ft (was ${base.frontage_ft} by ${base.depth_ft}), ${seen} spots on new walls, ${kept} on old ones`);
}catch(e){failed++;console.log('FAIL '+base.id+' '+name+': '+e.message.slice(0,1500));}
function onLine(p,w){const d=w.to.map((v,k)=>v-w.from[k]),n=d[0]*d[0]+d[1]*d[1],s=Math.max(0,Math.min(1,((p[0]-w.from[0])*d[0]+(p[1]-w.from[1])*d[1])/n));return Math.hypot(...p.map((v,k)=>v-w.from[k]-s*d[k]))<.1;}
async function windowsOf(t){return (await buildLightHouse(t,kit)).meshes.flatMap(m=>m.ranges.map(r=>r.openingId)).filter(Boolean);}
process.exitCode=failed?1:0;
"""


def part(index, root):
    from twin_editor_dom import run_node
    from test_twin_neighbourhood_bake_js import SETUP
    from twin_neighbourhood_template_gate import template_kit
    rows = []
    with tempfile.TemporaryDirectory(prefix='template-wings-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store
        with patch.object(store, 'DATA_DIR', scratch):
            for ident, name in CASES[index::PARTS]:
                editor = Watched(street, store, ident)
                opened = editor.row['opened']
                plan, middle = draw(ident, name, editor)
                assert plan, (ident, name, editor.refused)
                walls = [w for w in fresh(opened['buildings'][0], plan['buildings'][0]) if math.dist(w['from'], w['to']) > 2.5]
                assert walls, (ident, name)
                # A room without a roof shows its walls from both sides.
                both = name in ('wing', 'room', 'painted room', 'upstairs', 'lone wall')
                faces = [dict(wall=w['id'], sides=[out, *(['left' if out == 'right' else 'right'] if both else [])])
                         for w in walls for out in [facing(w, middle) if middle else 'right']]
                painted = next((w['id'] for w in walls if any((f or {}).get('id') == 'brick_red' for f in (w.get('faces') or {}).values())), None)
                assert (name == 'painted room') == bool(painted), (ident, name)
                rows.append(dict(base=E.built(ident), opened=opened, edited=plan, name=name, faces=faces, painted=painted))
                editor.close()
    code, text = run_node(SETUP + DRIVER, dict(root=Path(root).as_posix(), rows=rows, kit=template_kit()), timeout=600)
    print(text)
    assert code is not None, 'Node is required'
    return code


class Watched(E.Editor):
    """Remembers the last edit that was saved."""

    def save(self, op):
        super().save(op)
        self.saved = op


def main(root):
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i), '--root', str(root)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(PARTS)]
    texts = [job.communicate()[0] for job in jobs]
    print('\n'.join(text.strip() for text in texts))
    stands = sum(line.startswith('STANDS ') for text in texts for line in text.splitlines())
    assert all(job.returncode == 0 for job in jobs) and stands == len(CASES), 'a wall that was drawn does not stand on the street'
    print(f'ok {stands} houses show every wall that can be seen, near and far')


if __name__ == '__main__':
    page = sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else ROOT
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[sys.argv.index('--part') + 1]), page))
    main(page)
