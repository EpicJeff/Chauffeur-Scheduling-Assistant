// Count the built render meshes and their merged ownership ranges, never the
// element records. Shared material slots cost one draw across all their runs.
export function kitchenStats(root,{building=null,run=null,tier=null,visibleOnly=false}={}) {
  let triangles=0,draws=0;
  root?.[visibleOnly?'traverseVisible':'traverse'](o=>{
    if(!o.isMesh||o.layers.isEnabled(31)||!o.geometry?.attributes.position)return;
    // Library LODs are alternatives, even when counting hidden house levels.
    for(let p=o;p.parent;p=p.parent)if(p.parent.isLOD&&!p.visible)return;
    const ranges=o.userData.snapRanges||[{...o.userData,count:o.geometry.index?.count??o.geometry.attributes.position.count}];
    const kitchens=ranges.filter(r=>r.kind==='run');if(!kitchens.length)return;
    draws+=Array.isArray(o.material)?o.geometry.groups.length:1;
    for(const r of kitchens)if((!building||r.buildingId===building)&&(!run||r.pieceId===run))triangles+=r.count/3;
  });
  return {triangles,draws,tier};
}
