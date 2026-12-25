// Bathroom parts in the shared run's wall-local feet and material batches.
import {runModelIndex,showerDoorIn,showerLayout} from './kitchen_runs.js';
const I=1/12,T=.75*I,EPS=1e-6,face=.5*I;

// Floor pieces use the same local x/z feet and slot batches as wall bathrooms.
export function buildFreestandingTub({THREE,box,route,fitted},{p,high}){
  const e=p.elements[0],w=e.width_in*I,d=32*I,n=high?32:8;
  if(e.model)fitted(e.model,runModelIndex(0,'tub'),0,w,0,23*I,0,d,null,null,'fixture');
  else{
    const rx=w/2,rz=d/2,points=[],uv=[],indices=[];
    // Closed underside, tapered outer shell, rolled 1 in rim and open bowl.
    const rings=[[rx*.70,rz*.70,0],[rx*.92,rz*.92,3*I],[rx,rz,22.5*I],
      ...(high?[[rx-.146*I,rz-.146*I,22.854*I],[rx-.5*I,rz-.5*I,23*I],[rx-.854*I,rz-.854*I,22.854*I],[rx-I,rz-I,22.5*I]]
        :[[rx-.15*I,rz-.15*I,23*I],[rx-I,rz-I,23*I],[rx-1.15*I,rz-1.15*I,22.5*I]]),
      [rx*.80,rz*.76,6*I],[rx*.67,rz*.60,2*I]];
    for(const [a,b,y] of rings){
      let around=0,previous;
      for(let j=0;j<=n;j++){
        // Equal normal-angle columns put more silhouette vertices at the ends.
        const t=j/n*Math.PI*2,c=Math.cos(t),s=Math.sin(t),den=Math.hypot(a*c,b*s);
        const rise=e.variant==='slipper'?7*I*Math.pow(Math.max(0,(e.filler==='right'?-1:1)*c),2)*Math.pow(y/(23*I),2):0;
        const point=[rx+a*a*c/den,y+rise,rz+b*b*s/den];
        if(previous)around+=Math.hypot(...point.map((v,i)=>v-previous[i]));
        points.push(...point);uv.push(around,point[1]);previous=point;
      }
    }
    for(let k=0;k<rings.length-1;k++)for(let j=0;j<n;j++){
      const a=k*(n+1)+j,b=a+1,c=a+n+1,f=c+1;
      indices.push(a,c,b,b,c,f);
    }
    let floorStart;
    for(const [k,y,up] of [[0,0,false],[rings.length-1,2*I,true]]){
      let start=k*(n+1);
      if(up){
        // The floor owns its edge normals independently of the curved bowl.
        floorStart=points.length/3;
        for(let j=0;j<=n;j++){
          const i=(start+j)*3;points.push(...points.slice(i,i+3));uv.push(points[i],points[i+2]);
        }
        start=floorStart;
      }
      const centre=points.length/3;points.push(rx,y,rz);uv.push(rx,rz);
      for(let j=0;j<n;j++){const a=start+j,b=a+1;indices.push(centre,...(up?[b,a]:[a,b]));}
    }
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(points,3));g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.setIndex(indices);g.computeVertexNormals();
    // Keep the UV seam while smoothing its coincident shell vertices.
    const normals=g.attributes.normal;
    for(let k=0;k<rings.length;k++){
      const a=k*(n+1),b=a+n,v=new THREE.Vector3().fromBufferAttribute(normals,a).add(new THREE.Vector3().fromBufferAttribute(normals,b)).normalize();
      normals.setXYZ(a,v.x,v.y,v.z);normals.setXYZ(b,v.x,v.y,v.z);
    }
    for(let j=0;j<=n;j++)normals.setXYZ(floorStart+j,0,1,0);
    normals.setXYZ(points.length/3-1,0,1,0);
    g.userData.tubSegments=n;route(g,'fixture');
  }
  if(e.filler==='none')return;
  const back=e.filler==='back',left=e.filler==='left',x=back?w/2:left?-6*I:w+6*I,z=back?-6*I:d/2,tip=left?4*I:w-4*I;
  if(back){
    if(e.faucet_model){fitted(e.faucet_model,runModelIndex(0,'filler'),x-3*I,x+3*I,0,38*I,z-I,4*I,null,null,'hardware');return;}
    if(!high){box('hardware',x-.75*I,x+.75*I,0,38*I,z-.75*I,z+.75*I);box('hardware',x-.75*I,x+.75*I,37*I,38*I,z,4*I);return;}
    route(new THREE.CylinderGeometry(.75*I,.75*I,36*I,12).translate(x,18*I,z),'hardware');
    route(new THREE.CylinderGeometry(2*I,2*I,.25*I,12).translate(x,.125*I,z),'hardware');
    const curve=new THREE.CatmullRomCurve3([new THREE.Vector3(x,36*I,z),new THREE.Vector3(x,37.5*I,z),new THREE.Vector3(x,37.5*I,-I),new THREE.Vector3(x,36*I,4*I)]);
    route(new THREE.TubeGeometry(curve,8,.5*I,6),'hardware');box('hardware',x-3*I,x,32*I,33*I,z-I,z+I);return;
  }
  if(e.faucet_model){fitted(e.faucet_model,runModelIndex(0,'filler'),Math.min(x-I,tip),Math.max(x+I,tip),0,38*I,z-3*I,z+3*I,null,null,'hardware');return;}
  if(!high){box('hardware',x-.75*I,x+.75*I,0,38*I,z-.75*I,z+.75*I);box('hardware',Math.min(x,tip),Math.max(x,tip),37*I,38*I,z-.75*I,z+.75*I);return;}
  route(new THREE.CylinderGeometry(.75*I,.75*I,36*I,12).translate(x,18*I,z),'hardware');
  route(new THREE.CylinderGeometry(2*I,2*I,.25*I,12).translate(x,.125*I,z),'hardware');
  const curve=new THREE.CatmullRomCurve3([new THREE.Vector3(x,36*I,z),new THREE.Vector3(x,37.5*I,z),new THREE.Vector3((x+tip)/2,37.5*I,z),new THREE.Vector3(tip,36*I,z)]);
  route(new THREE.TubeGeometry(curve,8,.5*I,6),'hardware');
  box('hardware',x-I,x+I,32*I,33*I,z,z+3*I);
}

