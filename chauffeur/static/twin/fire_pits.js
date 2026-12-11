import { inPolygon, edgeDistance, segmentIntersection } from './twin_ground.js';
import { simpleOutline } from './path_shapes.js';
import * as THREE from 'three';
import { polygon, addMesh } from './twin_generator.js';
import { insetPorch, porchFoundationRole } from './twin_porch_foundation.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { FIRE_FLICKER_GLSL, FIRE_EMBER_GLSL, firePhase } from './effects/fire_flicker.js';

// Shared across pits, including independently switched pits after static batching.
// Slots are vertex data, not materials: the existing ember/log draw counts survive.
function emberSlot(material, entity, pulse = true) {
  if (!material.userData.fireEmbers) {
    const data = {entities: [], levels: {value: []}, time: {value: 0}};
    material.userData.fireEmbers = data;
    material.emissive.set('#ff4a12'); material.emissiveIntensity = 0;
    material.onBeforeCompile = shader => {
      shader.uniforms.emberLevels = data.levels; shader.uniforms.emberTime = data.time;
      shader.vertexShader = `attribute vec3 emberData; uniform float emberLevels[${data.entities.length}];
        varying float vEmberPhase,vEmberLevel,vEmberPulse;\n` + shader.vertexShader.replace('#include <begin_vertex>',
        `#include <begin_vertex>\n vEmberPhase=emberData.x;vEmberPulse=emberData.z;vEmberLevel=emberLevels[int(emberData.y)]*mix(.25*smoothstep(.1,.7,normal.y),1.,vEmberPulse);`);
      shader.fragmentShader = `uniform float emberTime; varying float vEmberPhase,vEmberLevel,vEmberPulse;\n${FIRE_EMBER_GLSL}\n`
        + shader.fragmentShader.replace('#include <emissivemap_fragment>',
          `#include <emissivemap_fragment>\n totalEmissiveRadiance*=vEmberLevel*mix(1.,fireEmberPulse(emberTime,vEmberPhase),vEmberPulse);`);
    };
    material.customProgramCacheKey = () => `fire-embers-v2:${data.entities.length}`;
    material.onBeforeRender = function(renderer) {
      this.emissiveIntensity = data.levels.value.some(Boolean)
        ? THREE.MathUtils.lerp(.9,1.6,THREE.MathUtils.smoothstep(renderer.toneMappingExposure ?? 1,1.02,1.2)) : 0;
    };
  }
  const data = material.userData.fireEmbers, slot = data.entities.length;
  data.entities.push(entity || null); data.levels.value.push(data.carry?.get(entity || null) ?? 0);
  material.needsUpdate = true; // Reuse the cached program unless the slot count changed.
  return (geometry, phase = 0) => {
    const values = [];
    for (let i=0;i<geometry.attributes.position.count;i++) values.push(phase,slot,pulse?1:0);
    geometry.setAttribute('emberData',new THREE.Float32BufferAttribute(values,3));
    return geometry;
  };
}

export function firePitOptions(pit) {
  const gas = pit.fuel === 'gas';
  return { fuel: gas ? 'gas' : 'wood', body: pit.body || 'stone', top: pit.top ?? (gas ? 'granite' : 'none'),
    height: (pit.height_in ?? (gas ? 18 : 16.8)) / 12, glass: pit.glass || 'amber',
    detailed: ['fuel', 'body', 'top', 'height_in', 'glass', 'entity'].some(key => key in pit) };
}

export const roundPit = pit => (pit.shape || 'round') === 'round';
export function placedPit(shape, at, options = {}) {
  if (shape === 'round') return { shape, at, radius: options.radius ?? 2 };
  const width = shape === 'square' ? options.side ?? 4 : options.width ?? 4;
  const depth = shape === 'square' ? width : options.depth ?? 6;
  const [x, y] = at;
  return { shape, polygon: [[x-width/2, y-depth/2], [x+width/2, y-depth/2], [x+width/2, y+depth/2], [x-width/2, y+depth/2]] };
}
export function firePitOutline(pit) {
  return roundPit(pit) ? Array.from({ length: 24 }, (_, i) => {
    const angle = i * Math.PI / 12 + (pit.rotation || 0) * Math.PI / 180;
    return [pit.at[0] + (pit.radius ?? 2) * Math.cos(angle), pit.at[1] + (pit.radius ?? 2) * Math.sin(angle)];
  }) : pit.polygon;
}
export function firePitRings(pit) {
  let outer = firePitOutline(pit);
  const area = outer.reduce((s, p, i) => s + p[0]*outer[(i+1)%outer.length][1] - p[1]*outer[(i+1)%outer.length][0], 0);
  if (area < 0) outer = [...outer].reverse();
  const edge = (a, b) => { const x=b[0]-a[0], y=b[1]-a[1], l=Math.hypot(x,y); return [x/l,y/l]; };
  const inside = point => inPolygon(outer, ...point);
  // Keep the inset inside concave outlines too. Narrow necks reduce the wall
  // thickness rather than letting the bowl poke through a neighbouring wall.
  for (let width = .35, attempt = 0; attempt < 32; attempt++, width /= 2) {
    const inner = outer.map((p, i) => {
      const a=edge(outer[(i+outer.length-1)%outer.length],p), b=edge(p,outer[(i+1)%outer.length]);
      const den=1+a[0]*b[0]+a[1]*b[1];
      return den > 1e-10 ? [p[0]-(a[1]+b[1])*width/den,p[1]+(a[0]+b[0])*width/den] : [p[0]-b[1]*width,p[1]+b[0]*width];
    });
    if (simpleOutline(inner) && inner.every((p,i) => inside(p) && inside(p.map((v,k)=>(v+inner[(i+1)%inner.length][k])/2)))) return { outer, inner };
  }
  return { outer, inner: [] };
}

