"""The template-plan contract (static/twin/neighbourhood/templates.js) under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_templates_js.py
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def template(outline, cls, tid='ell_1', stretch=None):
    # An invented template: one ground level whose outline is the footprint.
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    return {
        'version': 1, 'id': tid, 'class': cls,
        'frontage_ft': max(xs) - min(xs), 'depth_ft': max(ys) - min(ys),
        'stretch': stretch or {'x': [0], 'y': [0]},
        'optional': [{'id': 'porch', 'chance': 0.6, 'records': ['p0']}],
        'source': {'kind': 'osm', 'url': 'https://www.openstreetmap.org/way/1', 'licence': 'ODbL', 'era': 1996,
                   'note': 'invented fixture'},
        'plan': {'schema': 'chauffeur.twin.plan/2', 'units': 'ft', 'materials': {}, 'site': {}, 'buildings': [{
            'id': 'b', 'levels': [{'id': 'L0', 'elevation': 0, 'ceiling': 9, 'outline': outline}],
            'walls': [], 'openings': [], 'porches': [{'id': 'p0'}]}]},
    }


RECT = [[-20, -15], [20, -15], [20, 15], [-20, 15]]
# L: a 40 x 30 box with its front-right 14 x 10 corner set back.
ELL = [[-20, -15], [6, -15], [6, -5], [20, -5], [20, 15], [-20, 15]]
# T: a 40 ft bar at the back, a 16 ft stem to the street.
TEE = [[-8, -15], [8, -15], [8, 0], [20, 0], [20, 15], [-20, 15], [-20, 0], [-8, 0]]
# U: two 12 ft arms to the street, a 16 x 12 notch between them.
YOU = [[-20, -15], [-8, -15], [-8, -3], [8, -3], [8, -15], [20, -15], [20, 15], [-20, 15]]

DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const t = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/templates.js').href);
let failed = 0;
const test = (name, fn) => { try { fn(); console.log('ok', name); } catch (e) { failed++; console.log('FAIL', name, e.message); } };
const area = p => Math.abs(p.reduce((n,a,i)=>{const b=p[(i+1)%p.length];return n+a[0]*b[1]-a[1]*b[0];},0)/2);
const S = input.shapes, T = input.templates;

test('shrinking uses separate footprint axes and the existing tolerance',()=>{
 const template=T.rect,size=[template.frontage_ft,template.depth_ft];
 const minimum=size.map((v,i)=>v*(1-t.axisLimit(template,i?'y':'x'))*.9);
 const rect=(x,y)=>[[-x/2,-y/2],[x/2,-y/2],[x/2,y/2],[-x/2,y/2]];
 const pick=t.pickShrunkTemplate([template],rect(minimum[0]*.8,minimum[1]),'');
 assert.ok(pick);assert.ok(Math.abs(pick.scale[0]-.8)<1e-9);assert.equal(pick.scale[1],1);
 assert.equal(t.pickShrunkTemplate([template],rect(minimum[0]*.799,minimum[1]),''),null);
 assert.deepEqual(t.pickShrunkTemplate([template],S.rect,'').scale,[1,1]);
});

test('outline classes', () => {
  assert.equal(t.outlineClass(S.rect), 'rectangle');
  assert.equal(t.outlineClass(S.ell), 'L');
  assert.equal(t.outlineClass(S.tee), 'T');
  assert.equal(t.outlineClass(S.you), 'U');
  // Reversed winding keeps the class.
  assert.equal(t.outlineClass([...S.ell].reverse()), 'L');
  assert.equal(t.outlineClass([[0,0],[10,0],[5,8]]), null);
  assert.equal(t.outlineClass([[-20,-15],[0,-14.5],[20,-15],[20,15],[-20,15]]),'rectangle','keep the 1 ft colinear drop');
});

test('accent_finishes paths must reach coloured finish records', () => {
  const marked=structuredClone(T.rect);
  marked.plan.buildings[0].materials={siding:{id:'plaster',color:'#ffffff'}};
  marked.accent_finishes=[['buildings',0,'materials','siding']];
  assert.deepEqual(t.templateProblems(marked),[]);
  for(const path of [['buildings',0,'materials','missing'],['buildings',0,'materials','siding','color']]){
    marked.accent_finishes=[path];
    assert.ok(t.templateProblems(marked).some(error=>error.includes('accent_finishes')&&error.includes(path.join('.'))));
  }
});

test('a door style survives a nonzero wall stretch', () => {
  const q=structuredClone(T.rect), b=q.plan.buildings[0];
  b.walls=[{id:'front',from:[-20,-15],to:[20,-15]}];
  b.openings=[{id:'entry',kind:'door',wall:'front',at:30,width:3,door_style:'full_lite'}];
  assert.deepEqual(t.templateProblems(q),[]);
  const stretched=t.stretchPlan(q.plan,q,[4,2]).buildings[0];
  assert.notDeepEqual(stretched.walls,b.walls);
  assert.equal(stretched.openings[0].door_style,'full_lite');
});

for (const id of ['modern_box_a','modern_box_b']) {
  test(id+' refuses an unknown traced door style', () => {
    const q=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json','utf8'));
    const faced=faces=>{const p=structuredClone(q),w=p.plan.buildings[0].walls.find(w=>w.exterior);w.outside_faces=faces;return t.templateProblems(p).some(e=>e.includes('outside_faces'));};
    for(const faces of [['left'],['right','left']])assert.ok(!faced(faces),id+' '+faces);
    for(const faces of ['right',[],['bogus'],['left','left'],null])assert.ok(faced(faces),id+' '+JSON.stringify(faces));
    {const p=structuredClone(q),w=p.plan.buildings[0].walls[0];w.exterior=false;w.outside_faces=['left'];assert.ok(t.templateProblems(p).some(e=>e.includes('outside_faces')),'an inside wall has none');}
    q.plan.buildings[0].openings.find(o=>o.door_style).door_style='no_such_style';
    assert.ok(t.templateProblems(q).some(error=>error.includes('door_style')),id);
  });
}

test('valid templates pass', () => {
  for (const x of Object.values(T)) assert.deepEqual(t.templateProblems(x), [], x.id);
});

test('one fixed axis validates, fits with overflow, and only accepts zero delta', () => {
  for (const fixed of ['x','y']) for (const elastic of [false,true]) {
    const q=structuredClone(T.rect),i=fixed==='x'?0:1,free=i?'x':'y';
    q.fixed_axes=[fixed];
    if(elastic){delete q.stretch;q.elastic={[free]:[[-6,6]]};}
    else delete q.stretch[fixed];
    assert.deepEqual(t.templateProblems(q),[]);
    assert.equal(t.axisLimit(q,fixed),0);assert.equal(t.axisLimit(q,free),.25);
    assert.deepEqual(t.stretchPlan(q.plan,q,[0,0]),q.plan);
    assert.equal(t.stretchValue(7,undefined,0),7);
    assert.equal(t.stretchValue(7,[],0),7);
    const d=[0,0];d[i]=1;
    assert.throws(()=>t.stretchPlan(q.plan,q,d),/fixed|empty|stretch/i);
    assert.throws(()=>t.stretchPoints([[0,0]],q,d),/fixed|empty|stretch/i);
    const outline=S.rect.map(p=>p.map((v,k)=>v*(k===i?1.05:1)));
    const pick=t.pickTemplate([q],outline,'fixed');
    assert.equal(pick.delta[i],0);assert.equal(pick.clamped,true);
    assert.ok(Math.abs(pick.overflow-.05)<1e-8);
    assert.equal(t.pickTemplate([q],S.rect.map(p=>p.map((v,k)=>v*(k===i?.89:1))),'small'),null);
    (q.elastic??q.stretch)[fixed]=elastic?[[-6,6]]:[0];
    assert.ok(t.templateProblems(q).includes((elastic?'elastic.':'stretch.')+fixed));
  }
  for(const axes of [[],['z'],['x','x'],'x',null,42,{}]) {
    const q={...structuredClone(T.rect),fixed_axes:axes};
    assert.ok(t.templateProblems(q).includes('fixed_axes'));
  }
});

test('fitting proxy validates containment, bounds, area and class without changing walls', () => {
  const q=structuredClone(T.ell);
  // Fill a 14 by 10 pocket: 1200 / 1060 < 1.15.
  q.fit_outline=structuredClone(S.rect);q.class='rectangle';
  assert.deepEqual(t.templateProblems(q),[]);
  assert.deepEqual(t.stretchPlan(q.plan,q,[0,0]),q.plan);
  assert.equal(t.pickTemplate([q],S.rect,'proxy').areaError,0);
  const delta=[2,3],outline=t.stretchPoints(q.fit_outline,q,delta);
  assert.ok(Math.abs(t.pickTemplate([q],outline,'proxy-fit').areaError)<1e-8);
  const bad=(mutate,field)=>{const v=structuredClone(q);mutate(v);assert.ok(t.templateProblems(v).some(p=>p.includes(field)),JSON.stringify(t.templateProblems(v)));};
  bad(v=>{v.fit_outline=structuredClone(S.ell);v.fit_outline[1][0]=0;v.fit_outline[2][0]=0;},'contain');
  bad(v=>{v.plan.buildings[0].levels[0].outline=structuredClone(S.you);},'area');
  bad(v=>{v.fit_outline=v.fit_outline.map(([x,y])=>[x*1.04,y]);},'bounds');
  bad(v=>{v.class='L';},'class');
  bad(v=>{v.fit_outline[0][0]+=1;},'fit_outline');
  bad(v=>{v.fit_outline[0][0]+=.01;},'fit_outline');
});

test('optional records include nested roof sections and extensions', () => {
  const proof = JSON.parse(readFileSync(input.root + '/static/twin/neighbourhood/templates/suburban_1990s_a.json', 'utf8'));
  proof.optional = [{id:'garage-roof',chance:.5,records:['garage-single-roof']}];
  assert.deepEqual(t.templateProblems(proof), []);
  proof.plan.buildings[0].roof.extensions.push({id:'roof-extension',kind:'awning'});
  proof.optional[0].records = ['roof-extension'];
  assert.deepEqual(t.templateProblems(proof), []);
  proof.optional[0].records = ['made-up-roof'];
  assert.deepEqual(t.templateProblems(proof), ['optional']);
});

test('per-template stretch limit is optional and validated', () => {
  const limited = {...structuredClone(T.rect), max_stretch:.2};
  assert.deepEqual(t.templateProblems(limited), []);
  const deeper = S.rect.map(([x,y])=>[x,y*1.22]);
  const clamped = t.pickTemplate([limited], deeper, 'deep');
  assert.equal(clamped.id, limited.id); assert.equal(clamped.clamped, true);
  assert.deepEqual(clamped.delta, [0, .2*limited.depth_ft]);
  delete limited.max_stretch;
  assert.equal(t.pickTemplate([limited], deeper, 'deep').id, T.rect.id);
  for (const value of [0,-.1,.251,'0.2',null,NaN,Infinity]) {
    limited.max_stretch = value;
    assert.deepEqual(t.templateProblems(limited), ['max_stretch'], String(value));
  }
  limited.max_stretch = t.STRETCH_LIMIT;
  assert.deepEqual(t.templateProblems(limited), []);
  const proof = JSON.parse(readFileSync(input.root + '/static/twin/neighbourhood/templates/suburban_1990s_a.json', 'utf8'));
   assert.ok(proof.max_stretch > 0 && proof.max_stretch <= .25);
});

test('gross massing ignores shallow bays and setbacks, retaining deep notches', () => {
  // L with a 1.5 ft garage setback, a 2 ft bay and a 2 ft entry jog.
  const ell = [[-20,-13.5],[-8,-13.5],[-8,-15],[6,-15],[6,-5],
    [9,-5],[9,-7],[15,-7],[15,-5],[17,-5],[17,-3],[20,-3],[20,15],[-20,15]];
  for (const p of [ell, [...ell].reverse(), [...ell,ell[0]]]) assert.equal(t.outlineClass(p),'L');
  const template = structuredClone(T.ell); template.plan.buildings[0].levels[0].outline = ell;
  assert.deepEqual(t.templateProblems(template),[]);
  for (const depth of [3,4]) {
    const notch = [[-20,-15],[-8,-15],[-8,-15+depth],[8,-15+depth],[8,-15],[20,-15],[20,15],[-20,15]];
    assert.equal(t.outlineClass(notch),'U',depth+' ft notch must survive');
    assert.equal(t.outlineClass([...notch].reverse()),'U');
  }
  // A deep, narrow notch must not disappear just because its width is <3 ft.
  assert.equal(t.outlineClass([[-20,-15],[-1,-15],[-1,-11],[1,-11],[1,-15],[20,-15],[20,15],[-20,15]]),'U');
});

test('two offset legs are an L; a centred side stem remains a T', () => {
  const offset = [[-20,-15],[0,-15],[0,-7],[20,-7],[20,15],[0,15],[0,7],[-20,7]];
  const sideT = [[0,-15],[20,-15],[20,15],[0,15],[0,7],[-20,7],[-20,-7],[0,-7]];
  for (const turn of [p=>p,p=>p.map(([x,y])=>[-x,y]),p=>p.map(([x,y])=>[y,x])]) {
    for (const reverse of [p=>p,p=>[...p].reverse()]) {
      assert.equal(t.outlineClass(reverse(turn(offset))),'L');
      assert.equal(t.outlineClass(reverse(turn(sideT))),'T');
    }
  }
});

test('one secondary rear offset retains detailed T massing at every e fit', () => {
  const e = JSON.parse(readFileSync(input.root + '/static/twin/neighbourhood/templates/suburban_1990s_e.json', 'utf8'));
  for (const sx of [-1,0,1]) for (const sy of [-1,0,1]) {
    const p=t.stretchPlan(e.plan,(e.elastic??e.stretch),[sx*t.axisLimit(e,'x')*e.frontage_ft,sy*t.axisLimit(e,'y')*e.depth_ft]);
    const outline=t.templateFootprint({...e,plan:p});
    assert.equal(t.outlineClass(outline),'T',`e fit ${sx},${sy}`);
    assert.equal(t.outlineClass([...outline].reverse()),'T',`reversed e fit ${sx},${sy}`);
    assert.ok(t.pickTemplate([e],outline,'e-fit').classMatch);
  }
});
test('45 ft plus cross remains unclassified', () => {
  assert.equal(t.outlineClass([[0,4],[4,4],[4,0],[41,0],[41,4],[45,4],[45,41],[41,41],[41,45],[4,45],[4,41],[0,41]]),null);
});
test('two 4.4 ft E notches remain unclassified', () => {
  assert.equal(t.outlineClass([[0,0],[45,0],[45,10],[40.6,10],[40.6,18],[45,18],[45,27],[40.6,27],[40.6,35],[45,35],[45,45],[0,45]]),null);
});
test('three 4 ft staircase offsets remain unclassified', () => {
  assert.equal(t.outlineClass([[0,0],[45,0],[45,15],[41,15],[41,25],[37,25],[37,35],[33,35],[33,45],[0,45]]),null);
});
for (const [name,outline,expected] of [
  ['asymmetric-notch E',[[0,0],[45,0],[45,10],[40,10],[40,18],[43.5,18],[43.5,27],[37.5,27],[37.5,35],[43.5,35],[43.5,45],[0,45]],null],
  ['L plus asymmetric notch',[[0,0],[20,0],[20,10],[45,10],[45,20],[40,20],[40,28],[43.5,28],[43.5,45],[0,45]],null],
  // Three inner corners permit the single 4 ft collapse. The remaining
  // two-step staircase has the pre-existing T classification.
  ['mixed-depth staircase',[[0,0],[45,0],[45,15],[41,15],[41,25],[36,25],[36,35],[31,35],[31,45],[0,45]],'T'],
]) test(name+' classification without cascading collapses', () => {
  for (const turn of [p=>p,p=>p.map(([x,y])=>[-x,y]),p=>p.map(([x,y])=>[y,x])])
    for (const reverse of [p=>p,p=>[...p].reverse()])
      assert.equal(t.outlineClass(reverse(turn(outline))),expected,name);
});

test('problems name the bad field', () => {
  const ell = T.ell, bad = (patch, want) => {
    const x = structuredClone(ell); patch(x); assert.ok(t.templateProblems(x).some(p => p.startsWith(want)), want + ' ' + t.templateProblems(x));
  };
  bad(x => { x.version = 2; }, 'version');
  bad(x => { x.class = 'rectangle'; }, 'class');
  bad(x => { x.source.kind = 'zillow'; }, 'source');
  bad(x => { x.source.url = 'http://x'; }, 'source');
  bad(x => { x.source.era = 1700; }, 'source');
  bad(x => { x.frontage_ft = 30; }, 'frontage_ft');
  bad(x => { x.stretch.x = [19.5]; }, 'stretch.x');
  bad(x => { x.stretch.y = []; }, 'stretch.y');
  bad(x => { x.optional[0].records = ['nope']; }, 'optional');
  bad(x => { x.optional[0].chance = 2; }, 'optional');
  bad(x => { x.plan.buildings.push({}); }, 'plan');
  bad(x => { x.plan.buildings[0].levels[0].outline = x.plan.buildings[0].levels[0].outline.map(([a,b]) => [a+3,b]); }, 'footprint centre');
  // An owner-drawn template needs no URL.
  const own = structuredClone(ell); own.source = {kind: 'owner', licence: 'household', era: 2024};
  assert.deepEqual(t.templateProblems(own), []);
});

test('stretch shares the change across lines and keeps the centre', () => {
  assert.equal(t.stretchValue(-20, [0], 8), -24);
  assert.equal(t.stretchValue(20, [0], 8), 24);
  assert.equal(t.stretchValue(-5, [-10, 10], 8), -5);  // between two lines: stays put
  assert.equal(t.stretchValue(-5, [-10, 10], 8) - t.stretchValue(-8, [-10, 10], 8), 3, 'sizes between lines kept');
  const p = t.stretchPoints(S.ell, {x: [0], y: [0]}, [8, -6]);
  assert.deepEqual(p[0], [-24, -12]);
  assert.deepEqual(p[4], [24, 12]);
  assert.equal(p[1][0] - p[0][0], 34, 'the front run crossing the line takes the whole change');
});

test('pick prefers the class, honours limits, is deterministic', () => {
  const all = Object.values(T);
  const ell = t.pickTemplate(all, S.ell, 'lot-1');
  assert.equal(ell.id, 'ell_1'); assert.ok(ell.classMatch); assert.deepEqual(ell.delta, [0, 0]);
  // A 48 x 33 L stretches within ±25% and stays within the area tolerance.
  const big = S.ell.map(([x,y]) => [x*1.2, y*1.1]), pick = t.pickTemplate(all, big, 'lot-2');
  assert.equal(pick.id, 'ell_1'); assert.deepEqual(pick.delta.map(v => Math.round(v*100)/100), [8, 3]);
  assert.ok(Math.abs(pick.areaError) <= t.AREA_TOLERANCE);
  // Too big for every template: use the closest plan at its stretch limit.
  const clamped = t.pickTemplate(all, S.ell.map(([x,y]) => [x*1.4, y]), 'lot-3');
  assert.equal(clamped.id, 'ell_1'); assert.equal(clamped.clamped, true);
  assert.deepEqual(clamped.delta, [t.STRETCH_LIMIT*T.ell.frontage_ft, 0]);
});
test('area error ranks a mismatched class instead of filtering it', () => {
  // No class match: falls back to any class that fits, and says so.
  const only = t.pickTemplate([T.rect], S.you, 'lot-4');
  assert.equal(only.classMatch, false);
  assert.ok(Math.abs(only.areaError) > t.AREA_TOLERANCE, 'area error no longer rejects a plan');
});
test('equal fits choose the same id for every key', () => {
  // The id tie break wins for every key, regardless of input order.
  const twins = [T.rect, {...structuredClone(T.rect), id: 'rect_2'}];
  assert.equal(t.pickTemplate(twins, S.rect, 'k').id, t.pickTemplate(twins, S.rect, 'k').id);
  const ids = new Set(Array.from({length: 40}, (_, i) => t.pickTemplate(twins, S.rect, 'k' + i).id));
  assert.deepEqual([...ids], ['rect_1']);
  assert.equal(t.pickTemplate([...twins].reverse(), S.rect, 'different').id, 'rect_1');
});

const rectangle = (width, depth) => [[-width/2,-depth/2],[width/2,-depth/2],[width/2,depth/2],[-width/2,depth/2]];
const sized = (id, width, depth, limit=.25) => {
  const plan = structuredClone(T.rect);
  plan.id=id; plan.frontage_ft=width; plan.depth_ft=depth; plan.max_stretch=limit;
  plan.plan.buildings[0].levels[0].outline=rectangle(width,depth);
  return plan;
};
test('best fit picks large plans for large lots and small plans for small lots', () => {
  const plans=[sized('small',40,30),sized('large',50,37.5)];
  for (const [width,depth,id] of [[49,37,'large'],[41,31,'small']]) {
    for (let key=0;key<40;key++) assert.equal(t.pickTemplate(plans,rectangle(width,depth),key).id,id);
  }
});
test('bigger than every plan picks the largest at its positive limits', () => {
  const plans=[sized('small',40,30),sized('large',50,40)];
  const pick=t.pickTemplate(plans,rectangle(80,70),'huge');
  assert.equal(pick.id,'large'); assert.equal(pick.clamped,true);
  assert.deepEqual(pick.delta,[12.5,10]);
  assert.ok(Math.abs(pick.overflow-(.6-.25+.75-.25))<1e-6);
  // No axis is oversized: positive need pays overflow once, as ranking below checks.
  assert.ok(pick.delta.every(v=>v>0));
  assert.ok(Math.abs(pick.areaError-(62.5*50/(80*70)-1))<1e-6);
});
test('only footprints more than ten percent below compression limits are excluded', () => {
  const plans=[sized('small',40,30),sized('large',50,40)];
  assert.equal(t.pickTemplate(plans,rectangle(20,15),'half'),null);
  const pick=t.pickTemplate(plans,rectangle(30*.95,22.5*.95),'slightly-small');
  assert.equal(pick.id,'small'); assert.equal(pick.clamped,true);
  assert.deepEqual(pick.delta,[-10,-7.5]);
  assert.equal(t.pickTemplate(plans,rectangle(30*.9,22.5*.9),'boundary').id,'small');
  assert.equal(t.pickTemplate(plans,rectangle(30*.9-.001,30),'one-axis'),null);
});
test('undersized beats oversized at equal overflow before class preference', () => {
  const small=sized('undersized',40,40),large=sized('oversized',520/7,40);
  small.class='L'; // Force a class mismatch to prove overflow ranks first.
  // 52/40-1-.25 == 1-52/(520/7)-.25 == .05; oversized pays twice.
  const pick=t.pickTemplate([large,small],rectangle(52,40),'equal');
  assert.equal(pick.id,small.id); assert.equal(pick.classMatch,false);
  assert.ok(Math.abs(pick.overflow-.05)<1e-6); assert.deepEqual(pick.delta,[10,0]);
  assert.ok(Math.abs(t.pickTemplate([large],rectangle(52,40),'oversized').overflow-.05)<1e-6);
});
test('compression limit rounding does not double overflow on the other axis', () => {
  const boundary=sized('boundary',48,30,.2),undersized=sized('undersized',38.4/1.35,39,.2);
  const outline=rectangle(38.4,39);
  assert.ok(Math.abs(t.pickTemplate([undersized],outline,'other').overflow-.15)<1e-9);
  // The boundary plan pays its plain .10 overflow, so it beats .15, not .20.
  for(const plans of [[boundary,undersized],[undersized,boundary]]){
    const pick=t.pickTemplate(plans,outline,'boundary');
    assert.equal(pick.id,boundary.id);assert.ok(Math.abs(pick.overflow-.1)<1e-9);
  }
});
test('compression within tolerance lets class decide against zero overflow', () => {
  const same=sized('same',48,30,.2),width=48*(1-.2-6e-7);
  const wrong=sized('wrong',width,30,.2);wrong.class='L';
  const outline=rectangle(width,30);
  assert.equal(t.pickTemplate([wrong],outline,'wrong').overflow,0);
  for(const plans of [[same,wrong],[wrong,same]]){
    const pick=t.pickTemplate(plans,outline,'epsilon');
    assert.equal(pick.id,same.id);assert.equal(pick.classMatch,true);assert.equal(pick.clamped,false);
    assert.ok(Math.abs(pick.overflow-6e-7)<1e-9);
  }
});
test('in-range fit beats clamped class match and uses class before stretch', () => {
  const mismatch=sized('mismatch',50,30); mismatch.class='L';
  assert.equal(t.pickTemplate([sized('rectangle',40,30),mismatch],rectangle(52,30),'range').id,mismatch.id);
  assert.equal(t.pickTemplate([sized('rectangle',40,30),mismatch],rectangle(49,30),'class').id,'rectangle');
});
test('rank tolerances use id ties for overflow and stretch within one millionth', () => {
  const a=sized('a',40,30),b=sized('b',40.0000001,30);
  for (const width of [40.0000001,60]) {
    assert.equal(t.pickTemplate([b,a],rectangle(width,30),'epsilon').id,'a');
  }
  const c=sized('c',40.01,30);
  assert.equal(t.pickTemplate([a,c],rectangle(60,30),'distinct').id,'c');
});

test('elastic intervals validate independently of legacy lines',()=>{
 const e=structuredClone(T.rect);delete e.stretch;e.elastic={x:[[-19,-5],[5,19]],y:[[-14,14]]};
 assert.deepEqual(t.templateProblems(e),[]);
 for(const zones of [[[-20,0]],[[2,1]],[[-10,5],[4,10]],[[5,10],[-10,-5]],[],[[NaN,5]]]){
  const bad=structuredClone(e);bad.elastic.x=zones;assert.ok(t.templateProblems(bad).includes('elastic.x'));
 }
});
test('elastic map shares delta by zone length and preserves fixed items',()=>{
 const elastic={x:[[-10,0],[5,15]],y:[[-10,10]]};
 assert.equal(t.stretchValue(-5,elastic.x,8),-7);
 assert.equal(t.stretchValue(10,elastic.x,8),12);
 assert.equal(t.stretchValue(20,elastic.x,8),24);
 const plan=structuredClone(T.rect.plan),b=plan.buildings[0];
 b.walls=[{id:'front',from:[-20,-15],to:[20,-15]},{id:'upper',from:[-20,-15],to:[20,-15]},
  {id:'rear',from:[20,15],to:[-20,15]}];
 b.openings=[{id:'a',wall:'front',at:12,width:2},{id:'b',wall:'front',at:16,width:2},
  {id:'stack',wall:'upper',at:12,width:2},{id:'outside',wall:'front',at:3,width:2},
  {id:'reverse',wall:'rear',at:28,width:2}];
 b.porches=[];b.fixtures=[{id:'f',rect:[-8,-2,-4,2]}];b.chimneys=[{id:'c',rect:[7,-2,9,2]}];
 b.roof={sections:[{id:'parent',rect:[-20,-15,20,15]},
  {id:'dormer',rect:[-8,-2,-4,2],dormer_of:[-20,-15,20,15]}]};
 const moved=t.stretchPlan(plan,elastic,[8,4]).buildings[0];
 const o=id=>moved.openings.find(o=>o.id===id);
 assert.deepEqual(moved.openings.map(o=>o.width),[2,2,2,2,2]);
 assert.ok(Math.abs(o('b').at-o('a').at-5.6)<1e-7);
 assert.equal(o('stack').at,o('a').at);assert.equal(o('outside').at,3);
 assert.ok(o('a').at<o('b').at);
 assert.ok(Math.abs(o('reverse').at-(48-o('a').at))<1e-7);
 for(const row of [...moved.fixtures,...moved.chimneys,moved.roof.sections[1]]){
  const old=[...b.fixtures,...b.chimneys,b.roof.sections[1]].find(v=>v.id===row.id);
  assert.ok(Math.abs(row.rect[2]-row.rect[0]-(old.rect[2]-old.rect[0]))<1e-7);
  assert.ok(Math.abs(row.rect[3]-row.rect[1]-(old.rect[3]-old.rect[1]))<1e-7);
 }
 assert.deepEqual(moved.roof.sections[1].dormer_of,moved.roof.sections[0].rect);
 const unequal=[[-10,-5],[0,15]];
 assert.equal(t.stretchValue(-5,unequal,8),-7);
 assert.equal(t.stretchValue(0,unequal,-8),2);
});
test('legacy stretch retains exact coordinate results',()=>{
 const p=structuredClone(T.rect.plan),b=p.buildings[0];b.porches=[];
 b.walls=[{id:'w',from:[-20,-15],to:[20,-15]}];b.openings=[{id:'o',wall:'w',at:8,width:3}];
 b.fixtures=[{id:'f',rect:[-9,-8,-7,-6]}];
 const expected=structuredClone(p),c=expected.buildings[0];
 c.levels[0].outline=[[-24,-12],[24,-12],[24,12],[-24,12]];
 c.walls[0].from=[-24,-12];c.walls[0].to=[24,-12];c.fixtures[0].rect=[-13,-5,-11,-3];
 assert.equal(JSON.stringify(t.stretchPlan(p,{x:[0],y:[0]},[8,-6])),JSON.stringify(expected));
});
test('elastic wall footprints retain thickness and mitres at both limits',()=>{
 const p=structuredClone(T.rect.plan),b=p.buildings[0];b.porches=[];
 b.footprint=structuredClone(S.rect);
 b.walls=[{id:'w',from:[-12,0],to:[12,0],thickness:.5,
  footprint:[[-12.25,-.25],[12.25,-.25],[11.75,.25],[-11.75,.25]]}];
 const zones={x:[[-15,15]],y:[[-10,10]]};
 for(const sign of [-1,1]){
  const delta=[sign*10,sign*7.5],c=t.stretchPlan(p,zones,delta).buildings[0];
  assert.deepEqual(c.footprint,t.stretchPoints(b.footprint,zones,delta));
  const a=b.walls[0],w=c.walls[0];
  for(const [i,v]of a.footprint.entries()){
   const e=Math.hypot(v[0]-a.from[0],v[1]-a.from[1])<=Math.hypot(v[0]-a.to[0],v[1]-a.to[1])?'from':'to';
   for(const k of [0,1])assert.ok(Math.abs(w.footprint[i][k]-w[e][k]-(v[k]-a[e][k]))<1e-9,'wall endpoint offset / 0.5 ft thickness');
  }
 }
});
test('elastic validation and runtime reject inversion',()=>{
 const e=structuredClone(T.rect);delete e.stretch;e.max_stretch=.2;
 e.elastic={x:[[-4,4]],y:[[-10,10]]};
 assert.ok(t.templateProblems(e).includes('elastic.x'));
 for(const dx of [-8,-8.1])assert.throws(()=>t.stretchPlan(e.plan,e,[dx,0]),/invert|collapse/i);
});
test('street slab reader rejects malformed finishes',()=>{
 for(const street_slab of [false,{},'painted_trim',{id:'brick_red',color:'#85817a'},
  {id:'painted_trim'},{id:'painted_trim',color:'#bad'}]){
  assert.ok(t.templateProblems({...T.rect,street_slab}).includes('street_slab'));
 }
 const valid=structuredClone(T.rect);valid.plan.buildings[0].foundation={mode:'fixed',offset_ft:0,thickness_ft:1};
 valid.street_slab={id:'painted_trim',color:'#85817a'};
 assert.ok(!t.templateProblems(valid).includes('street_slab'));
});
test('direct elastic axis map rejects collapsed and inverted zones',()=>{
 for(const delta of [-8,-8.1])assert.throws(()=>t.stretchValue(0,[[-4,4]],delta),/invert|collapse/i);
 assert.ok(Number.isFinite(t.stretchValue(0,[[-4,4]],-7.999)));
});
test('walled dormer groups stay rigid and missing roof keys stay independent',()=>{
 const p=structuredClone(T.rect.plan),b=p.buildings[0];b.porches=[];
 b.roof={sections:[{id:'front-dormer',rect:[-8,-2,-4,2]},
   {rect:[-8,-2,-4,2],dormer_of:[-20,-15,20,15]},{rect:[4,-2,8,2]}]};
 const c=t.stretchPlan(p,{x:[[-10,10]],y:[[-10,10]]},[8,4]).buildings[0];
 assert.ok(Math.abs(c.roof.sections[0].rect[2]-c.roof.sections[0].rect[0]-4)<1e-9);
 assert.ok(Math.abs(c.roof.sections[1].rect[2]-c.roof.sections[1].rect[0]-4)<1e-9);
 assert.ok(Math.abs(c.roof.sections[2].rect[2]-c.roof.sections[2].rect[0]-5.6)<1e-9);
 c.roof.sections[1].rect.forEach((v,k)=>assert.ok(Math.abs(v-[-10.4,-2,-6.4,2][k])<1e-9));
});
test('Python and JavaScript elastic maps agree at boundaries and interiors',()=>{
 for(const row of input.parity)assert.ok(Math.abs(t.stretchValue(row.value,row.zones,row.delta)-row.expected)<1e-9,JSON.stringify(row));
  for(const row of input.wallParity){
   const plan=structuredClone(T.rect.plan);plan.buildings[0].walls=[row.wall];plan.buildings[0].porches=[];
   assert.deepEqual(t.stretchPlan(plan,row.zones,row.delta).buildings[0].walls[0],row.expected);
  }
});
test('stretchPlan is the task 36 seam', () => {
  assert.equal(typeof t.stretchPlan, 'function');
});

if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log('all template contract tests passed');
"""


