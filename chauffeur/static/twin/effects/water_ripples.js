import * as THREE from 'three';
import { surfaceMaterial, CHOP_WAVE_SPEED_GAIN } from './water_surface.js';
import { CHOP_CAUSTIC_SPEED_GAIN } from './underwater.js';
import { groundAt, poolDatum, inPolygon, edgeDistance, segmentIntersection } from '../twin_ground.js';
import { resolveFixture } from '../live/emitters.js';
import { effectTarget } from './driver.js';

export const CHOP_EASE_SECONDS = 3;
const amplitude = pose => pose?.active ? pose.opacity * (.25 + .75 * pose.t) : 0;

export function waterBodies(plan) {
  const pool = plan.site?.pool;
  if (!pool?.polygon || pool.polygon.length < 3) return [];
  const base = poolDatum(plan, pool);
  return [...(pool.features || []).filter(f => f.kind === 'spa' && f.polygon?.length >= 3).reverse().map(f => ({
    id: f.id, polygon: f.polygon, height: (f.mode || 'raised') === 'raised' ? base + .45 + (f.raise_in ?? 12) / 12 - 2 / 12 : base - .25,
  })), {id: pool.id || 'pool:0', polygon: pool.polygon, height: base - .25}];
}

// The waterfall visual and surface response must agree about the receiving water.
export function effectLanding(plan, point, bodies = waterBodies(plan), normal = null) {
  if (normal) {
    // A fall off a rim lands where it is thrown, never in the basin behind the rim.
    const step = sign => [point[0] + sign * normal[0] * .75, point[1] + sign * normal[1] * .75];
    const into = bodies.find(body => inPolygon(body.polygon, ...step(1)));
    if (into) return {height: into.height, body: into};
    bodies = bodies.filter(body => !inPolygon(body.polygon, ...step(-1)));
  }
  for (const body of bodies) if (inPolygon(body.polygon, ...point) || body.polygon.some((p,i) =>
    edgeDistance(point, p, body.polygon[(i + 1) % body.polygon.length]) <= 3)) return {height: body.height, body};
  return {height: groundAt(plan, ...point), body: null};
}

export function waterAim(plan, point, radius, bodies = waterBodies(plan)) {
  const distance = body => inPolygon(body.polygon, ...point) ? 0 : Math.min(...body.polygon.map((p,i) => edgeDistance(point, p, body.polygon[(i+1)%body.polygon.length])));
  const body = bodies.map((body,i) => ({body,i,d:distance(body)})).filter(row => row.d <= radius).sort((a,b) => a.d-b.d || a.i-b.i)[0]?.body;
  let centre = body?.polygon.reduce((sum,p) => sum.map((v,k) => v+p[k]/body.polygon.length), [0,0]);
  if (body && !inPolygon(body.polygon, ...centre)) {
    const points = body.polygon.map(p => new THREE.Vector2(...p));
    const triangle = THREE.ShapeUtils.triangulateShape(points, [])[0];
    centre = [0,1].map(k => triangle.reduce((sum,i) => sum+body.polygon[i][k]/3, 0));
  }
  if (!centre) centre = (plan.site?.lot || [[0,0]]).reduce((sum,p,_,rows) => sum.map((v,k) => v+p[k]/rows.length), [0,0]);
  const length = Math.hypot(centre[0]-point[0], centre[1]-point[1]);
  const normal = length > .001 ? [(centre[0]-point[0])/length, (centre[1]-point[1])/length] : [1,0];
  return {body, origin: point, normal};
}

export function spaAim(plan, point, bodies = waterBodies(plan)) {
  const body=effectLanding(plan,point,bodies).body;
  return waterAim(plan,point,3,body?[body]:[]);
}