// A disk wholly inside the bowl keeps logs, chips and flames off masonry even
// on a narrow or concave drawn outline. Prefer its centre; fall back to triangle
// incentres when the polygon's mean is outside (e.g. an L-shaped pit).
export function firePitLayout(pit) {
  const rings = firePitRings(pit), { inner, outer } = rings;
  const mean = outer.reduce((s,p) => s.map((v,i) => v+p[i]/outer.length), [0,0]);
  if (!inner.length) return { ...rings, centre: mean, radius: 0 };
  const distance = p => Math.min(...inner.map((a,i) => {
    const b=inner[(i+1)%inner.length], dx=b[0]-a[0],dy=b[1]-a[1];
    const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));
    return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);
  }));
  const candidates = [mean, ...THREE.ShapeUtils.triangulateShape(inner.map(p=>new THREE.Vector2(...p)), []).map(ids => {
    const ps=ids.map(i=>inner[i]), weights=ps.map((_,i)=>Math.hypot(...ps[(i+1)%3].map((v,k)=>v-ps[(i+2)%3][k]))), sum=weights.reduce((a,b)=>a+b,0);
    return [0,1].map(k=>ps.reduce((s,p,i)=>s+p[k]*weights[i]/sum,0));
  })].filter(p=>inPolygon(inner,...p));
  candidates.sort((a,b)=>distance(b)-distance(a));
  const centre=candidates[0] || mean;
  return { ...rings, centre, radius: candidates.length ? distance(centre)*.92 : 0 };
}

function seeded(pit) {
  let seed=2166136261;
  for (const c of String(pit.id || JSON.stringify(firePitOutline(pit)))) seed=Math.imul(seed^c.charCodeAt(0),16777619);
  return () => { seed=Math.imul(seed,1664525)+1013904223|0; return (seed>>>0)/4294967296; };
}

function joined(parts) {
  const plain=parts.map(g=>g.index?g.toNonIndexed():g);
  const result=mergeGeometries(plain);
  for(const g of new Set([...parts,...plain]))g.dispose();
  return result;
}

// Gas is a solid table with only a shallow pan cutout. Non-round outlines get
// a rectangular pan aligned with their longest edge, including rotated tables.
export function gasTableLayout(pit) {
  const layout=firePitLayout(pit), {outer}=layout;
  const lengths=outer.map((a,i)=>Math.hypot(...outer[(i+1)%outer.length].map((v,k)=>v-a[k])));
  const edge=lengths.indexOf(Math.max(...lengths)), a=outer[edge], b=outer[(edge+1)%outer.length];
  const u=b.map((v,k)=>(v-a[k])/lengths[edge]), v=[-u[1],u[0]];
  const project=p=>[p[0]*u[0]+p[1]*u[1],p[0]*v[0]+p[1]*v[1]];
  const world=([x,y])=>[x*u[0]+y*v[0],x*u[1]+y*v[1]];
  const ps=outer.map(project), lo=[0,1].map(k=>Math.min(...ps.map(p=>p[k]))), hi=[0,1].map(k=>Math.max(...ps.map(p=>p[k])));
  const span=Math.min(hi[0]-lo[0],hi[1]-lo[1]), overhang=Math.min(1/12,span/8);
  // Preserve existing sub-six-inch authored outlines; those cannot physically
  // fit a three-inch border plus a burner, so use a proportional tiny fallback.
  const border=Math.min(Math.max(.25,Math.min(2/3,span*.2)),span*.4);
  const inset=Math.max(.01,border-overhang), slab=insetPorch(outer,-overhang);
  let pan;
  if(roundPit(pit))pan=insetPorch(outer,inset);
  else {
    const centre=project(layout.centre), widths=hi.map((n,k)=>n-lo[k]-2*inset);
    const rectangle=scale=>[[-1,-1],[1,-1],[1,1],[-1,1]].map(sign=>world(centre.map((n,k)=>n+sign[k]*widths[k]*scale/2)));
    for(let scale=1;scale>1e-5;scale*=.85){
      const candidate=rectangle(scale);
      const safe=candidate.every((p,i)=>inPolygon(outer,...p)&&outer.every((q,j)=>
        edgeDistance(p,q,outer[(j+1)%outer.length])>=inset-1e-7&&
        edgeDistance(q,p,candidate[(i+1)%4])>=inset-1e-7&&
        !segmentIntersection(p,candidate[(i+1)%4],q,outer[(j+1)%outer.length])));
      if(safe){pan=candidate;break;}
    }
    pan ||= rectangle(.00001);
  }
  const rimWidth=Math.min(.045,span/40), glass=insetPorch(pan,rimWidth);
  const centre=roundPit(pit)?[...pit.at]:pan.reduce((s,p)=>s.map((n,k)=>n+p[k]/pan.length),[0,0]);
  const radius=Math.min(...glass.map((p,i)=>edgeDistance(centre,p,glass[(i+1)%glass.length])))*.92;
  const lineLength=roundPit(pit)?0:Math.max(0,Math.hypot(...glass[1].map((n,k)=>n-glass[0][k]))-.18);
  const burnerRadius=radius*.68, burnerLength=roundPit(pit)?Math.PI*2*burnerRadius:lineLength;
  return {...layout,centre,radius,slab,pan,glass,overhang,border,slabThickness:1.5/12,u,lineLength,burnerRadius,burnerLength,
    tongues:Math.max(3,Math.min(64,Math.round(burnerLength*3.5)))};
}