def main():
    sys.path.insert(0, str(ROOT))
    from tools.neighbourhood_template import stretch_value, stretch_wall, is_dormer
    assert not is_dormer({})
    assert is_dormer({'dormer_of': [-20, -15, 20, 15]})
    assert is_dormer({'roof_group': 'walled/dormer/front'})
    zones = [[-12, -7], [-3, 9]]
    parity = [dict(value=value, zones=zones, delta=delta,
                   expected=stretch_value(value, zones, delta))
              for value in [-20, -12, -10, -7, -5, -3, 0, 9, 20]
              for delta in [-8, 0, 8]]
    shapes = {'rect': RECT, 'ell': ELL, 'tee': TEE, 'you': YOU}
    wall = dict(id='w', **{'from': [-12, 0]}, to=[12, 0], thickness=.5,
                footprint=[[-12.25, -.25], [12.25, -.25], [11.75, .25], [-11.75, .25]])
    wall_zones = dict(x=[[-15, 15]], y=[[-10, 10]])
    wall_parity = [dict(wall=wall, zones=wall_zones, delta=d, expected=stretch_wall(wall, wall_zones, d))
                   for d in [[-10, -7.5], [0, 0], [10, 7.5]]]
    for fixed in ('x', 'y'):
        free = 'y' if fixed == 'x' else 'x'
        fixed_zones = {free: wall_zones[free]}
        for sign in (-1, 0, 1):
            delta = [0, sign*5] if fixed == 'x' else [sign*5, 0]
            wall_parity.append(dict(wall=wall, zones=fixed_zones, delta=delta,
                                    expected=stretch_wall(wall, fixed_zones, delta)))
    for empty in (None, []):
        assert stretch_value(7, empty, 0) == 7
        try:
            stretch_value(7, empty, 1)
            raise AssertionError('Python twin accepted nonzero fixed delta')
        except ValueError:
            pass
    try:
        stretch_value(0, [[-4, 4]], -8)
        raise AssertionError('Python twin accepted inversion')
    except ValueError:
        pass
    keyless_dormer_regression()
    exposed_gable_regression()
    service_door_skip_regression()
    unused_trace_overrides_regression()
    trace_accents_regression()
    templates = {
        'rect': template(RECT, 'rectangle', 'rect_1'),
        'ell': template(ELL, 'L', 'ell_1'),
        'tee': template(TEE, 'T', 'tee_1', {'x': [-14, 14], 'y': [-5]}),
        'you': template(YOU, 'U', 'you_1', {'x': [-14, 14], 'y': [5]}),
    }
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'shapes': shapes, 'templates': templates, 'parity': parity, 'wallParity': wall_parity})
    print(out)
    if code is None:
        return 0
    return code


