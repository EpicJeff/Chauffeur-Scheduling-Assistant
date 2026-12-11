// Plan feet throughout. Row zero is minY (DataTexture.flipY stays false).
export function coverageBounds(polygons, marginFt = 0) {
  const points = polygons.flat();
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
  for(const [x,y] of points){minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);}
  return {minX:minX-marginFt,minY:minY-marginFt,maxX:maxX+marginFt,maxY:maxY+marginFt};
}

export function pointInPolygon({x,y}, polygon) {
  let inside=false;
  for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
    const [a,b]=polygon[i], [c,d]=polygon[j];
    if((b>y)!==(d>y) && x<(c-a)*(y-b)/(d-b)+a)inside=!inside;
  }
  return inside;
}

export function zoneMask(polygons, bounds, size) {
  const mask=new Uint8Array(size*size), dx=(bounds.maxX-bounds.minX)/size, dy=(bounds.maxY-bounds.minY)/size;
  const crossings=[];
  // First texel centre at or beyond an edge. Correct the arithmetic's rounding
  // at exact centres so the left-inclusive/right-exclusive rule matches PIP.
  const column=edge=>{
    let x=Math.max(0,Math.min(size,Math.ceil((edge-bounds.minX)/dx-.5)));
    while(x>0 && bounds.minX+(x-.5)*dx>=edge)x--;
    while(x<size && bounds.minX+(x+.5)*dx<edge)x++;
    return x;
  };
  for(let row=0;row<size;row++){
    const y=bounds.minY+(row+.5)*dy;
    for(const polygon of polygons){
      crossings.length=0;
      for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
        const [a,b]=polygon[i], [c,d]=polygon[j];
        if((b>y)!==(d>y))crossings.push((c-a)*(y-b)/(d-b)+a);
      }
      crossings.sort((a,b)=>a-b);
      // Even-odd spans within each polygon; filling separately unions zones,
      // including overlaps. No objects or polygon walks per texel.
      for(let i=0;i+1<crossings.length;i+=2)
        mask.fill(1,row*size+column(crossings[i]),row*size+column(crossings[i+1]));
    }
  }
  return mask;
}

// Used to choose fallback zones from the painted capsule, including a segment
// crossing a small zone with both recorded fixes outside it.
export function capsuleTouchesPolygon(a,b,widthFt,polygon) {
  if(pointInPolygon(a,polygon) || pointInPolygon(b,polygon))return true;
  const distance2=(p,c,d)=>{
    const x=d.x-c.x,y=d.y-c.y,length=x*x+y*y;
    const t=length?Math.max(0,Math.min(1,((p.x-c.x)*x+(p.y-c.y)*y)/length)):0;
    return (p.x-c.x-t*x)**2+(p.y-c.y-t*y)**2;
  };
  const cross=(x,y,u,v)=>x*v-y*u, radius2=(widthFt/2)**2;
  for(let i=0;i<polygon.length;i++){
    const p=polygon[i],q=polygon[(i+1)%polygon.length],c={x:p[0],y:p[1]},d={x:q[0],y:q[1]};
    const vx=b.x-a.x,vy=b.y-a.y,wx=d.x-c.x,wy=d.y-c.y,den=cross(vx,vy,wx,wy);
    if(den){
      const t=cross(c.x-a.x,c.y-a.y,wx,wy)/den,u=cross(c.x-a.x,c.y-a.y,vx,vy)/den;
      if(t>=0 && t<=1 && u>=0 && u<=1)return true;
    }
    if(Math.min(distance2(a,c,d),distance2(b,c,d),distance2(c,a,b),distance2(d,a,b))<=radius2)return true;
  }
  return false;
}

export function createCoverage(bounds, size=1024) {
  // Interleaved RG: cut byte, then latest travel angle in [0, 255].
  const mask=new Uint8Array(size*size*2), dx=(bounds.maxX-bounds.minX)/size, dy=(bounds.maxY-bounds.minY)/size;
  return {size,mask,
    paint(a,b,widthFt) {
      if(!a || !b || ![a.x,a.y,b.x,b.y,widthFt].every(Number.isFinite) || widthFt<=0 || dx<=0 || dy<=0)return null;
      const radius=widthFt/2;
      const x0=Math.max(0,Math.floor((Math.min(a.x,b.x)-radius-bounds.minX)/dx));
      const y0=Math.max(0,Math.floor((Math.min(a.y,b.y)-radius-bounds.minY)/dy));
      const x1=Math.min(size-1,Math.floor((Math.max(a.x,b.x)+radius-bounds.minX)/dx));
      const y1=Math.min(size-1,Math.floor((Math.max(a.y,b.y)+radius-bounds.minY)/dy));
      const vx=b.x-a.x,vy=b.y-a.y, length=vx*vx+vy*vy;
      const angle=Math.atan2(vy,vx), heading=Math.round(255*(angle<0?angle+2*Math.PI:angle)/(2*Math.PI));
      let dirty=null;
      for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){
        const px=bounds.minX+(x+.5)*dx,py=bounds.minY+(y+.5)*dy;
        const t=length?Math.max(0,Math.min(1,((px-a.x)*vx+(py-a.y)*vy)/length)):0;
        if((px-a.x-t*vx)**2+(py-a.y-t*vy)**2>radius*radius)continue;
        const index=2*(y*size+x);
        mask[index]=255;
        // A stationary fix still cuts a dot, but cannot change its grass bend.
        if(length)mask[index+1]=heading;
        if(!dirty)dirty={x0:x,y0:y,x1:x,y1:y};
        else{dirty.x0=Math.min(dirty.x0,x);dirty.y0=Math.min(dirty.y0,y);dirty.x1=Math.max(dirty.x1,x);dirty.y1=Math.max(dirty.y1,y);}
      }
      return dirty;
    },
    clear(){mask.fill(0);},
    fraction(zones){let cut=0,total=0;for(let i=0;i<size*size;i++)if(zones[i]){total++;if(mask[2*i])cut++;}return total?cut/total:0;}
  };
}