function tableStone(group, outer, base, height, plain, pit) {
  const rng=seeded({...pit,id:String(pit.id||JSON.stringify(outer))+':stone'}), parts=[];
  const courses=Math.max(2,Math.round(height/.23)), course=height/courses;
  for(let row=0;row<courses;row++)outer.forEach((a,i)=>{
    const b=outer[(i+1)%outer.length], dx=b[0]-a[0],dy=b[1]-a[1],length=Math.hypot(dx,dy), nx=dy/length,nz=dx/length;
    for(let at=-(row%2)*.35;at<length;){
      const end=Math.min(length,at+.4+rng()*.6),start=Math.max(0,at);at=end;
      if(end-start<.025)continue;
      const depth=.025+rng()*.015;
      const g=new THREE.BoxGeometry(end-start-.012,course-.012,depth).rotateY(Math.atan2(dy,dx))
        .translate(a[0]+dx*(start+end)/2/length+nx*depth/2,base+course*(row+.5),-a[1]-dy*(start+end)/2/length+nz*depth/2);
      const shade=.32+rng()*.28, colors=[];
      for(let j=0;j<g.attributes.position.count;j++)colors.push(shade,shade*1.01,shade*.99);
      g.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));parts.push(g);
    }
  });
  return addMesh(group,joined(parts),plain('fire table stone','#ffffff',{vertexColors:true,roughness:.9}));
}

function tableVents(group,pit,outer,base,height,plain) {
  const vents=[], longest=Math.max(...outer.map((p,i)=>Math.hypot(...outer[(i+1)%outer.length].map((n,k)=>n-p[k]))));
  const edges=roundPit(pit)?[0,6,12,18]:outer.map((_,i)=>i);
  for(const i of edges){
    const a=outer[i],b=outer[(i+1)%outer.length],dx=b[0]-a[0],dy=b[1]-a[1],length=Math.hypot(dx,dy),nx=dy/length,nz=dx/length;
    for(const t of !roundPit(pit)&&length>=longest*.8?[1/3,2/3]:[.5]){
      const g=new THREE.PlaneGeometry(Math.min(.25,length*.8),Math.min(1/6,height*.25)).rotateY(Math.atan2(nx,nz))
        .translate(a[0]+dx*t+nx*.042,base+Math.min(.45,height*.4),-a[1]-dy*t+nz*.042);
      vents.push(addMesh(group,g,plain('fire table vent','#111316',{roughness:1})));
    }
  }
  return vents;
}

export function gasFlameLayout(table,pit) {
  const rng=seeded({...pit,id:String(pit.id||JSON.stringify(table.outer))+':flames'}), profiles=[];
  const maxWidth=Math.min(5/12,table.radius*.8,table.lineLength?table.lineLength*.8:table.burnerRadius*.9);
  for(let i=0;i<table.tongues;i++){
    const t=(i+.5+(rng()-.5)*.60)/table.tongues, across=(rng()-.5)*Math.min(.25,table.radius*.25);
    const width=Math.min(maxWidth,1.5/12+rng()*3.5/12),height=(5.5+rng()*3.5)/12,phase=rng()*Math.PI*2;
    const along=table.lineLength?Math.max(-table.lineLength/2+width/2,Math.min(table.lineLength/2-width/2,(t-.5)*table.lineLength)):t*Math.PI*2;
    const at=table.lineLength?[table.u[0]*along-table.u[1]*across,table.u[1]*along+table.u[0]*across]
      :[Math.cos(along)*(table.burnerRadius+across),Math.sin(along)*(table.burnerRadius+across)];
    profiles.push({at,width,height,phase,along,across});
  }
  return profiles;
}

