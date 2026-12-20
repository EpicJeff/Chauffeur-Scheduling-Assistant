// Piece anchors reuse the fixture anchor mechanism. Stored local coordinates
// and surface normals are authoritative; optional facing stores a separate
// piece-local aim. at remains the existing lot-foot fallback.
import { pieceFrame, pieceVector } from './piece_frames.js';
import { buildingBase, groundAt } from './twin_ground.js';
import { yardSeat } from './piece_host_reseat.js';

export function pieceFixturePoint(plan, anchor) {
  const h=anchor?.host;if(h?.kind!=='piece')return null;
  if(h.site===true){
    const f=pieceFrame(plan,{kind:h.piece_kind,id:h.id,site:true,...(h.segment!==undefined?{segment:h.segment}:{})});if(!f)return null;
    const v=pieceVector(f,anchor.local),ref={kind:h.piece_kind,id:h.id,site:true,...(h.segment!==undefined?{segment:h.segment}:{})};
    const seated=yardSeat(plan,ref,anchor.local,anchor.normal || [0,0,1]);
    return {at:seated?.point || f.origin.map((x,i)=>x+v[i]),normal:pieceVector(f,anchor.facing || anchor.normal || [0,0,1]),yaw:f.yaw_deg};
  }
  const b=plan.buildings?.find(b=>b.id===h.building);
  const f=b && pieceFrame(b,{kind:h.piece_kind,id:h.id,...(h.porch?{porch:h.porch}:{})});
  if(!f)return null;
  const vector=pieceVector(f,anchor.local),p=f.origin.map((v,i)=>v+vector[i]);
  const lot={yaw_deg:b.rotation || 0},at=pieceVector(lot,p),n=pieceVector(lot,pieceVector(f,anchor.facing || anchor.normal || [0,0,1]));
  return {at:[at[0]+(b.position?.[0] || 0),at[1]+(b.position?.[1] || 0),at[2]+buildingBase(plan,b)],normal:n,yaw:(b.rotation || 0)+f.yaw_deg};
}

export function updatePieceFixtureNormal(plan, fixture, change) {
  const field=fixture.shape==='model'?'mount_normal':fixture.shape==='area'?'facing':null;
  if(!field || !(field in change) || fixture.anchor?.host?.kind!=='piece')return;
  if(fixture[field]==='out'){delete fixture.anchor.facing;return;}
  const resolved=pieceFixturePoint(plan,fixture.anchor);
  if(!resolved)return;
  const value=fixture[field],normal=Array.isArray(value)?value:value==='down'?[0,0,-1]:value==='up'?[0,0,1]:resolved.normal;
  const length=Math.hypot(...normal);
  if(!length || !Number.isFinite(length))throw new Error('Choose a finite facing normal.');
  fixture.anchor.facing=pieceVector({yaw_deg:-resolved.yaw},normal.map(v=>v/length));
}
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const unit=v=>{const n=Math.hypot(...v);return v.map(x=>x/n);};
const rotate=(v,n,a)=>{const c=Math.cos(a),s=Math.sin(a),x=cross(n,v),d=dot(n,v);return v.map((v,i)=>v*c+x[i]*s+n[i]*d*(1-c));};
function tangent(normal, record, model) {
  const axis=n=>{for(const seed of [[1,0,0],[0,0,1],[0,1,0]]){const d=dot(seed,n),v=seed.map((v,i)=>v-d*n[i]);if(Math.hypot(...v)>1e-5)return unit(v);}};
  if(!model)return axis(normal);
  const dir=record?.anchors?.find(a=>a.kind==='mount')?.dir || [0,-1,0],turn=(record?.fix?.turn || 0)*Math.PI/180;
  const source=unit([dir[0]*Math.cos(turn)+dir[2]*Math.sin(turn),dir[1],-dir[0]*Math.sin(turn)+dir[2]*Math.cos(turn)]);
  const target=[-normal[0],-normal[2],normal[1]],seed=Math.abs(source[0])<.9?[1,0,0]:[0,1,0],d=dot(seed,source);
  const t=unit(seed.map((v,i)=>v-d*source[i]));let w=1+dot(source,target),q;
  if(w>=1e-8)q=cross(source,target);
  else {w=0;q=Math.abs(source[0])>Math.abs(source[2])?[-source[1],source[0],0]:[0,-source[2],source[1]];}
  const length=Math.hypot(...q,w);q=q.map(v=>v/length);w/=length;
  const uv=cross(q,t),uuv=cross(q,uv),v=t.map((v,i)=>v+2*(w*uv[i]+uuv[i]));
  return [v[0],-v[2],v[1]];
}
export function followPieceFixtures(plan, before = null, getRecord = () => null) {
  const reference=(f,p)=>f.ref==='ground'?groundAt(plan,...p):f.ref==='floor'
    ? (()=>{const b=plan.buildings?.find(b=>b.id===f.building),l=b?.levels?.find(l=>l.id===f.level);return l ? buildingBase(plan,b)+l.elevation : 0;})() : 0;
  for(const f of Object.values(plan.light_fixtures || {}).flat()) {
    const resolved=pieceFixturePoint(plan,f.anchor);
    if(resolved) {
      const old=before && pieceFixturePoint(before,f.anchor),yaw=(resolved.yaw-(old?.yaw ?? resolved.yaw))*Math.PI/180;
      if(old && Math.abs(yaw)>1e-9 && ['model','area'].includes(f.shape)) {
        const model=f.shape==='model',record=f.model_frame || getRecord(f.model);
        const x=rotate(rotate(tangent(old.normal,record,model),old.normal,(f.rotation_deg || 0)*Math.PI/180),[0,0,1],yaw);
        const base=tangent(resolved.normal,record,model);
        f.rotation_deg=(Math.atan2(dot(resolved.normal,cross(base,x)),dot(base,x))*180/Math.PI+360)%360;
      }
      const prior=f.at;
      if(f.aim && prior) {
        const v=f.aim.map((v,i)=>v-prior[i]),c=Math.cos(yaw),s=Math.sin(yaw);
        const direction=[c*v[0]-s*v[1],s*v[0]+c*v[1],v[2]];
        f.aim=resolved.at.map((v,i)=>v+direction[i]-(i===2?reference(f,resolved.at):0));
      }
      f.at=[...resolved.at];f.at[2]-=reference(f,resolved.at);
      if(f.shape==='model')f.mount_normal=resolved.normal;
      if(f.shape==='area')f.facing=resolved.normal;
    }
    if(f.anchors)f.path=f.path.map((p,i)=>{const r=pieceFixturePoint(plan,f.anchors[i]);return r?[r.at[0],r.at[1],r.at[2]-reference(f,r.at)]:p;});
  }
}