def keyless_dormer_regression():
    from copy import deepcopy
    from tools.neighbourhood_template import derive_openings
    outline = [[0, 0], [40, 0], [40, 30], [0, 30]]
    trace = dict(id='keyless', footprint=outline,
                 levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 elastic=dict(x=[[1, 39]], y=[[1, 29]]), max_stretch=.2,
                 estimates=[], porches=[], openings={}, roof_sections=[dict(
                     id='dormer', dormer_of=[0, 0, 40, 30], rect=[0, 4, 4, 8],
                     kind='flat', level='main', plate=6, pitch=0)])
    named = derive_openings(trace)['openings']
    keyless = deepcopy(trace)
    del keyless['roof_sections'][0]['id']
    actual = derive_openings(keyless)['openings']
    assert actual == named, 'Python keyless dormer must retain the named dormer clearance'
    assert [o['at'] for o in actual['main-w3']] == [7.5, 19.5]
    print('ok Python keyless dormer preserves fixed-rect opening clearance', flush=True)


def exposed_gable_regression():
    from copy import deepcopy
    from tools.neighbourhood_template import derive_openings
    outline = [[0, 0], [40, 0], [40, 60], [0, 60]]
    section = dict(id='front', kind='gable', level='main', rect=[0, 0, 40, 30],
                   ridge='y', plate=9, pitch=6)
    trace = dict(id='gable-seam', footprint=outline,
                 levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 fixed_axes=['x'], elastic=dict(y=[[1, 59]]), max_stretch=.1,
                 estimates=[], porches=[], openings={}, roof_sections=[section],
                 gable_openings=[dict(id='vent', section='front', gable='front', kind='window',
                                      x=20, width=1, sill=6, head=7)])
    exposed = derive_openings(trace)
    assert [o['id'] for o in exposed['gable_openings']] == ['vent', 'derived-vent-rear']
    joined = deepcopy(trace)
    joined['roof_sections'].append(dict(section, id='rear', rect=[0, 30, 40, 60]))
    result = derive_openings(joined)
    assert [o['id'] for o in result['gable_openings']] == ['vent'], 'never mirror into an internal roof seam'
    assert 'exposed' in result['derived_openings_skipped']['derived-vent-rear']
    assert derive_openings(result) == result
    print('ok mirrored gable units require an exposed matching end, including fixed axes', flush=True)