function gasFlameGeometry(table,pit) {
  const parts=[], profiles=gasFlameLayout(table,pit);
  const data=(g,phase,kind,height)=>{
    const values=[];for(let i=0;i<g.attributes.position.count;i++)values.push(phase,kind,height);
    g.setAttribute('fireData',new THREE.Float32BufferAttribute(values,3));return g;
  };
  for(const p of profiles)for(const cross of [0,Math.PI/2]){
    const g=new THREE.PlaneGeometry(p.width,p.height,1,8).translate(0,p.height/2,0)
      .rotateY(p.phase*.13+cross).translate(p.at[0],0,-p.at[1]);
    parts.push(data(g,p.phase,0,p.height));
  }
  // Continuous soft glow at the burner, not a row of bright rigid stems.
  if(table.lineLength){
    const angle=Math.atan2(table.u[1],table.u[0]);
    parts.push(data(new THREE.PlaneGeometry(table.lineLength,.13).translate(0,.065,0).rotateY(angle),0,1,0));
    parts.push(data(new THREE.PlaneGeometry(table.lineLength,.35).rotateX(-Math.PI/2).rotateY(angle).translate(0,.005,0),0,2,0));
  }else{
    parts.push(data(new THREE.CylinderGeometry(table.burnerRadius,table.burnerRadius,.13,64,1,true).translate(0,.065,0),0,1,0));
    const inner=Math.max(.001,table.burnerRadius-.175),outer=table.burnerRadius+.175;
    const ring=new THREE.RingGeometry(inner,outer,64).rotateX(-Math.PI/2).translate(0,.005,0),uv=ring.attributes.uv,p=ring.attributes.position;
    for(let i=0;i<p.count;i++)uv.setXY(i,(Math.atan2(-p.getZ(i),p.getX(i))/Math.PI/2+1)%1,(Math.hypot(p.getX(i),p.getZ(i))-inner)/(outer-inner));
    parts.push(data(ring,0,2,0));
  }
  return joined(parts);
}

