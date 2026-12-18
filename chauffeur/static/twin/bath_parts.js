// Bathroom parts in the shared run's wall-local feet and material batches.
const I=1/12,T=.75*I,EPS=1e-6;

export function buildBathParts({THREE,box,route,front,doors,fitted,cutCounter,faucet}, {p,f,high,counts,badUppers=new Set()}){
  const ct=p.counter_in*I,under=ct-1.5*I,d=p.depth_in*I,cd=d+I,ub=p.uppers.bottom_in*I;
  const oval=(slot,x,z,rx,rz,y0,y1,vessel=false)=>{
    // A closed bowl section, with the visible inner surface facing up.
    const profile=vessel?[[.65,0],[1,.95],[1,1],[.92,1],[.57,.12],[0,.12],[0,0]]
      :[[1,1],[.94,1],[.60,.10],[0,.06],[0,0],[.65,.04],[1,.96],[1,1]];
    const g=new THREE.LatheGeometry(profile.map(([r,y])=>new THREE.Vector2(r,(y1-y0)*y)),high?16:8);
    g.scale(rx,1,rz).translate(x,y0,z);route(g,slot);
  };
  const frame=(a,b,y0,y1,z,w,slot)=>{
    box(slot,a-w,a,y0-w,y1+w,0,z);box(slot,b,b+w,y0-w,y1+w,0,z);
    box(slot,a,b,y0-w,y0,0,z);box(slot,a,b,y1,y1+w,0,z);
  };
  for(const s of f.elements){
    const e=p.elements[s.index],a=s.lo_ft,b=s.hi_ft,w=b-a,x=(a+b)/2;
    const basinWidth=Math.min(17*I,w-3*I),cutRx=basinWidth/2,cutRz=cutRx*13/17;
    const rimRx=cutRx+.5*I,rimRz=cutRz+.5*I;
    if(w<EPS)continue;
    const floorTower=e.type==='tower'&&e.variant==='floor',tower=e.type==='tower';
    const bottom=tower?(floorTower?0:ct):e.variant==='floating'?12*I:p.style.toe_kick&&e.type!=='knee'?4*I:0;
    const top=tower?p.uppers.top_in*I:under;
    if(e.type==='filler')box('doors',a,b,bottom,under,d-T,d);
    else if(e.type==='knee')front(a,b,under-4*I,under,d,true);
    else{
      box('box',a,a+T,bottom,top,0,d-T);box('box',b-T,b,bottom,top,0,d-T);
      box('box',a+T,b-T,bottom,bottom+T,0,d-T);
      let caps=[[a+T,b-T,0,d-T]];
      if(e.type==='vanity')for(const bx of (e.sinks??1)===2?[a+w/4,a+3*w/4]:[x])
        caps=cutCounter(caps,bx-(high?rimRx:cutRx),bx+(high?rimRx:cutRx),d/2+I-(high?rimRz:cutRz),d/2+I+(high?rimRz:cutRz));
      for(const [l,r,z0,z1] of caps)box('box',l,r,top-T,top,z0,z1);
      box('box',a+T,b-T,bottom+T,top-T,0,T);
      if(bottom===4*I)box('box',a,b,0,bottom,0,d-3*I);
      if(e.variant==='open')box('box',a+T,b-T,8*I,8*I+T,T,d-T);
      else if(e.type==='drawers'||e.variant==='drawers')for(let j=0;j<3;j++)front(a,b,bottom+(top-bottom)*j/3,bottom+(top-bottom)*(j+1)/3,d,true);
      else doors(a,b,bottom,top,d,false,p.style.door,24);
    }
    const centers=(e.sinks??1)===2?[a+w/4,a+3*w/4]:[x],basinZ=d/2+I;
    if(!floorTower){
      if(e.type==='vanity'&&high){
        const shape=new THREE.Shape([new THREE.Vector2(a,0),new THREE.Vector2(b,0),new THREE.Vector2(b,-cd),new THREE.Vector2(a,-cd)]);
        for(const bx of centers){const hole=new THREE.Path();hole.absellipse(bx,-basinZ,cutRx,cutRz,0,Math.PI*2,false);shape.holes.push(hole);}
        const g=new THREE.ExtrudeGeometry(shape,{depth:1.5*I,bevelEnabled:false,steps:1,curveSegments:8});
        g.rotateX(-Math.PI/2).translate(0,under,0);route(g,'counter');
      }else{
        let rects=[[a,b,0,cd]];
        if(e.type==='vanity')for(const bx of centers)rects=cutCounter(rects,bx-cutRx,bx+cutRx,basinZ-cutRz,basinZ+cutRz);
        for(const [l,r,z0,z1] of rects)box('counter',l,r,under,ct,z0,z1);
      }
      box('counter',a,b,ct,ct+4*I,0,.75*I);counts.counters++;
    }
    if(['vanity','vessel_vanity'].includes(e.type))for(const [j,bx] of centers.entries()){
      const vessel=e.type==='vessel_vanity',rx=vessel?Math.min(16*I,w-2*I)/2:cutRx,rz=vessel?rx:cutRz;
      const y0=vessel?ct:(high||e.model?under:ct)-6*I,y1=vessel?ct+5*I:(high||e.model?under:ct);
      if(e.model)fitted(e.model,`${s.index}:basin:${j}`,bx-rx,bx+rx,y0,y1,basinZ-rz,basinZ+rz,null,null,'fixture');
      else if(high)oval('fixture',bx,basinZ,vessel?rx:rimRx,vessel?rz:rimRz,y0,y1,vessel);
      else if(vessel){
        const g=new THREE.CylinderGeometry(rx,rx,y1-y0,8).translate(bx,(y0+y1)/2,basinZ);route(g,'fixture');
      }
      else{
        const l=bx-rx,r=bx+rx,z0=basinZ-rz,z1=basinZ+rz,t=.25*I;
        box('fixture',l,r,y0,y0+t,z0,z1);box('fixture',l,l+t,y0,ct,z0,z1);box('fixture',r-t,r,y0,ct,z0,z1);
        box('fixture',l+t,r-t,y0,ct,z0,z0+t);box('fixture',l+t,r-t,y0,ct,z1-t,z1);
      }
      const faucetZ=basinZ-rz-I,h=(vessel?12:6)*I;
      if(e.faucet_model)fitted(e.faucet_model,`${s.index}:faucet:${j}`,bx-2*I,bx+2*I,ct,ct+h,faucetZ,faucetZ+6*I,null,null,'hardware');
      else faucet(box,'hardware',bx,ct,faucetZ,h,6*I,high);
    }
    const u=e.upper;
    const upperSlot=slot=>badUppers.has(s.index)?'red':slot;
    if(u.type==='mirror'||u.type==='medicine'){
      const uw=Math.min(u.width_in*I,w),l=x-uw/2,r=x+uw/2,y1=ub+u.height_in*I;
      let z=.25*I;
      if(u.type==='medicine'){
        z=(u.mount==='recessed'?.5:4.5)*I;
        if(u.mount==='surface')box(upperSlot('box'),l,r,ub,y1,0,z-.25*I);
        else frame(l,r,ub,y1,.75*I,.75*I,upperSlot('hardware'));
      }
      if(u.model)fitted(u.model,`${s.index}:upper`,l,r,ub,y1,0,z,null,null,upperSlot('mirror'));
      else box(upperSlot('mirror'),l,r,ub,y1,z-.25*I,z);
      if(u.type==='mirror'&&u.frame==='framed')frame(l,r,ub,y1,.75*I,1.5*I,upperSlot('hardware'));
    }else if(u.type==='shelf')box(upperSlot('box'),a,b,ub+18*I,ub+19.5*I,0,8*I);
  }
}