def service_door_skip_regression():
    from tools.neighbourhood_template import derive_openings, compile_trace
    outline = [[0, 0], [40, 0], [40, 40], [0, 40]]
    trace = dict(id='no-service-carrier', **{'class': 'rectangle'}, source={}, materials={}, footprint=outline,
                 levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 wall_loops=[dict(id='main', level='main', ceiling=9, outline=outline),
                             dict(id='garage', level='main', ceiling=9, outline=[[30, 10], [40, 10], [40, 16], [30, 16]])],
                 fixed_axes=['x'], elastic=dict(y=[[20, 38]]), max_stretch=.1,
                 estimates=[], porches=[], roof_sections=[],
                 openings={'garage-w0': [dict(id='garage-door', kind='garage', at=5, width=9, sill=0, head=7)],
                           'garage-w2': [dict(id='rear-evidence', kind='window', at=5, width=3, sill=3, head=7)]})
    result = derive_openings(trace)
    assert not any(o['id'].startswith('derived-service-') for rows in result['openings'].values() for o in rows)
    assert result['openings']['garage-w0'] == trace['openings']['garage-w0']
    assert result['openings']['garage-w2'] == trace['openings']['garage-w2']
    assert 'No clear non-street garage wall' in result['derived_openings_skipped']['service-door']
    assert compile_trace(result)['derived_openings_skipped'] == result['derived_openings_skipped']
    assert derive_openings(result) == result
    print('ok missing garage service carrier skips the convenience opening with a reason', flush=True)