export function buildFirePit(group, pit, base, { mat, plain, id, tier = 'high' }) {
  const options=firePitOptions(pit), gas=options.fuel==='gas', table=gas?gasTableLayout(pit):null;
  const {outer,centre,radius}=table||firePitLayout(pit), inner=table?.glass||firePitRings(pit).inner, top=base+options.height;
  const finishedTop=top+(options.top==='none'?0:gas?table.slabThickness:.16), panFloor=finishedTop-2/12;
  const bodyGeometry=gas?joined([polygon(outer,base,panFloor),polygon(outer,panFloor,top,[table.pan])])
    :polygon(outer,base,top,inner.length?[inner]:[]);
  const slots=pit.materials||{};
  const body=addMesh(group,bodyGeometry,mat(porchFoundationRole(options.body),slots.body));
  const result={body, logs:[], chips:[], flame:null, cap:null, pan:null};
  if(gas){
    result.table=table;
    // A chosen body material shows itself; the coursed veneer is the default stone look.
    if(options.body==='stone'&&!slots.body)result.veneer=tableStone(group,outer,base,options.height,plain,pit);
    result.vents=tableVents(group,pit,outer,base,options.height,plain);
  }
  if (options.top !== 'none' && inner.length) {
    const lip=Math.min(.08,radius/8);
    result.cap=addMesh(group,gas?polygon(table.slab,top,finishedTop,[table.pan]):polygon(insetPorch(outer,-lip),top,top+.16,[insetPorch(inner,lip)]),mat(options.top==='granite'?'granite':'patio_concrete',slots.top));
  }
  if (!inner.length) return result;
  const bed=gas?finishedTop-.075:base+.15;
  const metal=gas?plain('fire burner pan','#a2a7ad',{metalness:.85,roughness:.22}):null;
  result.pan=addMesh(group,polygon(inner,gas?panFloor:base+.05,gas?panFloor+.01:bed),gas?metal:mat('counter'));
  if(gas){
    result.panWalls=addMesh(group,polygon(table.pan,panFloor,finishedTop,[inner]),metal);
    result.rim=addMesh(group,polygon(table.pan,finishedTop-.025,finishedTop+.004,[inner]),metal);
  }
  if (!options.detailed || radius <= .005) return result;
  const rng=seeded(pit), [x,y]=centre;
  if (gas) {
    const color={amber:'#a36a32',blue:'#1d3a50',clear:'#283e52'}[options.glass];
    const unlit={emissive:'#000000',emissiveIntensity:0};
    const material=plain('fire glass '+options.glass,color,{...unlit,roughness:.10,metalness:.35});
    const backing=plain('fire glass backing '+options.glass,new THREE.Color(color).multiplyScalar(.35),{...unlit,roughness:.85});
    result.glassBed=addMesh(group,polygon(inner,bed+.005,bed+.025),backing);
    // A close, jittered chip layer replaces sparse random shards. One instanced
    // draw, at most 4096 chips, with no transmission or self-lit backing plate.
    const lo=[0,1].map(k=>Math.min(...inner.map(p=>p[k]))),hi=[0,1].map(k=>Math.max(...inner.map(p=>p[k])));
    const spacing=Math.max(Math.min(.055,radius/8),Math.sqrt((hi[0]-lo[0])*(hi[1]-lo[1])/4096));
    const size=Math.min(spacing*.92,radius/8), placements=[];
    const contained=p=>inPolygon(inner,...p)&&inner.every((a,i)=>{
      const b=inner[(i+1)%inner.length],dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));
      return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)>size*1.25;
    });
    for(let row=0,v=lo[1]+spacing/2;v<hi[1];row++,v+=spacing)for(let u=lo[0]+spacing*(row%2?1:.5);u<hi[0];u+=spacing) {
      const p=[u+(rng()-.5)*spacing*.14,v+(rng()-.5)*spacing*.14];
      if(contained(p)&&placements.length<4096)placements.push(p);
    }
    if(!placements.length)placements.push(centre);
    const chips=new THREE.InstancedMesh(new THREE.OctahedronGeometry(size),material,placements.length), dummy=new THREE.Object3D();
    for(const [i,p] of placements.entries()) {
      dummy.position.set(p[0],bed+.025+size*.25,-p[1]); dummy.rotation.set(0,rng()*Math.PI*2,0);dummy.scale.set(.9+rng()*.35,.45+rng()*.2,.9+rng()*.35);
      dummy.updateMatrix();chips.setMatrixAt(i,dummy.matrix);result.chips.push([...p]);
    }
    chips.receiveShadow=true; group.add(chips);result.glass=chips;
    const burner=table.lineLength?new THREE.CylinderGeometry(.02,.02,table.lineLength,6).rotateZ(Math.PI/2).rotateY(Math.atan2(table.u[1],table.u[0]))
      :new THREE.TorusGeometry(table.burnerRadius,Math.min(.025,radius*.04),5,64).rotateX(Math.PI/2);
    result.burner=addMesh(group,burner.translate(x,bed+.07,-y),plain('fire burner ring','#55565a',{metalness:.8,roughness:.35}));
  } else {
    addMesh(group,polygon(inner,bed,bed+.025),plain('fire ash','#423e39'));
    const bark=plain('fire logs','#493023'), ends=plain('fire log ends','#956541');
    const barkData=emberSlot(bark,pit.entity,false),endsData=emberSlot(ends,pit.entity,false);
    for(let i=0;i<4;i++) {
      const angle=rng()*Math.PI, length=radius*(1.25+rng()*.3), r=Math.min(.14,radius*.12), shift=(i%2?1:-1)*radius*.16;
      const at=[x+Math.sin(angle)*shift,y+Math.cos(angle)*shift], h=bed+r+i*r*.55;
      // Bark and end grain batch independently across all wood pits.
      addMesh(group,barkData(new THREE.CylinderGeometry(r,r,length,8,1,true).rotateZ(Math.PI/2).rotateY(angle).translate(at[0],h,-at[1])),bark);
      for(const sign of [-1,1]) addMesh(group,endsData(new THREE.CircleGeometry(r,8).rotateY(sign*Math.PI/2+angle).translate(at[0]+sign*Math.cos(angle)*length/2,h,-at[1]-sign*Math.sin(angle)*length/2)),ends);
      result.logs.push({at,height:h,radius:r,length,angle});
    }
    const ember=plain('fire embers','#8c3016',{emissive:'#ff4a12',emissiveIntensity:0});
    const emberData=emberSlot(ember,pit.entity),parts=[];
    for(let i=0;i<12;i++){
      const a=rng()*Math.PI*2,d=Math.sqrt(rng())*radius*.8;
      parts.push(emberData(new THREE.OctahedronGeometry(Math.min(.07,radius*.06))
        .translate(x+Math.cos(a)*d,bed+.04,-y+Math.sin(a)*d),firePhase(`${id}:ember:${i}`)));
    }
    const geometry=joined(parts);geometry.userData.bakeExcluded=true;
    result.embers=addMesh(group,geometry,ember);
  }
  if (pit.entity) {
    const key='fire flame:'+id+':'+pit.entity+':'+options.fuel;
    // plain() is a cache too; shader materials use the same yard-owned map.
    const material=plain(key,'#ff9a3c',{fireShader:true});
    // Local yard feet, transformed by the live layer just like the geometry.
    material.userData.objectLight={id,entity:pit.entity,on:false,color:'#ff9a3c',fire:true,intensityScale:.5,fireLightAt:[x,finishedTop+4,-y]};
    material.uniforms.gas.value=gas?1:0;
    material.uniforms.firePhase.value=firePhase(id);
    if(gas)material.uniforms.tongues.value=table.tongues;
    const height=Math.min(3.0,radius*2.4);
    const geometry=gas?gasFlameGeometry(table,pit):new THREE.PlaneGeometry(radius*1.5,height).translate(0,height/2,0);
    const flame=new THREE.Mesh(geometry,material);
    flame.position.set(x,bed+(gas ? .09 : Math.min(.5,radius*.5)),-y);
    flame.visible=false;flame.userData.fireFlame=true;flame.geometry.userData.bakeExcluded=true;
    group.add(flame); result.flame=flame;
    // Kind -1 identifies wood cards; kind 0 is an effect or gas tongue.
    if(!gas){
      const card=(g,phase)=>{const data=[];for(let i=0;i<g.attributes.position.count;i++)data.push(phase,-1,height);
        g.setAttribute('fireData',new THREE.Float32BufferAttribute(data,3));return g;};
      card(geometry,0);
      const cross=flame.clone();cross.geometry=card(geometry.clone(),2.39996);cross.rotation.y=Math.PI/2;group.add(cross);
      if(tier!=='low'){
        // One yard-owned shader, one independently switched mesh per wood pit.
        let smokeMaterial=smokeMaterials.get(plain);
        if(!smokeMaterial){smokeMaterial=fireSmokeMaterial();smokeMaterials.set(plain,smokeMaterial);}
        const cards=[],width=radius*1.5,phase=firePhase(`${id}:smoke`)/(Math.PI*2);
        for(let i=0;i<5;i++){
          const fraction=i/5,g=new THREE.PlaneGeometry(1,1),corners=[],puffs=[],heights=[];
          for(let j=0;j<g.attributes.position.count;j++){
            corners.push(g.attributes.position.getX(j)*2,g.attributes.position.getY(j)*2);
            puffs.push(fraction,(i-2)*.06,(phase+fraction)%1,width);heights.push(height);
            g.attributes.position.setXYZ(j,0,height*(.7+1.8*fraction),0);
          }
          g.setAttribute('smokeCorner',new THREE.Float32BufferAttribute(corners,2));
          g.setAttribute('smokePuff',new THREE.Float32BufferAttribute(puffs,4));
          g.setAttribute('smokeHeight',new THREE.Float32BufferAttribute(heights,1));cards.push(g);
        }
        const smoke=new THREE.Mesh(joined(cards),smokeMaterial);
        smoke.position.copy(flame.position);smoke.visible=false;smoke.renderOrder=flame.renderOrder+1;
        smoke.userData.fireSmoke=true;smoke.userData.entity=pit.entity;smoke.geometry.userData.bakeExcluded=true;
        // Full .7..2.5-height plume, plus the widest puff, offsets and drift.
        smoke.geometry.boundingSphere=new THREE.Sphere(new THREE.Vector3(0,height*1.6,0),
          Math.hypot(height*.9,width*1.02+height*Math.hypot(.12,.08)));
        group.add(smoke);result.smoke=smoke;
      }
    }
  }
  return result;
}