export function buildBathParts({THREE,box,route,front,doors,fitted,cutCounter,faucet}, {p,f,high,counts,badUppers=new Set(),wetTop=108}){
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
  // Rounded rectangular shell: outer wall, rim and open inner bowl in one batch.
  const tubBowl=(a,b,depth,rim,top,bottom,z0=0,square=false,skipFront=false)=>{
    if(!high){
      // Stop recess boxes at the apron back, keeping their inner faces.
      const t=I,end=z0+depth-(skipFront?I:0);
      box('fixture',a,b,bottom,bottom+t,z0,end);
      box('fixture',a,a+rim,bottom,top,z0,end);box('fixture',b-rim,b,bottom,top,z0,end);
      box('fixture',a+rim,b-rim,bottom,top,z0,z0+rim);
      box('fixture',a+rim,b-rim,bottom,top,z0+depth-rim,end);return;
    }
    const x=(a+b)/2,z=z0+depth/2,rx=(b-a)/2,rz=depth/2,points=[];
    const rings=[[rx,rz,bottom],[rx,rz,top],[rx-rim,rz-rim,top],[rx-rim-2*I,rz-rim-2*I,bottom+I]];
    const ring=(hw,hd,y,outer)=>{
      const cr=square&&outer?0:Math.min(5*I,hw*.4,hd*.4),out=[];
      for(let c=0;c<4;c++)for(let j=0;j<12;j++){
        const angle=(c+j/12)*Math.PI/2,sx=c===0||c===3?1:-1,sz=c<2?1:-1;
        out.push([x+sx*(hw-cr)+cr*Math.cos(angle),y,z+sz*(hd-cr)+cr*Math.sin(angle)]);
      }return out;
    };
    const rr=rings.map((r,i)=>ring(...r,i<2)),n=rr[0].length;
    for(let k=0;k<rr.length-1;k++)for(let j=0;j<n;j++){
      const a=rr[k][j],b=rr[k][(j+1)%n],c=rr[k+1][j],d=rr[k+1][(j+1)%n];
      // The alcove apron supplies the outer front face.
      if(k===0&&skipFront&&Math.abs(a[2]-(z0+depth))<EPS&&Math.abs(b[2]-(z0+depth))<EPS)continue;
      points.push(...a,...c,...b,...b,...c,...d);
    }
    // Inner bottom fan, facing up.
    for(let j=0;j<n;j++)points.push(x,bottom+I,z,...rr.at(-1)[(j+1)%n],...rr.at(-1)[j]);
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
    g.setAttribute('uv',new THREE.Float32BufferAttribute(points.flatMap((_,i)=>i%3===0?[points[i],points[i+2]]:[]),2));g.computeVertexNormals();route(g,'fixture');
  };
  const showerHead=(e,index,x)=>{
    if(high){
      const valve=new THREE.CylinderGeometry(3.5*I,3.5*I,.5*I,16).rotateX(Math.PI/2).translate(x,48*I,face+.25*I);route(valve,'hardware');
    }else box('hardware',x-3.5*I,x+3.5*I,44.5*I,51.5*I,face,face+.5*I);
    if(e.model&&e.type==='shower')fitted(e.model,runModelIndex(index,'head'),x-3*I,x+3*I,77*I,83*I,face,face+6*I,null,null,'hardware');
    else{
      box('hardware',x-.5*I,x+.5*I,79.5*I,80.5*I,face,6*I);
      if(high)route(new THREE.CylinderGeometry(3*I,3*I,.5*I,16).translate(x,79.5*I,6*I),'hardware');
      else box('hardware',x-3*I,x+3*I,79*I,80*I,3*I,9*I);
    }
  };
  const showerFixtures=(s,layout)=>{
    // Each wall uses u along the wall and v into the shower. Turn the same
    // right-handed primitive/model frame across the tiled side walls.
    const wallMatrix=v=>new THREE.Matrix4().makeRotationY(v.wall==='left'?Math.PI/2:-Math.PI/2).setPosition(v.x*I,0,v.z*I);
    const point=(v,u,y,d)=>v.wall==='left'?[v.x*I+d,y,v.z*I-u]:v.wall==='right'?[v.x*I-d,y,v.z*I+u]:[v.x*I+u,y,v.z*I+d];
    const wb=(v,u0,u1,y0,y1,d0,d1)=>{
      const a=point(v,u0,y0,d0),b=point(v,u1,y1,d1);
      box('hardware',Math.min(a[0],b[0]),Math.max(a[0],b[0]),y0,y1,Math.min(a[2],b[2]),Math.max(a[2],b[2]));
    };
    const wr=(v,g)=>{
      if(v.wall==='back')g.translate(v.x*I,0,v.z*I);else g.applyMatrix4(wallMatrix(v));
      route(g,'hardware');
    };
    const disk=(v,r,y,d=.25*I)=>{
      if(high)wr(v,new THREE.CylinderGeometry(r,r,.5*I,16).rotateX(Math.PI/2).translate(0,y,d));
      else wb(v,-r,r,y-r,y+r,0,.5*I);
    };
    const fit=(v,u0,u1,y0,y1,d0,d1)=>{
      const id=runModelIndex(s.index,'fixture',v.index);
      if(v.wall==='back'||v.wall==='ceiling')fitted(v.model,id,v.x*I+u0,v.x*I+u1,y0,y1,v.z*I+d0,v.z*I+d1,null,null,'hardware');
      else fitted(v.model,id,u0,u1,y0,y1,d0,d1,null,null,'hardware',wallMatrix(v));
    };
    // Automatic controls merge; standalone valves remain independently editable.
    for(const v of layout.valves){
      if(v.kind==='valve'&&v.model)fit(v,-3.5*I,3.5*I,44.5*I,51.5*I,0,I);
      else disk(v,3.5*I,48*I);
    }
    for(const v of layout.fixtures){
      if(v.kind==='valve')continue;
      if(v.kind==='head'){
        if(v.model){fit(v,-3*I,3*I,77*I,83*I,0,8.5*I);continue;}
        wb(v,-.5*I,.5*I,79.5*I,80.5*I,0,6*I);
        if(high)wr(v,new THREE.CylinderGeometry(3*I,3*I,.5*I,16).translate(0,79.5*I,6*I));
        else wb(v,-3*I,3*I,79*I,80*I,3*I,9*I);
      }else if(v.kind==='rain'){
        const y=Math.min(82,wetTop-6)*I;
        if(v.model){fit(v,-6*I,6*I,y-.5*I,wetTop*I,-6*I,6*I);continue;}
        box('hardware',(v.x-6)*I,(v.x+6)*I,y-.5*I,y,(v.z-6)*I,(v.z+6)*I);
        if(high)route(new THREE.CylinderGeometry(.5*I,.5*I,wetTop*I-y,12).translate(v.x*I,(wetTop*I+y)/2,v.z*I),'hardware');
        else box('hardware',(v.x-.5)*I,(v.x+.5)*I,y,wetTop*I,(v.z-.5)*I,(v.z+.5)*I);
      }else if(v.kind==='handheld'){
        if(v.model){fit(v,-3*I,3*I,30*I,68*I,0,4*I);continue;}
        if(high)wr(v,new THREE.CylinderGeometry(.375*I,.375*I,30*I,12).translate(0,51*I,1.5*I));
        else wb(v,-.375*I,.375*I,36*I,66*I,1.125*I,1.875*I);
        for(const y of [36,66])wb(v,-.75*I,.75*I,(y-.75)*I,(y+.75)*I,0,2*I);
        wb(v,-I,I,56*I,63*I,2*I,3*I);
        disk(v,1.25*I,64.25*I,3*I);
        const pts=[[-.5,56,3],[-2.5,40,3],[-2,30,2],[2.5,32,2],[1,45,1]];
        if(high){const curve=new THREE.CatmullRomCurve3(pts.map(p=>new THREE.Vector3(...p.map(n=>n*I))));wr(v,new THREE.TubeGeometry(curve,16,.2*I,6));}
        else for(let i=1;i<pts.length;i++){
          const a=new THREE.Vector3(...pts[i-1].map(n=>n*I)),b=new THREE.Vector3(...pts[i].map(n=>n*I)),delta=b.clone().sub(a);
          const g=new THREE.BoxGeometry(.4*I,delta.length(),.4*I).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),delta.clone().normalize())).translate(...a.add(b).multiplyScalar(.5).toArray());wr(v,g);
        }
      }else if(v.kind==='body_spray'){
        if(v.model){fit(v,-I,I,35*I,53*I,0,I);continue;}
        for(const y of [36,44,52])disk(v,I,y*I);
      }
    }
  };
  const showerBench=(e,layout)=>{
    const bench=e.bench;if(!bench||!layout.tiled(bench.wall))return;
    const side=bench.wall!=='back',right=bench.wall==='right',depth=(bench.depth_in??15)*I,h=(bench.height_in??18)*I;
    const a=layout.left*I,b=layout.right*I,z0=face,z1=(layout.front-1)*I;
    // Two tile solids: vertical front and the cap. Keep their join internal.
    const trim=e.trim??'bullnose',band=(trim==='bullnose'?.25:trim==='metal'?.375:0)*I,capHeight=band||.5*I;
    const emit=(u0,u1,y0,y1,d0,d1)=>side?box('tile',right?b-d1:a+d0,right?b-d0:a+d1,y0,y1,u0,u1):box('tile',u0,u1,y0,y1,z0+d0,z0+d1);
    const lo=side?z0:a,hi=side?z1:b;
    emit(lo,hi,0,h-capHeight,0,depth);emit(lo,hi,h-capHeight,h,0,depth-band);
    if(trim==='none')return;
    const edge=side?(right?b-depth:a+depth):z0+depth;
    if(trim==='metal'){
      const skin=I/16;
      if(side){box('frame',right?edge:edge-band,right?edge+band:edge,h-.5*I,h,z0,z1);box('frame',edge-skin,edge+skin,h-.375*I,h+skin,z0,z1);}
      else {box('frame',a,b,h-.5*I,h,z0+depth-band,edge);box('frame',a,b,h-.375*I,h+skin,edge-skin,edge+skin);}
    }else{
      const radius=.25*I,g=new THREE.CylinderGeometry(radius,radius,hi-lo,8);
      // The quarter-inch radius meets the cap and the front at their inner edges.
      if(side)g.rotateX(Math.PI/2).translate(right?edge+radius:edge-radius,h-radius,(lo+hi)/2);
      else g.rotateZ(Math.PI/2).translate((lo+hi)/2,h-radius,edge-radius);
      route(g,'tile');
    }
  };
  const wet=(e,s,a,b)=>{
    const x=(a+b)/2,depth=(e.depth_in??(e.type==='shower'?36:30))*I;
    if(e.type==='toilet'){
      const hung=e.variant==='wall_hung',front=(hung?22:28)*I,bot=hung?7*I:0;
      if(e.model)fitted(e.model,runModelIndex(s.index,'toilet'),x-10*I,x+10*I,hung?11*I:0,hung?27*I:30*I,0,front,0,null,'fixture');
      else if(high){
        // Narrow trapway foot, full ovoid just below the rim, and an open bowl.
        const profile=[[0,0],[.58,0],[.58,.30],[.72,.50],[.92,.78],[1,.93],[1,1],[.90,1],[.62,.55],[.30,.38],[0,.34]];
        const bowl=new THREE.LatheGeometry(profile.map(([r,y])=>new THREE.Vector2(r,y)),24);
        const pos=bowl.attributes.position,center=front-9.5*I;
        for(let i=0;i<pos.count;i++){
          const y=pos.getY(i),z=pos.getZ(i)*9.5*I;
          // The rear underside drops into the deep wall attachment; the
          // forward underside stays 7 in above the floor.
          const rear=hung?5.5*I*(1-y)*Math.max(0,-z/(9.5*I)):0;
          pos.setXYZ(i,x+pos.getX(i)*7*I,bot+(15.5*I-bot)*y-rear,center+z);
        }
        bowl.computeVertexNormals();route(bowl,'fixture');
        box('fixture',x-4*I,x+4*I,hung?2*I:0,hung?15.5*I:15*I,0,front-9.5*I-.58*9.5*I);
        const seat=new THREE.LatheGeometry([[1,0],[1,1],[.8,1],[.8,0],[1,0]].map(([r,y])=>new THREE.Vector2(r,y*I)),16);
        seat.scale(7*I,1,9.5*I).translate(x,15.5*I,front-9.5*I);route(seat,'fixture');
        if(!hung){box('fixture',x-10*I,x+10*I,15*I,29*I,0,8*I);box('fixture',x-10.25*I,x+10.25*I,29*I,29.75*I,0,8.25*I);}
      }else{
        box('fixture',x-7*I,x+7*I,bot,16.5*I,0,front);
        if(!hung)box('fixture',x-10*I,x+10*I,16.5*I,29.75*I,0,8*I);
      }
      // Rebase on face if tile ever covers the toilet slot.
      if(hung)box('hardware',x-4.5*I,x+4.5*I,40*I,46*I,0,.4*I);
      else if(!e.model&&high)box('hardware',x+5*I,x+8*I,26*I,27*I,8*I,8.5*I);
      return;
    }
    const drop=e.type==='tub'&&e.variant==='drop_in',shower=e.type==='shower',framed=e.frame==='framed',semi=e.frame==='semi',glassTop=(shower?(e.variant==='walk_in'?76.5:80):84)*I;
    const top=e.tile_top==='glass'?glassTop:(shower?wetTop:84)*I,panSlot=p.materials.pan?'pan':'tile';
    const metalSlot=p.materials.frame||semi?'frame':'hardware',fittings=high||semi||!!p.materials.frame;
    const against=left=>Math.abs((left?a:b)-(left?f.line.start:f.line.end))<=I+EPS;
    const trimmed=shower||e.shower==='glass',trim=trimmed?(e.trim??'bullnose'):'none';
    // Members keep their bounds; glass sits strictly inside every framed edge.
    let frontRail=null;
    const pane=(pa,pb,y0,y1,z0,z1,door=false)=>{
      const t=.5*I,inset=framed?I/16:0,front=pb-pa>z1-z0;
      if(semi){
        // U profiles have a 3/4 in leg, 1/2 in depth and 1/32 in sheet.
        // The glass clears their closed ends by 1/16 in and their cheeks by
        // 1/32 in. No vertical metal at a door edge or pane-to-pane joint.
        const normal=front?(z0+z1)/2:Math.max(a+.25*I,Math.min(b-.25*I,(pa+pb)/2));
        const lo=front?pa:z0,hi=front?pb:z1-.4375*I,skin=I/32,gap=I/16;
        const cb=(u0,u1,low,high,v0,v1)=>front?box('frame',u0,u1,low,high,v0,v1):box('frame',v0,v1,low,high,u0,u1);
        const wallLo=!door&&(front?(!shower||against(true))&&Math.abs(pa-(a+(shower?.5:against(true)?.5:4.5)*I))<EPS:Math.abs(z0-face)<EPS);
        const wallHi=!door&&front&&against(false)&&Math.abs(pb-(b-.5*I))<EPS;
        for(const start of [true,false]){
          if(!(start?wallLo:wallHi))continue;
          const u0=start?lo:hi-.75*I,u1=start?lo+.75*I:hi;
          cb(start?lo:hi-skin,start?lo+skin:hi,y0,y1,normal-.25*I,normal+.25*I);
          for(const sign of [-1,1])cb(u0,u1,y0,y1,normal+sign*.25*I-(sign>0?skin:0),normal+sign*.25*I+(sign<0?skin:0));
        }
        if(!door){
          cb(lo,hi,y0,y0+skin,normal-.25*I,normal+.25*I);
          for(const sign of [-1,1])cb(lo,hi,y0,y0+.75*I,normal+sign*.25*I-(sign>0?skin:0),normal+sign*.25*I+(sign<0?skin:0));
        }
        if(front){
          box('glass',pa+(wallLo?gap:0),pb-(wallHi?gap:0),y0+gap,y1-gap,z0,z1);
          frontRail=frontRail?[Math.min(frontRail[0],pa),Math.max(frontRail[1],pb)]:[pa,pb];
        }else box('glass',normal-.1875*I,normal+.1875*I,y0+gap,y1-gap,z0+(wallLo?gap:0),z1-.5*I);
        return;
      }
      box('glass',pa+(front?inset:0),pb-(front?inset:0),y0+inset,y1-inset,z0+(front?0:inset),z1-(front?0:inset));
      if(!framed)return;
      // The continuous rail below supplies every pane's top member. Keeping
      // the posts inside the pane bounds also preserves the door's swing width.
      if(front){const z=(z0+z1)/2;for(const x of [pa+t,pb-t])box('frame',x-t,x+t,y0,y1-I,z-t,z+t);box('frame',pa+I,pb-I,y0,y0+I,z-t,z+t);frontRail=frontRail?[Math.min(frontRail[0],pa),Math.max(frontRail[1],pb)]:[pa,pb];}
      else{const x=Math.max(a+t,Math.min(b-t,(pa+pb)/2));for(const z of [z0+t,z1-t])box('frame',x-t,x+t,y0,y1-I,z-t,z+t);box('frame',x-t,x+t,y0,y0+I,z0+I,z1-I);}
    };
    const tileEdge=e.tile_top==='glass'&&trim!=='none'?top-(trim==='metal'?.375:.5)*I:top;
    const cap=(a,b,z0,z1,side=0)=>{
      if(e.tile_top!=='glass'||trim==='none')return;
      if(trim==='metal'){
        // Square L: one leg covers the tile edge, one is 1/16 in proud.
        const skin=I/16;
        box('frame',a,b,tileEdge,top,z0,z1);
        if(side)box('frame',side>0?b-skin:a,side>0?b:a+skin,tileEdge,top+skin,z0,z1);
        else box('frame',a,b,tileEdge,top+skin,z1-skin,z1+skin);
        return;
      }
      const radius=.25*I,g=new THREE.CylinderGeometry(radius,radius,side?z1-z0:b-a,8);
      if(side){const x=side>0?b-radius:a+radius;box('tile',side>0?a:x,side>0?x:b,tileEdge,top,z0,z1);g.rotateX(Math.PI/2).translate(x,top-radius,(z0+z1)/2);}
      else{box('tile',a,b,tileEdge,top,z0,z1-radius);g.rotateZ(Math.PI/2).translate((a+b)/2,top-radius,z1-radius);}
      route(g,'tile');
    };
    // Vertical trim follows the exposed intervals only. A side pane hides the
    // back tile below its top; a front pane/door hides a side tile's front edge.
    const vertical=(left,y0,y1,side=false,thickness=.5*I)=>{
      if(trim==='none'||y1-y0<=EPS)return;
      const width=(trim==='metal'?.375:.5)*I,skin=I/16;
      const x0=left?a:b-(side?thickness:width),x1=left?a+(side?thickness:width):b;
      if(trim==='metal'){
        if(side){
          box('frame',x0,x1,y0,y1,depth-width,depth);
          box('frame',x0,x1,y0,y1,depth,depth+skin);
        }else{
          // Keep the end lip inside the element. The leg starts one sheet
          // inward, and the full-thickness lip stands proud of that end face.
          box('frame',left?x0+skin:x0,left?x1:x1-skin,y0,y1,0,face+skin);
          box('frame',left?x0:x1-skin,left?x0+skin:x1,y0,y1,0,face+skin);
        }
      }else{
        const radius=.25*I,z=side?depth-radius:face-radius;
        if(side){
          box('tile',x0,x1,y0,y1,depth-width,z);
          // A wing wall has two exposed corners, not just the glass side.
          if(thickness>2*radius+EPS)box('tile',x0+radius,x1-radius,y0,y1,z,depth);
        }else box('tile',left?x0+radius:x0,left?x1:x1-radius,y0,y1,0,face);
        const centers=side&&thickness>2*radius+EPS?[x0+radius,x1-radius]:[side?(left?x1-radius:x0+radius):(left?x0+radius:x1-radius)];
        for(const cx of centers)route(new THREE.CylinderGeometry(radius,radius,y1-y0,8).translate(cx,(y0+y1)/2,z),'tile');
      }
    };
    // Split only at exposed-height boundaries. The tile ends at the profile's
    // inner edge; its top cap owns the final band at glass-height tile tops.
    const trimWidth=trim==='none'?0:(trim==='metal'?.375:.5)*I;
    const bands=(bottom,intervals,emit)=>{
      const cuts=[bottom,tileEdge,...intervals.flatMap(([lo,hi])=>[Math.max(bottom,lo),Math.min(tileEdge,hi)])].filter(y=>y>=bottom&&y<=tileEdge).sort((a,b)=>a-b);
      for(let i=1;i<cuts.length;i++)if(cuts[i]-cuts[i-1]>EPS){const mid=(cuts[i]+cuts[i-1])/2;emit(cuts[i-1],cuts[i],intervals.filter(([lo,hi])=>mid>lo&&mid<hi).map(v=>v[2]));}
    };
    let l=a,r=b,pl=a,pr=b;
    if(!drop){
      const backEdges=trimWidth&&shower?[true,false].filter(left=>!against(left)).map(left=>[glassTop,tileEdge,left]):[];
      bands(shower?0:15*I,backEdges,(lo,hi,edges)=>{
        box('tile',a+(edges.includes(true)?trimWidth:0),b-(edges.includes(false)?trimWidth:0),lo,hi,0,face);
        for(const left of edges)vertical(left,lo,hi);
      });
      cap(a,b,0,face);
      for(const [left,edge] of [[true,a],[false,b]]){
        const wall=against(left),t=(wall?.5:shower?.375:4.5)*I;
        if(shower&&!wall){
          // Side glass stands on the pan and tops out level with the front glass.
          const pan=(e.variant==='walk_in'?.5:2)*I,lo=left?a:b-t,hi=left?a+t:b,glassTop=(e.variant==='walk_in'?.5:4)*I+76*I;
          pane(lo,hi,pan,glassTop,face,depth);
          if(fittings&&!framed&&!semi){
            box(metalSlot,left?a:b-.5*I,left?a+.5*I:b,pan,glassTop,face,face+.5*I);
            const clamp=(e.variant==='walk_in'?.5:4)*I;
            box(metalSlot,left?a:b-I,left?a+I:b,clamp,clamp+I,depth-.5*I,depth+.5*I);
          }
        }else{
          const bottom=wall&&!shower?15*I:0;
          const covered=shower?(e.variant!=='walk_in'||e.front==='door'||(e.glass_side!=='right')===left):wall&&left;
          const glassBottom=(shower?(e.variant==='walk_in'?.5:4):15)*I;
          const exposed=!trimWidth?[]:covered?[[bottom,glassBottom,left],[glassTop,tileEdge,left]]:[[bottom,tileEdge,left]];
          bands(bottom,exposed,(lo,hi,edges)=>{
            box('tile',left?a:b-t,left?a+t:b,lo,hi,0,depth-(edges.length?trimWidth:0));
            if(edges.length)vertical(left,lo,hi,true,t);
          });
          cap(left?a:b-t,left?a+t:b,0,depth,left?1:-1);
          if(shower){if(left)pl=a+t;else pr=b-t;}
        }
        if(left)l+=t;else r-=t;
      }
    }
    if(!shower){
      const rim=drop?4*I:2*I,height=(drop?22:15)*I;
      if(drop){
        // Four deck rails leave the bowl interior open.
        box('tile',a,a+rim,0,height,0,depth+4*I);box('tile',b-rim,b,0,height,0,depth+4*I);
        box('tile',a+rim,b-rim,0,height,0,rim);box('tile',a+rim,b-rim,0,height,depth,depth+4*I);
        box('tile',a,b,height,height+12*I,0,face);l=a+rim;r=b-rim;
      }
      const back=drop?rim:0,bowlDepth=drop?depth+4*I-2*rim:depth;
      if(e.model)fitted(e.model,runModelIndex(s.index,'tub'),l,r,0,height,back,back+bowlDepth,null,null,'fixture');
      else tubBowl(l,r,bowlDepth,2*I,height,I,back,true,!drop);
      if(!drop&&!e.model)box('fixture',l,r,0,15*I,depth-I,depth);
      const head=l+8*I;
      if(e.faucet_model)fitted(e.faucet_model,runModelIndex(s.index,'spout'),head-2*I,head+2*I,height,height+6*I,face,face+6*I,null,null,'hardware');
      else {box('hardware',head-I,head+I,height+3*I,height+4*I,face,6*I);box('hardware',head-2*I,head+2*I,height+7*I,height+11*I,face,face+.5*I);}
      if(e.shower&&e.shower!=='none')showerHead(e,s.index,head);
      if(e.shower==='glass'){
        pane(l,(l+r)/2,15*I,84*I,depth-.375*I,depth);
        if(fittings&&!framed&&!semi)for(const [lo,hi] of [[l,l+I],[(l+r)/2-.5*I,(l+r)/2+.5*I]])box(metalSlot,lo,hi,15*I,16*I,depth-.5*I,depth+.5*I);
      }
    }else{
      const walk=e.variant==='walk_in',pan=(walk?.5:2)*I,y=(walk?.5:4)*I;
      box(panSlot,pl,pr,0,pan,face,depth);
      if(!walk){box('tile',l,r,0,4*I-(p.materials.pan?.25:0)*I,depth-4*I,depth);if(p.materials.pan)box('pan',l,r,3.75*I,4*I,depth-4*I,depth);}
      if(walk&&e.front!=='door'){
        const left=e.glass_side!=='right',length=Math.max(0,r-l-24*I);
        if(length>EPS)pane(left?l:r-length,left?l+length:r,y,y+76*I,depth-.375*I,depth);
      }else{
        const door=showerDoorIn(s,f)*I,rightDoor=walk&&e.glass_side!=='right',split=rightDoor?r-door:l+door;
        pane(rightDoor?split:l,rightDoor?r:split,y,y+76*I,depth-.375*I,depth,true);
        pane(rightDoor?l:split+.125*I,rightDoor?split-.125*I:r,y,y+76*I,depth-.375*I,depth);
        if(high)box(framed||semi?'frame':metalSlot,rightDoor?split+2*I:split-3*I,rightDoor?split+3*I:split-2*I,36*I,44*I,depth,depth+1.5*I);
        if(fittings&&!framed)for(const yy of [12,64])box(metalSlot,rightDoor?r-I:l,rightDoor?r:l+I,yy*I,(yy+2)*I,depth-.5*I,depth+.5*I);
      }
      const head=walk?(e.glass_side==='right'?l+(r-l)/4:l+3*(r-l)/4):x;
      if(!('fixtures' in e))showerHead(e,s.index,head);else showerFixtures(s,showerLayout(e,s,f));box('hardware',l+I,r-I,pan,pan+.125*I,I,2*I);
    }
    if(semi){
      const header=(lo,hi,normal,front)=>{
        const cb=(u0,u1,y0,y1,v0,v1)=>front?box('frame',u0,u1,y0,y1,v0,v1):box('frame',v0,v1,y0,y1,u0,u1),skin=I/32;
        cb(lo,hi,glassTop-skin,glassTop,normal-.25*I,normal+.25*I);
        for(const sign of [-1,1])cb(lo,hi,glassTop-I,glassTop,normal+sign*.25*I-(sign>0?skin:0),normal+sign*.25*I+(sign<0?skin:0));
      };
      if(frontRail)header(...frontRail,depth-.1875*I,true);
      if(shower)for(const left of [true,false])if(!against(left))header(face,depth-.4375*I,left?a+.25*I:b-.25*I,false);
    }else if(framed){
      if(frontRail)box('frame',...frontRail,glassTop-I,glassTop,depth-.6875*I,depth+.3125*I);
      for(const [left,edge] of [[true,a],[false,b]]){
        const against=Math.abs(edge-(left?f.line.start:f.line.end))<=I+EPS;
        if(!shower||against)continue;
        const x=edge+(left?1:-1)*.5*I;
        box('frame',x-.5*I,x+.5*I,glassTop-I,glassTop,face,depth-.6875*I);
      }
    }
    if(shower)showerBench(e,showerLayout(e,s,f));
  };
  for(const s of f.elements){
    const e=p.elements[s.index],a=s.lo_ft,b=s.hi_ft,w=b-a,x=(a+b)/2;
    const basinWidth=Math.min(17*I,w-3*I),cutRx=basinWidth/2,cutRz=cutRx*13/17;
    const rimRx=cutRx+.5*I,rimRz=cutRz+.5*I;
    if(w<EPS)continue;
    if(['toilet','tub','shower'].includes(e.type))wet(e,s,a,b);
    else{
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
      if(e.model)fitted(e.model,runModelIndex(s.index,'basin',j),bx-rx,bx+rx,y0,y1,basinZ-rz,basinZ+rz,null,null,'fixture');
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
      if(e.faucet_model)fitted(e.faucet_model,runModelIndex(s.index,'faucet',j),bx-2*I,bx+2*I,ct,ct+h,faucetZ,faucetZ+6*I,null,null,'hardware');
      else faucet(box,'hardware',bx,ct,faucetZ,h,6*I,high);
    }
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
      if(u.model)fitted(u.model,runModelIndex(s.index,'upper'),l,r,ub,y1,0,z,null,null,upperSlot('mirror'));
      else box(upperSlot('mirror'),l,r,ub,y1,z-.25*I,z);
      if(u.type==='mirror'&&u.frame==='framed')frame(l,r,ub,y1,.75*I,1.5*I,upperSlot('hardware'));
    }else if(u.type==='shelf')box(upperSlot('box'),a,b,ub+18*I,ub+19.5*I,0,8*I);
  }
}