def unused_trace_overrides_regression():
    from tools.neighbourhood_template import compile_trace, derive_openings

    outline = [[0, 0], [20, 0], [20, 20], [0, 20]]
    trace = dict(id='unused-overrides', **{'class': 'rectangle'}, source={}, materials={},
                 footprint=outline, levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 elastic={}, max_stretch=0, estimates=[], porches=[], openings={}, roof_sections=[],
                 wall_segments={'main-w0': [
                     {'from': [0, 0], 'to': [14, 0], 'exterior': False},
                     {'from': [14, 0], 'to': [20, 0], 'exterior': True},
                 ]})
    derived = derive_openings(trace)
    assert 'no front unit fits' in derived['derived_openings_skipped']['main-w0-1']
    faces = {'right': {'id': 'lap'}}
    walls = compile_trace(dict(derived, wall_faces={'main-w0-1': faces}))['plan']['buildings'][0]['walls']
    assert next(w for w in walls if w['id'] == 'main-w0-1')['faces'] == faces
    for key, entries in (
        ('omit_derived_windows', {'derived-main-w0-1-1': 'No clearance', 'unknown-window': 'Typo'}),
        ('wall_faces', {'main-w0': faces, 'unknown-wall': faces}),
    ):
        try:
            compile_trace(dict(derived, **{key: entries}))
        except ValueError as exc:
            assert key in str(exc) and all(entry in str(exc) for entry in entries), str(exc)
        else:
            raise AssertionError(f'{key}: expected ValueError naming {list(entries)}')
    print('ok trace overrides must match derived openings and exterior wall segments', flush=True)