export function fireFlameMaterial() {
  const material=new THREE.ShaderMaterial({transparent:true,depthWrite:false,side:THREE.DoubleSide,forceSinglePass:true,
    defaultAttributeValues:{color:[1,1,1],uv:[0,0],uv1:[0,0],fireData:[0,0,0],effectAnchor:[0,0,0],stripCenter:[0]},
    blending:THREE.AdditiveBlending,toneMapped:false,
    uniforms:{time:{value:0},gas:{value:0},tongues:{value:24},firePhase:{value:0},
      height:{value:1},width:{value:1},opacity:{value:1},fireNight:{value:0}},
    vertexShader:`uniform float time,gas,height,width; attribute vec3 fireData,effectAnchor; attribute float stripCenter;
      varying vec2 vUv; varying vec3 vFire,vSupport; varying float vFacing;
      void main(){
        vUv=uv;vFire=fireData;vec3 p=position;
        if(gas>.5&&fireData.y<.5){
          float phase=fireData.x;
          float pulse=.94+.10*sin(time*2.3+phase)+.05*sin(time*4.7-phase);
          float lick=(4./12.)*pow(max(0.,sin(time*.65+phase)),32.);
          p.y=vUv.y*min(14./12.,fireData.z*pulse+lick);
          p.x+=.055*sin(time*.8+phase+vUv.y*4.)*vUv.y*vUv.y;
          p.z+=.035*cos(time*.7+phase+vUv.y*3.)*vUv.y*vUv.y;
        }
        if(gas<.5&&fireData.y>-.5&&fireData.y<.5){
          float h=fract(sin(fireData.x*127.1+31.7)*43758.5453);
          p.y=effectAnchor.y+(p.y-effectAnchor.y)*(.7+.5*h)*(1.+.15*sin(time*1.7+fireData.x));
          vFire.z=stripCenter+(fireData.z-stripCenter)*width;
        }
        p.y-=effectAnchor.y*(1.-1./max(height,.00001));
        p.xz=effectAnchor.xz+(p.xz-effectAnchor.xz)*width;
        vSupport=p;
        vec4 view=modelViewMatrix*vec4(p,1.);
        float face=abs(dot(normalize(normalMatrix*normal),normalize(-view.xyz)));
        vFacing=face*face*smoothstep(.08,.28,face);
        gl_Position=projectionMatrix*view;
      }`,
    fragmentShader:`
      const vec2 NOISE_SCALE=vec2(3.2,3.8);
      const float SCROLL_SPEED=1.4, SCROLL_ACCEL=.12, WARP_STRENGTH=.65, SWAY=.075;
      const float RAMP_ORANGE=.35, RAMP_YELLOW=.72, RAMP_WHITE=.94;
      const vec3 RAMP_RED=vec3(.65,.018,.002), RAMP_BODY=vec3(1.,.22,.012);
      const vec3 RAMP_HOT=vec3(1.,.65,.12), RAMP_CORE=vec3(1.,.93,.7);
      const float CORE_PEAK=3.8, CORE_DAY=1.05, BODY_BRIGHTNESS=.85;
      const float DETACH_THRESHOLD=.53, EMBER_BRIGHTNESS=.42, EMBER_HEIGHT=.08;
      const float WOOD_BODY=1.25, WOOD_ALPHA_FLOOR=.9, WOOD_TONGUES=4.;
      const vec2 WOOD_SPLIT_Y=vec2(.45,.55), STRIP_CORE_Y=vec2(.08,.22);
      const float WOOD_CORE_HEIGHT=.45, STRIP_END_FADE=.05;
      uniform float time,gas,opacity,firePhase,fireNight;
      varying vec2 vUv; varying vec3 vFire,vSupport; varying float vFacing;
      ${FIRE_FLICKER_GLSL}
      float hash21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
      float noise21(vec2 p){
        vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
        return mix(mix(hash21(i),hash21(i+vec2(1,0)),f.x),mix(hash21(i+vec2(0,1)),hash21(i+vec2(1,1)),f.x),f.y);
      }
      vec3 blackbody(float t){
        vec3 c=mix(RAMP_RED,RAMP_BODY,smoothstep(0.,RAMP_ORANGE,t));
        c=mix(c,RAMP_HOT,smoothstep(RAMP_ORANGE,RAMP_YELLOW,t));
        return mix(c,RAMP_CORE,smoothstep(RAMP_YELLOW,RAMP_WHITE,t));
      }
      void main(){
        float y=vUv.y,x=vUv.x-.5,phase=vFire.x;
        bool wood=gas<.5&&vFire.y<-.5;
        float pulse=fireFlicker(time,firePhase);
        if(vFire.y>.5){
          float mask=vFire.y>2.5?pow(max(0.,1.-y/EMBER_HEIGHT),1.5):
            (vFire.y>1.5?1.-smoothstep(.15,.5,abs(y-.5)):exp(-y*4.));
          mask*=smoothstep(0.,.04,vUv.x)*(1.-smoothstep(.96,1.,vUv.x));
          float breath=vFire.y>2.5?fireFlicker(time*.15,firePhase):pulse;
          vec3 color=vFire.y>2.5?vec3(1.,.12,.012):vec3(1.,.35,.07);
          float brightness=vFire.y>2.5?EMBER_BRIGHTNESS:.18;
          gl_FragColor=vec4(color,mask*brightness*breath*opacity);return;
        }
        // Three value-noise octaves: the first warps the domain of the next two.
        vec2 q=vec2(x,y/(1.+SCROLL_ACCEL*y)-time*SCROLL_SPEED)*NOISE_SCALE+vec2(phase*7.,0.);
        float warp=noise21(q*.65+vec2(0.,phase));
        float n=.67*noise21(q+WARP_STRENGTH*vec2(warp,-warp))+.33*noise21(q*2.03+warp);
        x+=SWAY*sin(time*.7+phase+y*3.)*y+(n-.5)*.30*y;
        float width=mix(.48*pow(max(0.,1.-y),.7),mix(.48,.38,y),float(wood));
        float body=1.-smoothstep(width*.3,width+.015,abs(x));
        float detach=smoothstep(DETACH_THRESHOLD-.08,DETACH_THRESHOLD+.08,n);
        float mask=body*mix(1.,detach,smoothstep(.35,.8,y))*(1.-smoothstep(.82,1.,y));
        if(wood){
          float lobes=.5+.5*sin((vUv.x*WOOD_TONGUES+(warp-.5)*.6)*6.283185);
          float peak=.55+.40*pow(lobes,.7)*(.65+.35*n);
          mask=body*mix(1.,1.-smoothstep(peak-.08,peak,y),smoothstep(WOOD_SPLIT_Y.x,WOOD_SPLIT_Y.y,y));
          mask=min(1.,mask*WOOD_BODY*mix(WOOD_ALPHA_FLOOR,.55,smoothstep(WOOD_SPLIT_Y.x,.75,y)));
        }
        mask*=(wood?1.:smoothstep(.0,.025,y))*vFacing;
        float temp=clamp(1.-y*.9-abs(x)*1.2+(n-.5)*.35,0.,1.);
        if(gas<.5&&!wood)temp=min(temp,mix(.68,RAMP_YELLOW,smoothstep(0.,.05,y)));
        float core=0.;
        if(gas>.5)core=(1.-smoothstep(.10,.27,y))*(1.-smoothstep(.025,.13,abs(x)));
        else if(wood){
          core=smoothstep(.08,.16,y)*pow(max(0.,1.-y/WOOD_CORE_HEIGHT),2.)*(1.-smoothstep(.08,.32,abs(x)))*smoothstep(.58,.74,n);
          temp=clamp(.68-y*.4+(n-.5)*.2+core*.4,.1,1.);
          temp=min(temp,mix(RAMP_YELLOW,1.,smoothstep(.1,.2,y)));
        }else{
          float band=smoothstep(0.,.05,y)*smoothstep(0.,STRIP_CORE_Y.x,y)*(1.-smoothstep(STRIP_CORE_Y.x,STRIP_CORE_Y.y,y));
          band*=smoothstep(0.,STRIP_END_FADE,vFire.z)*(1.-smoothstep(1.-STRIP_END_FADE,1.,vFire.z));
          band*=smoothstep(.5,.72,noise21(vec2(vFire.z*18.,time*.18)));
          core=band*.5*smoothstep(.48,.67,noise21(vSupport.xz*.75+vec2(0.,time*.3)));
        }
        vec3 baseColor=blackbody(temp);
        if(gas<.5)baseColor=mix(baseColor,mix(RAMP_HOT,RAMP_CORE,wood?core:0.),core);
        vec3 color=baseColor*mix(BODY_BRIGHTNESS,mix(CORE_DAY,CORE_PEAK,fireNight),core);
        if(gas>.5)color=mix(vec3(.10,.24,.8),color,smoothstep(.008,.055,y));
        gl_FragColor=vec4(color,mask*pulse*opacity);
      }`});
  // Sky look exposure is 1 by day and 1.2 at night. Update at draw time so
  // pits and effect fixtures share the response without another frame driver.
  material.onBeforeRender=renderer=>{
    const exposure=renderer.toneMappingExposure??1;
    material.uniforms.fireNight.value=THREE.MathUtils.smoothstep(exposure,1.02,1.2);
  };
  return material;
}

