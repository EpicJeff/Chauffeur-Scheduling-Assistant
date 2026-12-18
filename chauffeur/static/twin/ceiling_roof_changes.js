import * as THREE from '../vendor/three-r187/three.module.js';
import { sectionFaces, roofTrianglePieces } from './twin_roof.js';
import { isSupported } from './roof_supports.js';
import { flatCeilingOn, roomCeilingZ, roofLowersCeiling } from './ceiling_slots.js';

// Feature stamp only where the old perpendicular-thickness bevel (or a room
// ceiling override previously ignored by the generator) changes receivers.
// Test actual face/room intersections, not roof level labels or bounding boxes.
export function flatCeilingRoofChanges(building) {
  return (building.rooms||[]).some(room=>{
    const level=building.levels?.find(l=>l.id===room.level);
    if(!level || !flatCeilingOn(room) || room.kind==='porch' || ['ghost','proposal'].includes(room.state) || !(room.polygon?.length>=3))return false;
    if(room.ceiling!=null && room.ceiling!==level.ceiling)return true;
    const ceiling=roomCeilingZ(room,level);
    const cells=THREE.ShapeUtils.triangulateShape(room.polygon.map(p=>new THREE.Vector2(...p)),[]).map(t=>t.map(i=>room.polygon[i]));
    return (building.roof?.sections||[]).some(section=>{
      if(['ghost','proposal'].includes(section.state) || !section.rect || roofLowersCeiling(section,room,level))return false;
      return sectionFaces(section).some(face=>{
        // The +.02 margin is deliberately conservative: an unchanged house may rebake.
        const [a,b,c]=face.plane,depth=(isSupported(section)?section.thickness_ft??.25:.25)*Math.hypot(a,b,1)+.02;
        for(let i=1;i+1<face.polygon.length;i++){
          const tri=[face.polygon[0],face.polygon[i],face.polygon[i+1]];
          for(const cell of cells)for(const poly of roofTrianglePieces(tri,[cell],true))for(const [u,v] of poly){
            const p=tri[0].map((x,k)=>x+u*(tri[1][k]-x)+v*(tri[2][k]-x));
            if(a*p[0]+b*p[1]+c-depth<ceiling-1e-6)return true;
          }
        }
        return false;
      });
    });
  });
}