def trace_accents_regression():
    from tools.neighbourhood_template import compile_trace

    directory = ROOT / 'static/twin/neighbourhood/templates'
    slab_trace = json.loads((directory / 'neo_traditional_a.trace.json').read_text(encoding='utf-8'))
    for bad in (False, {}, 'painted_trim', {'id': 'brick_red', 'color': '#85817a'},
                {'id': 'painted_trim'}, {'id': 'painted_trim', 'color': '#bad'},
                {'id': 'painted_trim', 'color': '#123456'}):
        try:
            compile_trace(dict(slab_trace, street_slab=bad))
        except ValueError as error:
            assert 'street slab' in str(error).lower(), error
        else:
            raise AssertionError(f'invalid street_slab accepted: {bad!r}')
    conflict = dict(slab_trace, foundation={**slab_trace['foundation'],
                    'materials': {'slab': {'id': 'painted_trim', 'color': '#85817a'}}})
    try:
        compile_trace(conflict)
    except ValueError as error:
        assert 'street_slab conflicts' in str(error), error
    else:
        raise AssertionError('street_slab silently overrides authored slab')
    trace = json.loads((directory / 'suburban_garage_c.trace.json').read_text(encoding='utf-8'))
    trace.pop('accents', None)
    plain = compile_trace(trace)
    assert 'accent_finishes' not in plain
    for accents, expected in (
        (['#bad'], 'Invalid accent colour'),
        (['#012345'], 'Unused accent colour #012345'),
        ([trace['materials']['siding']['color']], 'main siding colour'),
        ('#795237', 'accents must be a list'),
    ):
        try:
            compile_trace(dict(trace, accents=accents))
        except ValueError as error:
            assert expected in str(error), error
        else:
            raise AssertionError(f'{accents!r}: expected {expected}')
    marked = compile_trace(dict(trace, accents=['#795237', '#8E8779']))
    paths = marked.pop('accent_finishes')
    assert marked == plain
    finishes = []
    for keys in paths:
        finish = plain['plan']
        for key in keys:
            finish = finish[key]
        finishes.append(finish['color'])
    assert set(finishes) == {'#795237', '#8e8779'}
    assert finishes.count('#795237') >= 4
    print('ok trace accent validation and marked finish paths', flush=True)

    path = directory / 'craftsman_a.json'
    trace = json.loads((directory / 'craftsman_a.trace.json').read_text(encoding='utf-8'))
    serialized = json.dumps(compile_trace(trace), indent=2, ensure_ascii=False) + '\n'
    assert serialized.encode('utf-8') == path.read_bytes().replace(b'\r\n', b'\n')
    print('ok no-accent compiler byte parity', flush=True)


if __name__ == '__main__':
    sys.exit(main())