// Intersect the aim ray with the polygon, keeping the landing inside even on
// a concave body. Both the visual and its moving ripple use this same point.
export function waterReach(aim, size) {
  const {body, origin: p, normal: n} = aim;
  let reach = size;
  if (body) {
    const cuts = [0], cross = (a,b) => a[0]*b[1]-a[1]*b[0];
    body.polygon.forEach((a,i) => {
      const b=body.polygon[(i+1)%body.polygon.length], edge=[b[0]-a[0],b[1]-a[1]], delta=[a[0]-p[0],a[1]-p[1]], denominator=cross(n,edge);
      if (Math.abs(denominator)<1e-8) return;
      const t=cross(delta,edge)/denominator, u=cross(delta,n)/denominator;
      if(t>=0 && u>=0 && u<=1)cuts.push(t);
    });
    cuts.sort((a,b)=>a-b);
    for(let i=1;i<cuts.length;i++) {
      const low=cuts[i-1],high=cuts[i],mid=(low+high)/2;
      if(high-low<.001 || !inPolygon(body.polygon,p[0]+n[0]*mid,p[1]+n[1]*mid))continue;
      const margin=Math.min(.4,(high-low)/4);
      reach=Math.max(low+margin,Math.min(high-margin,size));break;
    }
  }
  return [p[0]+n[0]*reach,p[1]+n[1]*reach,body?.height ?? 0];
}

// A spa jet boils up two thirds of the way to where its stream would reach
// (user, 2026-11-17); its surface ripples start at the same place.
export const SPA_BOIL_REACH = 2 / 3;
export function spaBoil(aim, size) {
  const end = waterReach(aim, size), p = aim.origin;
  return [p[0] + (end[0] - p[0]) * SPA_BOIL_REACH, p[1] + (end[1] - p[1]) * SPA_BOIL_REACH, end[2]];
}

function waterLine(body, a, b) {
  const dx=b[0]-a[0],dy=b[1]-a[1],length=dx*dx+dy*dy;
  if(length<1e-8)return inPolygon(body.polygon,...a)?[a,b]:null;
  const cuts=[0,1];
  body.polygon.forEach((p,i)=>{
    const hit=segmentIntersection(a,b,p,body.polygon[(i+1)%body.polygon.length]);
    if(hit)cuts.push(((hit[0]-a[0])*dx+(hit[1]-a[1])*dy)/length);
  });
  cuts.sort((a,b)=>a-b);let result=null,span=0;
  for(let i=1;i<cuts.length;i++){
    const lo=cuts[i-1],hi=cuts[i],mid=(lo+hi)/2;
    if(hi-lo>span && inPolygon(body.polygon,a[0]+dx*mid,a[1]+dy*mid)){
      result=[[a[0]+dx*lo,a[1]+dy*lo],[a[0]+dx*hi,a[1]+dy*hi]];span=hi-lo;
    }
  }
  return result;
}

export function rippleSources(plan) {
  const bodies = waterBodies(plan).map(b => ({...b, sources: []}));
  for (const f of plan.effect_fixtures || []) {
    if (f.orphaned || !['waterfall', 'fountain', 'bubbler', 'spa_jet', 'deck_jet', 'sheer'].includes(f.type)) continue;
    const resolved = resolveFixture(f, plan);
    if (['spa_jet','deck_jet'].includes(f.type)) {
      const aim=f.type==='spa_jet'?spaAim(plan,resolved.at,bodies):waterAim(plan,resolved.at,12,bodies);
      if(aim.body)aim.body.sources.push({fixture:f,aim:{...aim,body:{id:aim.body.id,polygon:aim.body.polygon,height:aim.body.height}},a:resolved.at.slice(0,2),b:resolved.at.slice(0,2)});
    } else if (!['waterfall','sheer'].includes(f.type)) {
      const body = bodies.find(b => inPolygon(b.polygon, ...resolved.at));
      if (body) body.sources.push({fixture: f, a: resolved.at.slice(0,2), b: resolved.at.slice(0,2)});
    } else for (let i = 1; i < resolved.path.length; i++) {
      const a = resolved.path[i - 1], b = resolved.path[i], mid = a.map((v,k) => (v + b[k]) / 2);
      const normal = ['out','in'].includes(f.facing) ? resolved.normal
        : resolveFixture({...f, path: [a,b], ref: 'absolute', facing: 'out'}, plan).normal;
      const body = effectLanding(plan, mid, bodies, normal).body;
      if (!body) continue;
      if (f.drop_ft != null && Math.abs(mid[2] - f.drop_ft - body.height) > .1) continue;
      if(f.type==='sheer') {
        const sizes=[f.size_min??.5,f.size_max??3],offset=(p,size)=>p.slice(0,2).map((v,k)=>v+normal[k]*size);
        const sweep=[offset(a,sizes[0]),offset(b,sizes[0]),offset(b,sizes[1]),offset(a,sizes[1])];
        if(!sweep.some(p=>inPolygon(body.polygon,...p)) && !body.polygon.some(p=>inPolygon(sweep,...p)) && !sweep.some((p,i)=>waterLine(body,p,sweep[(i+1)%sweep.length])))continue;
      }
      body.sources.push({fixture: f, a: a.slice(0,2), b: b.slice(0,2), normal});
    }
  }
  for (const body of bodies) {
    // A multi-segment fall is one fixture; the contact budget must not weight it
    // more heavily or leave a running feature out of the whole-body response.
    body.fixtures = [...new Map(body.sources.map(s => [s.fixture.id, s.fixture])).values()];
    const centre = body.polygon.reduce((s,p) => s.map((v,k) => v + p[k] / body.polygon.length), [0,0]);
    const distance = s => edgeDistance(centre, s.a, s.b);
    body.sources.sort((a,b) => distance(a) - distance(b));
    body.sources = body.sources.slice(0,8);
  }
  return bodies.filter(b => b.sources.length);
}