// Scope sharing to the yard's plain-material cache. Scene disposal owns the
// material; a rebuilt yard gets a fresh one rather than a disposed singleton.
const smokeMaterials=new WeakMap();
export function fireSmokeMaterial(){
  const material=new THREE.ShaderMaterial({transparent:true,depthWrite:false,side:THREE.DoubleSide,forceSinglePass:true,
    blending:THREE.NormalBlending,
    uniforms:{time:{value:0},fireNight:{value:0},smokeDark:{value:new THREE.Color('#7d736a')},
      smokeLight:{value:new THREE.Color('#a39a90')},smokeFire:{value:new THREE.Color('#c0703a')}},
    vertexShader:`uniform float time; attribute vec2 smokeCorner; attribute vec4 smokePuff; attribute float smokeHeight;
      varying vec2 vCorner; varying float vPhase,vHeight;
      void main(){
        float h=fract(smokePuff.z+time*(.35/1.8));
        float size=smokePuff.w*mix(.6,1.8,h);
        vCorner=smokeCorner;vPhase=smokePuff.z;vHeight=h;
        vec3 p=position;
        p.x+=smokePuff.y*smokePuff.w+smokeHeight*.12*sin(time*.18+smokePuff.z+h*2.)*h;
        p.z+=smokeHeight*.08*cos(time*.15+smokePuff.z+h*1.5)*h;
        p.y+=smokeHeight*1.8*(h-smokePuff.x);
        // Keep even the expanded corners inside the plume. The life fade hides
        // the slight flattening as a puff reaches either end and recycles.
        p.y=clamp(p.y+smokeCorner.y*size*.5,.7*smokeHeight,2.5*smokeHeight);
        vec4 world=modelMatrix*vec4(p,1.);
        float dx=cameraPosition.x-world.x,dz=cameraPosition.z-world.z;
        vec2 right=vec2(dz,-dx);
        if(dot(right,right)<.000001)right=vec2(viewMatrix[0][0],viewMatrix[2][0]);
        right=normalize(right);
        float worldScale=length(modelMatrix[0].xyz);
        world.x+=right.x*smokeCorner.x*size*.5*worldScale;
        world.z+=right.y*smokeCorner.x*size*.5*worldScale;
        gl_Position=projectionMatrix*viewMatrix*world;
      }`,
    fragmentShader:`uniform float time,fireNight; uniform vec3 smokeDark,smokeLight,smokeFire;
      varying vec2 vCorner; varying float vPhase,vHeight;
      float hash21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
      float noise21(vec2 p){
        vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
        return mix(mix(hash21(i),hash21(i+vec2(1,0)),f.x),mix(hash21(i+vec2(0,1)),hash21(i+vec2(1,1)),f.x),f.y);
      }
      void main(){
        vec2 q=vCorner*1.5+vec2(vPhase,time*.08);
        float n=.7*noise21(q)+.3*noise21(q*1.73+vPhase);
        float edge=1.-smoothstep(.3,1.,length(vCorner));
        float fade=smoothstep(0.,.15,vHeight)*(1.-smoothstep(.5,1.,vHeight));
        float alpha=.22*edge*fade*smoothstep(.2,.75,n);
        vec3 color=mix(smokeDark,smokeLight,n);
        color=mix(color,smokeFire,fireNight*(1.-smoothstep(.4,.6,vHeight))*.75);
        gl_FragColor=vec4(color,alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`});
  material.onBeforeRender=renderer=>{material.uniforms.fireNight.value=THREE.MathUtils.smoothstep(renderer.toneMappingExposure??1,1.02,1.2);};
  return material;
}
