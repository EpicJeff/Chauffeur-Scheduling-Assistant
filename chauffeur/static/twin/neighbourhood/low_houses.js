import * as THREE from 'three';
import {fitScale} from './placement.js';
import {stretchValue} from './templates.js';
import {houseGround, litWindows, slotColour} from './houses.js';
import {exactTint, pickedColour, pickedSlot, resolveHouseParts} from './houses.js';
import {lightKey} from './light.js';

const FT=.3048;
// All numeric storage is counted before allocation. Each yield plans or copies
// at most one slot of one house. No expanded triangle soup or source GPU buffers.
export function* lowHouseSteps({selected,records,height,centre=[0,0],lightFiles,
  colourFor=()=>null,picksFor=()=>null,litMaterial,distance=f=>Math.hypot(...f.position),
  plainTriangles=0,shellCosts=new Map(),otherTriangles=0,maxTriangles=40000}) {
  const byType=new Map(selected.types.map(t=>[t.id,t])),byId=new Map(records.map(r=>[r.id,r]));
  const entries=Object.entries(selected.assign).sort(([a,f],[b,g])=>distance(f)-distance(g)||a.localeCompare(b));
  const rows=new Array(entries.length),ids=new Array(entries.length),counts=[{vertices:0,indices:0},{vertices:0,indices:0}],meshes=new Array(2);
  let houseCount=0,meshCount=0;
  const birdRidges=[];
  const paintRanges=new Map(),attributes=[];
  const rgbFor=(row,slot)=>{
    const pick=pickedColour(slot,row.resolver,picksFor(row.id));
    return (pick?exactTint(pick):slotColour(pickedSlot(slot,row.resolver,picksFor(row.id)),row.fit.palette,row.id,row.type.accentJitter,colourFor)).map(v=>Math.round(Math.max(0,Math.min(1,v))*255));
  };
  let triangles=0,replaced=0,frontier=false,budgetLots=0,complete=false,solidMaterial=null;
  const dispose=()=>{for(let i=0;i<meshCount;i++){meshes[i].removeFromParent();meshes[i].geometry.dispose();}solidMaterial?.dispose();};
  try {
    for(const [id,fit] of entries) {
      const type=byType.get(fit.type),house=lightFiles.get(lightKey(type.spec.template,type.template?.rev))?.house;
      if(!house){yield;continue;}
      const cost=house.meshes.reduce((n,m)=>n+m.index.length/3,0),shell=shellCosts.get(id)||0;
      if(frontier||triangles+cost>maxTriangles||otherTriangles+plainTriangles-replaced-shell+triangles+cost>80000){frontier=true;budgetLots++;yield;continue;}
      const row={id,fit,type,resolver:resolveHouseParts(house.meshes),parts:new Array(house.meshes.length*2),ground:houseGround(byId.get(id),height)};
      triangles+=cost;replaced+=shell;ids[houseCount]=id;rows[houseCount++]=row;let partCount=0;
      for(const source of house.meshes) {
        const glass=source.slot.slot==='glass',windows=glass?[...new Set(source.ranges.map(r=>r.openingId).filter(Boolean))].slice(0,127):[];
        const lit=litWindows(id,windows),passes=new Uint8Array(source.index.length/3);
        if(glass)for(const r of source.ranges)if(lit.has(r.openingId))passes.fill(1,r.start/3,(r.start+r.count)/3);
        for(const pass of [0,1]) {
          if(pass&&!glass)continue;
          const remap=new Int32Array(source.position.length/3).fill(-1);let vertices=0,indices=0;
          for(let i=0;i<source.index.length;i+=3)if(passes[i/3]===pass){
            indices+=3;for(let k=0;k<3;k++){const v=source.index[i+k];if(remap[v]===-1)remap[v]=vertices++;}
          }
          if(indices){row.parts[partCount++]={source,pass,passes,remap,vertices,indices};counts[pass].vertices+=vertices;counts[pass].indices+=indices;}
        }
        yield;
      }
      row.parts.length=partCount;
    }
    rows.length=ids.length=houseCount;
    const buffers=new Array(2);
    for(const [pass,c] of counts.entries()){buffers[pass]={position:new Float32Array(c.vertices*3),normal:new Int8Array(c.vertices*3),color:new Uint8Array(c.vertices*3),index:new (c.vertices>65535?Uint32Array:Uint16Array)(c.indices),v:0,i:0,box:new THREE.Box3()};yield;}
    const point=new THREE.Vector3(),normal=new THREE.Vector3();
    for(const row of rows){
      const {fit,type,id}=row,stretch=type.template.elastic??type.template.stretch??type.template,delta=type.spec.delta;
      if(type.template.fixed_axes?.some(k=>delta[k==='x'?0:1]!==0))throw Error('Nonzero fixed axis delta');
      const matrix=new THREE.Matrix4().compose(new THREE.Vector3(fit.position[0]-centre[0],row.ground,-fit.position[1]+centre[1]),
        new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),fit.rotation),new THREE.Vector3(...fitScale(fit).map((v,k)=>v/FT*(k===0&&fit.mirror?-1:1))));
      const normalMatrix=new THREE.Matrix3().getNormalMatrix(matrix);
      for(const part of row.parts){
        const {source,pass,passes,remap}=part,b=buffers[pass],rgb=rgbFor(row,source.slot);
        if(!paintRanges.has(id))paintRanges.set(id,[]);
        paintRanges.get(id).push({house:id,slot:source.slot,first:b.v,count:part.vertices,start:b.i,indexCount:part.indices,pass,row});
        for(let i=0;i<remap.length;i++)if(remap[i]>=0){
          const at=(b.v+remap[i])*3,j=i*3;
          point.set(stretchValue(source.position[j]/FT,stretch?.x,delta[0])*FT,source.position[j+1],-stretchValue(-source.position[j+2]/FT,stretch?.y,delta[1])*FT).applyMatrix4(matrix);
          normal.fromArray(source.normal,j).applyMatrix3(normalMatrix).normalize();
          b.position.set([point.x,point.y,point.z],at);b.normal.set([normal.x,normal.y,normal.z].map(v=>Math.round(v*127)),at);b.color.set(rgb,at);b.box.expandByPoint(point);
        }
        const indexFirst=b.i;
        for(let i=0;i<source.index.length;i+=3)if(passes[i/3]===pass){
          b.index[b.i++]=b.v+remap[source.index[i]];
          b.index[b.i++]=b.v+remap[source.index[i+(fit.mirror?2:1)]];
          b.index[b.i++]=b.v+remap[source.index[i+(fit.mirror?1:2)]];
        }
        if(source.slot.slot==='roof'){
          birdRidges.push({first:b.v,count:part.vertices,indexFirst,indexCount:b.i-indexFirst,matrix:new THREE.Matrix4().makeTranslation(centre[0],0,-centre[1]),house:id});
        }
        b.v+=part.vertices;yield;
      }
    }
    for(const [pass,b] of buffers.entries()){
      if(!b.i)continue;
      const g=new THREE.BufferGeometry();
      g.setAttribute('position',new THREE.BufferAttribute(b.position,3));g.setAttribute('normal',new THREE.BufferAttribute(b.normal,3,true));g.setAttribute('color',new THREE.BufferAttribute(b.color,3,true));g.setIndex(new THREE.BufferAttribute(b.index,1));
      attributes[pass]=g.attributes.color;
      g.boundingBox=b.box;g.boundingSphere=b.box.getBoundingSphere(new THREE.Sphere());
      if(!pass)solidMaterial=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.9,metalness:0});
      const mesh=new THREE.Mesh(g,pass?litMaterial:solidMaterial);mesh.name='neighbourhood-house-low-'+(pass?'lit':'solid');mesh.position.set(centre[0],0,-centre[1]);
      mesh.userData.lowHouseOwned=true;
      mesh.userData.houseRanges=[...paintRanges.values()].flat().filter(r=>r.pass===pass).map(r=>({house:r.house,first:r.first,vertices:r.count,start:r.start,count:r.indexCount}));
      if(!pass)mesh.userData.birdRidges=birdRidges;meshes[meshCount++]=mesh;yield;
    }
    meshes.length=meshCount;
    let disposed=false;complete=true;
    return {meshes,ids,stats:{houseTriangles:triangles,lowHouseTriangles:triangles,budget_lots:budgetLots,bufferBytes:buffers.reduce((n,b)=>n+b.position.byteLength+b.normal.byteLength+b.color.byteLength+b.index.byteLength,0)},
      repaint(id){if(disposed)return;for(const {slot,first,count,pass,row} of paintRanges.get(id)||[]){const a=attributes[pass],rgb=rgbFor(row,slot);for(let v=first;v<first+count;v++)a.array.set(rgb,v*3);a.addUpdateRange(first*3,count*3);a.needsUpdate=true;}},
      dispose(){if(disposed)return;disposed=true;paintRanges.clear();attributes.length=0;dispose();}};
  } finally {if(!complete)dispose();}
}