// Compatibility entry point; the surface owns the single water shader hook.
export function rippleMaterial(source, body, options = {}) {
  return surfaceMaterial(source, body, options);
}

export function updateChop(rows, fixtures, seconds, tier) {
  const poses = new Map(fixtures.map(row => [row.fixture.id, row]));
  for (const row of rows) {
    const sources = row.body.fixtures || [...new Map(row.body.sources.map(s => [s.fixture.id, s.fixture])).values()];
    const target = Math.sqrt(sources.reduce((sum, f) => sum + amplitude(poses.get(f.id)), 0) / sources.length);
    const motion = row.uniforms.waterMotion.value;
    const now = Number.isFinite(seconds) ? Math.max(row.chop?.clock ?? seconds, seconds) : row.chop?.clock ?? 0;
    const dt = row.chop ? now - row.chop.clock : 0, previous = motion.x;
    row.chop = {target, clock:now};
    // Low shows the current still pose, like the fixture driver. It never
    // animates a settling transition or asks for another frame.
    if (tier === 'low') { motion.x = target; continue; }
    const decay = Math.exp(-dt / CHOP_EASE_SECONDS);
    motion.x = target + (previous - target) * decay;
    // Integrate speed rather than multiplying the wall clock by a changing
    // gain, which would jump wave phases whenever a pump changes level.
    const travel = target * dt + (previous - target) * CHOP_EASE_SECONDS * (1 - decay);
    motion.y += travel * CHOP_WAVE_SPEED_GAIN;
    motion.z += travel * CHOP_CAUSTIC_SPEED_GAIN;
  }
}

export function updateRipples(rows, fixtures, seconds, tier) {
  for (const {body, uniforms} of rows) {
    uniforms.rippleTime.value = tier === 'low' ? 0 : seconds;
    const lines = uniforms.rippleLines.value;
    body.sources.forEach((source,i) => {
      const f = source.fixture, pose = fixtures.find(r => r.fixture.id === f.id) || {...effectTarget(f), opacity: 0};
      uniforms.rippleStrength.value[i] = amplitude(pose);
      if(source.aim) {
        const [x, y] = (f.type==='spa_jet' ? spaBoil : waterReach)(source.aim, pose.size);
        lines.set([x,y,x,y], i*4);
        return;
      }
      const flow = source.normal ? f.type==='sheer' ? pose.size : (.08 + pose.size * .6) * (1 - Math.exp(-6)) : 0;
      const offset = source.normal?.map(v => v * flow) || [0,0];
      const a = [source.a[0]+offset[0], source.a[1]+offset[1]];
      const b = [source.b[0]+offset[0], source.b[1]+offset[1]];
      lines.set([...a,...b], i*4);
      if(f.type==='sheer') {
        const line = waterLine(body, a, b);
        if (line) lines.set([...line[0],...line[1]], i*4);
        else uniforms.rippleStrength.value[i] = 0;
      }
    });
  }
}
