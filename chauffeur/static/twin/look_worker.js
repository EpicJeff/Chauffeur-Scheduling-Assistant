// CPU-only unwrap and rasterization. Positions are in the loaded model's frame.
const BORDER = 2, SWATCH = 4, ANGLE = Math.SQRT1_2, EPS = 1e-9;
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const sub = (a,b) => a.map((value,i) => value-b[i]);
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const unit = v => { const n = Math.hypot(...v); return n > EPS ? v.map(x => x/n) : [0,0,1]; };
const orient = (a,b,c) => (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
const vector = (array, index, stride) => Array.from(array.subarray(index*stride,(index+1)*stride));
const bounds = points => [
  Math.min(...points.map(p => p[0])), Math.min(...points.map(p => p[1])),
  Math.max(...points.map(p => p[0])), Math.max(...points.map(p => p[1])),
];
const lerp = (a,b,t) => a+(b-a)*t;
const srgb = x => x <= .0031308 ? x*12.92 : 1.055*x**(1/2.4)-.055;
const linear = x => x <= .04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
const byte = x => Math.round(clamp(x,0,1)*255);
const pyramids = new WeakMap();

function facesOf(part) {
  const faces = [], edges = new Map(), weld = new Map(), welded = [];
  const position = index => vector(part.position,index,3);
  const id = index => {
    if (welded[index] !== undefined) return welded[index];
    const key = position(index).map(value => Math.round(value*1e6)).join(',');
    if (!weld.has(key)) weld.set(key, weld.size);
    return welded[index] = weld.get(key);
  };
  for (let i=0; i<part.index.length; i+=3) {
    const indices = vector(part.index,i/3,3), points = indices.map(position);
    const e = [sub(points[1],points[0]),sub(points[2],points[0])], normal = cross(...e);
    const f = {indices,points,e,normal:unit(normal),area:Math.hypot(...normal)/2,edges:[]};
    const ids = indices.map(id);
    for (let j=0; j<3; j++) {
      const a = ids[j], b = ids[(j+1)%3], key = a < b ? `${a}:${b}` : `${b}:${a}`;
      if (!edges.has(key)) edges.set(key, []);
      const edge = edges.get(key);
      edge.push(f); f.edges.push(edge);
    }
    faces.push(f);
  }
  return faces;
}

// The spatial bins rasterize triangle bounds. A separating-axis test within
// each occupied bin also catches overlaps too thin to cover a texel centre.
function overlaps(a,b) {
  for (const triangle of [a,b]) {
    for (let i=0; i<3; i++) {
      const p = triangle[i], q = triangle[(i+1)%3];
      const project = points => points.map(v => orient(p,q,v));
      const x = project(a), y = project(b);
      const tolerance = EPS * Math.hypot(q[0]-p[0],q[1]-p[1]);
      if (Math.max(...x) <= Math.min(...y)+tolerance || Math.max(...y) <= Math.min(...x)+tolerance) return false;
    }
  }
  return true;
}

function unwrap(faces, part) {
  let longest = 0;
  for (const face of faces) for (const edge of face.e) longest = Math.max(longest,Math.hypot(...edge));
  const cell = Math.max(longest/4, EPS), charts = [];
  for (const seed of faces) {
    if (seed.chart) continue;
    const n = seed.normal, u = unit(cross(Math.abs(n[1]) > .9 ? [1,0,0] : [0,1,0],n)), v = cross(n,u);
    const origin = seed.points[0], chart = {part,faces:[],box:[Infinity,Infinity,-Infinity,-Infinity]};
    const bins = new Map(), seen = new Set(), queue = [seed];
    for (let next=0; next<queue.length; next++) {
      const face = queue[next];
      if (seen.has(face) || face.chart || face !== seed && (!face.area || dot(face.normal,n) < ANGLE)) continue;
      seen.add(face);
      const projected = face.points.map(point => { const p = sub(point,origin); return [dot(p,u),dot(p,v)]; });
      const box = bounds(projected), keys = [], neighbors = new Set();
      for (let y=Math.floor(box[1]/cell); y<=Math.floor(box[3]/cell); y++) {
        for (let x=Math.floor(box[0]/cell); x<=Math.floor(box[2]/cell); x++) {
          const key = `${x},${y}`;
          keys.push(key);
          for (const other of bins.get(key) || []) neighbors.add(other);
        }
      }
      if ([...neighbors].some(other => overlaps(projected,other))) continue;
      for (const key of keys) {
        if (!bins.has(key)) bins.set(key, []);
        bins.get(key).push(projected);
      }
      face.chart = chart; face.uv = projected; chart.faces.push(face);
      for (let i=0; i<4; i++) chart.box[i] = (i<2 ? Math.min : Math.max)(chart.box[i],box[i]);
      for (const edge of face.edges) for (const other of edge) {
        if (!other.chart && !seen.has(other)) queue.push(other);
      }
    }
    charts.push(chart);
  }
  return charts;
}

function colourAt(part, face, weight) {
  return part.color.map((value,c) => value*(part.colors
    ? weight.reduce((sum,w,i) => sum+w*part.colors[3*face.indices[i]+c],0) : 1));
}

function plainSwatch(part) {
  if (part.maps.some(Boolean)) return null;
  const first = part.index[0]*3;
  if (part.colors) for (const index of part.index) for (let c=0; c<3; c++) {
    if (part.colors[index*3+c] !== part.colors[first+c]) return null;
  }
  return [...part.color.map((c,i) => c*(part.colors?.[first+i] ?? 1)),part.roughness,part.metalness];
}

function pack(rectangles, width, height) {
  // Scan the skyline at every breakpoint. The lowest resulting top wins.
  const columns = new Uint32Array(width);
  for (const rect of rectangles) {
    let x = -1, y = height+1;
    for (let left=0; left<=width-rect.width; left++) {
      if (left && columns[left-1] === columns[left]) continue;
      let top = 0;
      for (let i=left; i<left+rect.width && top<y; i++) top = Math.max(top,columns[i]);
      if (top < y && top+rect.height <= height) { x = left; y = top; }
      if (y === 0) break;
    }
    if (x < 0) return false;
    columns.fill(y+rect.height,x,x+rect.width);
    rect.x = x; rect.y = y;
  }
  return true;
}

function sourceLifetime(charts, releaseSources = false) {
  const uses = new Map(), partUses = new Map();
  const mapsOf = part => new Set(part.maps.filter(Boolean));
  for (const {part} of charts) {
    partUses.set(part,(partUses.get(part) || 0)+1);
    for (const map of mapsOf(part)) uses.set(map,(uses.get(map) || 0)+1);
  }
  return ({part}) => {
    for (const map of mapsOf(part)) {
      const left = uses.get(map)-1;
      if (left) uses.set(map,left);
      else {
        uses.delete(map);
        pyramids.delete(map);
      }
    }
    const left = partUses.get(part)-1;
    if (left) partUses.set(part,left);
    else {
      partUses.delete(part);
      if (releaseSources) part.maps.fill(null);
    }
  };
}

function fitRectangles(rectangles, limit, floor) {
  const area = rectangles.reduce((sum,r) => sum+r.width*r.height,0);
  if (area > limit**2) return null;
  rectangles.sort((a,b) => Math.max(b.width,b.height)-Math.max(a.width,a.height) || b.height-a.height || b.width-a.width);
  for (let side=SWATCH; side<=limit; side*=2) {
    if (side < floor || side**2 < area) continue;
    for (const [width,height] of [[side,side/2],[side/2,side],[side,side]]) {
      if (width*height < area || rectangles.some(r => r.width>width || r.height>height)) continue;
      if (pack(rectangles,width,height)) return {width,height,rectangles};
    }
  }
  return null;
}

function layout(charts, density, limit, floor) {
  const rectangles = [];
  let largeArea = 0;
  // Reject impossible layouts before sampling any of the small charts.
  for (const chart of charts) {
    const spanX = (chart.box[2]-chart.box[0])*density, spanY = (chart.box[3]-chart.box[1])*density;
    chart.rect = null;
    if (chart.plain || Math.max(spanX,spanY) < 3 || chart.faces.every(face => !face.area)) continue;
    const width = Math.ceil(spanX)+2*BORDER+1, height = Math.ceil(spanY)+2*BORDER+1;
    largeArea += width*height;
    if (width > limit || height > limit || largeArea > limit**2) return null;
    chart.rect = {width,height,chart};
    rectangles.push(chart.rect);
  }
  // Large charts sort ahead of all swatches. If that prefix cannot fit any
  // candidate atlas, adding swatches cannot make the skyline pack succeed.
  const large = rectangles.length ? fitRectangles(rectangles,limit,floor) : null;
  if (rectangles.length && !large) return null;
  const swatches = new Map();
  const release = sourceLifetime(charts);
  function swatch(value) {
    const key = value.join(',');
    if (!swatches.has(key)) {
      const rect = {width:SWATCH,height:SWATCH,value};
      swatches.set(key,rect); rectangles.push(rect);
    }
    return swatches.get(key);
  }
  for (const chart of charts) {
    chart.rect ||= swatch(chart.plain || averageChart(chart,density));
    release(chart);
  }
  return swatches.size ? fitRectangles(rectangles,limit,floor) : large;
}

function pyramid(map, slot) {
  const normal = slot === 3, {width,height} = map;
  if (!pyramids.has(map)) pyramids.set(map,{});
  const variants = pyramids.get(map);
  const variant = normal ? 'vector' : 'linear';
  if (variants[variant]) return variants[variant];
  const first = new Float32Array(width*height*3);
  const {pixels} = map;
  for (let i=0; i<width*height; i++) {
    for (let c=0; c<3; c++) {
      const value = pixels[4*i+c]/255;
      first[3*i+c] = normal ? value*2-1 : map.srgb ? linear(value) : value;
    }
  }
  const levels = [{width,height,data:first}];
  while (levels.at(-1).width>1 || levels.at(-1).height>1) levels.push(downsample(levels.at(-1),3));
  return variants[variant] = levels;
}

function downsample({width,height,data,mask}, channels) {
  const w = Math.ceil(width/2), h = Math.ceil(height/2);
  const values = new Float32Array(w*h*channels), weights = mask && new Uint8Array(w*h);
  for (let y=0; y<h; y++) for (let x=0; x<w; x++) {
    const target = y*w+x;
    let count = 0;
    for (let j=2*y; j<Math.min(2*y+2,height); j++) for (let i=2*x; i<Math.min(2*x+2,width); i++) {
      const source = j*width+i;
      if (mask && !mask[source]) continue;
      count++;
      for (let c=0; c<channels; c++) values[target*channels+c] += data[source*channels+c];
    }
    if (count) {
      if (weights) weights[target] = 1;
      for (let c=0; c<channels; c++) values[target*channels+c] /= count;
    }
  }
  return {width:w,height:h,data:values,mask:weights};
}

function wrap(index,size,mode) {
  if (mode === 1000) return ((index%size)+size)%size;
  if (mode === 1002) {
    const i = ((index%(2*size))+2*size)%(2*size);
    return i < size ? i : 2*size-1-i;
  }
  return clamp(index,0,size-1);
}

function sampler(part, face, slot, density) {
  const map = part.maps[slot];
  if (!map) return null;
  const {matrix:m, flipY, width, height} = map;
  const source = part.uvs[map.channel];
  const uv = face.indices.map(index => {
    const u = source[index*2], v = source[index*2+1];
    return [m[0]*u+m[3]*v+m[6],m[1]*u+m[4]*v+m[7]];
  });
  const [a,b,c] = face.uv;
  const area = orient(a,b,c);
  const d1 = sub(uv[1],uv[0]), d2 = sub(uv[2],uv[0]);
  const row = i => Math.hypot(width*(d1[0]*i[0]+d2[0]*i[1]),height*(d1[1]*i[0]+d2[1]*i[1]));
  const levels = pyramid(map,slot);
  const footprint = Math.max(row([c[1]-a[1],a[1]-b[1]]),row([a[0]-c[0],b[0]-a[0]])) / (Math.abs(area)*density);
  const level = clamp(Math.log2(footprint) || 0,0,levels.length-1);
  const low = Math.floor(level), high = Math.ceil(level);
  function bilinear(image,u,v,channel) {
    const x = u*image.width-.5, y = v*image.height-.5;
    const left = Math.floor(x), top = Math.floor(y), tx = x-left, ty = y-top;
    const x0 = wrap(left,image.width,map.wrapS), x1 = wrap(left+1,image.width,map.wrapS);
    const y0 = wrap(top,image.height,map.wrapT)*image.width, y1 = wrap(top+1,image.height,map.wrapT)*image.width;
    const at = (x,y) => image.data[(x+y)*3+channel];
    return lerp(lerp(at(x0,y0),at(x1,y0),tx),lerp(at(x0,y1),at(x1,y1),tx),ty);
  }
  return {uv, read(weight,channel) {
    const u = uv[0][0]*weight[0]+uv[1][0]*weight[1]+uv[2][0]*weight[2];
    const v = uv[0][1]*weight[0]+uv[1][1]*weight[1]+uv[2][1]*weight[2];
    const y = flipY ? 1-v : v;
    const value = bilinear(levels[low],u,y,channel);
    return low === high ? value : lerp(value,bilinear(levels[high],u,y,channel),level-low);
  }};
}

function shade(part, face, density, normals, atlasUV) {
  const [color,roughness,metalness,normal] = part.maps.map((_,slot) =>
    slot !== 3 || normals ? sampler(part,face,slot,density) : null);
  const toNormal = normal && normalTransfer(part,face,normal,atlasUV);
  return weight => {
    const rgb = colourAt(part,face,weight);
    if (color) for (let c=0; c<3; c++) rgb[c] *= color.read(weight,c);
    rgb.push(part.roughness*(roughness ? roughness.read(weight,1) : 1),
      part.metalness*(metalness ? metalness.read(weight,2) : 1));
    if (normals) rgb.push(...(toNormal ? toNormal(weight) : [0,0,1]));
    return rgb;
  };
}

function averageChart(chart,density) {
  const sum = [0,0,0,0,0];
  let area = 0;
  for (const face of chart.faces) {
    const sample = shade(chart.part,face,density,false);
    const n = 5, count = n*n, faceArea = face.area || EPS;
    // Centroids of equal-area subtriangles integrate vertex colours exactly.
    for (let i=0; i<n; i++) for (let j=0; j<n-i; j++) {
      const add = offset => {
        const a = (i+offset)/n, b = (j+offset)/n, value = sample([1-a-b,a,b]);
        for (let c=0; c<5; c++) sum[c] += value[c]*faceArea/count;
      };
      add(1/3); if (i+j < n-1) add(2/3);
    }
    area += faceArea;
  }
  return sum.map(value => value/area);
}

function tangentFrame(e,uv,n) {
  const a = cross(e[1],n), b = cross(n,e[0]), du = sub(uv[1],uv[0]), dv = sub(uv[2],uv[0]);
  const t = a.map((value,i) => value*du[0]+b[i]*dv[0]);
  const bitangent = a.map((value,i) => value*du[1]+b[i]*dv[1]);
  const magnitude = Math.sqrt(Math.max(dot(t,t),dot(bitangent,bitangent))) || 1;
  return [t.map(x => x/magnitude),bitangent.map(x => x/magnitude)];
}

function normalTransfer(part, face, sampler, atlasUV) {
  const normals = face.indices.map(i => part.flat ? face.normal : vector(part.normal,i,3));
  const tangents = part.tangent && face.indices.map(i => vector(part.tangent,i,4));
  const scale = part.normalScale;
  const interpolate = (vectors, weight, c) => vectors[0][c]*weight[0]+vectors[1][c]*weight[1]+vectors[2][c]*weight[2];
  return weight => {
    const n = unit([0,1,2].map(c => interpolate(normals,weight,c)));
    let source;
    if (tangents) {
      const t = unit([0,1,2].map(c => interpolate(tangents,weight,c)));
      const bitangents = tangents.map((t,i) => unit(cross(normals[i],t)).map(x => x*t[3]));
      source = [t,unit([0,1,2].map(c => interpolate(bitangents,weight,c)))];
    } else source = tangentFrame(face.e,sampler.uv,n);
    const decoded = [sampler.read(weight,0)*scale[0],sampler.read(weight,1)*scale[1],sampler.read(weight,2)];
    const world = n.map((value,i) => decoded[0]*source[0][i]+decoded[1]*source[1][i]+decoded[2]*value);
    const [t,b] = tangentFrame(face.e,atlasUV,n);
    const bxN = cross(b,n), nxT = cross(n,t), txB = cross(t,b);
    const determinant = dot(t,bxN);
    if (Math.abs(determinant) < EPS) return [0,0,1];
    return unit([dot(world,bxN)/determinant,dot(world,nxT)/determinant,dot(world,txB)/determinant]);
  };
}

function nearest(a,b,c,x,y) {
  const point = [x,y], area = orient(a,b,c);
  if (Math.abs(area) > EPS) {
    const u = orient(b,c,point)/area, v = orient(c,a,point)/area, w = 1-u-v;
    if (Math.min(u,v,w) >= -EPS) return {distance:0,weight:[u,v,w]};
  }
  const points = [a,b,c];
  let distance = Infinity, weight;
  for (let i=0; i<3; i++) {
    const j = (i+1)%3, p = points[i], q = points[j], dx = q[0]-p[0], dy = q[1]-p[1];
    const t = clamp(((x-p[0])*dx+(y-p[1])*dy)/(dx*dx+dy*dy || 1),0,1);
    const d = (x-p[0]-dx*t)**2+(y-p[1]-dy*t)**2;
    if (d < distance) { distance = d; weight = [0,0,0]; weight[i] = 1-t; weight[j] = t; }
  }
  return {distance,weight};
}

function fillImage({width,height,rectangles}, density, normals, charts, releaseSources) {
  const release = sourceLifetime(charts,releaseSources);
  // Layout already sampled these charts to make their shared swatches.
  for (const chart of charts) if (chart.rect.value) release(chart);
  const channels = normals ? 8 : 5;
  const data = new Float32Array(width*height*channels), mask = new Uint8Array(width*height);
  const distances = new Float32Array(width*height).fill(Infinity);
  const put = (x,y,value,distance) => {
    const i = y*width+x;
    data.set(value,i*channels); mask[i] = 1; distances[i] = distance;
  };
  for (const rect of rectangles) {
    if (rect.value) {
      const value = normals ? [...rect.value,0,0,1] : rect.value;
      for (let y=rect.y; y<rect.y+rect.height; y++) for (let x=rect.x; x<rect.x+rect.width; x++) put(x,y,value,0);
      continue;
    }
    const chart = rect.chart;
    for (const face of chart.faces) {
      const points = face.uv.map(([u,v]) => [
        rect.x+BORDER+.5+(u-chart.box[0])*density,rect.y+BORDER+.5+(v-chart.box[1])*density,
      ]);
      face.texels = points;
      const [x0,y0,x1,y1] = bounds(points);
      const sample = shade(chart.part,face,density,normals,points.map(([x,y]) => [x/width,y/height]));
      for (let y=Math.max(rect.y,Math.floor(y0-BORDER)); y<Math.min(rect.y+rect.height,Math.ceil(y1+BORDER)); y++) {
        for (let x=Math.max(rect.x,Math.floor(x0-BORDER)); x<Math.min(rect.x+rect.width,Math.ceil(x1+BORDER)); x++) {
          const {weight,distance} = nearest(...points,x+.5,y+.5);
          if (distance <= BORDER**2 && distance < distances[y*width+x]) put(x,y,sample(weight),distance);
        }
      }
    }
    release(chart);
  }
  // Pull a weighted pyramid of covered texels, then push colours into holes.
  const levels = [{width,height,data,mask}];
  while (levels.at(-1).width>1 || levels.at(-1).height>1) levels.push(downsample(levels.at(-1),channels));
  for (let i=levels.length-2; i>=0; i--) {
    const level = levels[i], parent = levels[i+1];
    for (let y=0; y<level.height; y++) for (let x=0; x<level.width; x++) {
      const to = y*level.width+x;
      if (level.mask[to]) continue;
      const from = (Math.floor(y/2)*parent.width+Math.floor(x/2))*channels;
      for (let c=0; c<5; c++) level.data[to*channels+c] = parent.data[from+c];
      if (normals) level.data[to*channels+7] = 1;
    }
  }
  const rgb = new Uint8Array(width*height*4), nrm = normals && new Uint8Array(rgb.length);
  const min = [Infinity,Infinity], max = [-Infinity,-Infinity];
  for (let i=0; i<width*height; i++) {
    const at = i*channels;
    for (let c=0; c<3; c++) rgb[i*4+c] = byte(srgb(data[at+c]));
    rgb[i*4+3] = 255;
    if (nrm) {
      const n = unit(vector(data.subarray(at+5,at+8),0,3));
      for (let c=0; c<3; c++) nrm[i*4+c] = byte(.5*n[c]+.5);
      nrm[i*4+3] = 255;
    }
    for (let c=0; c<2; c++) { min[c] = Math.min(min[c],data[at+3+c]); max[c] = Math.max(max[c],data[at+3+c]); }
  }
  const values = min.map((value,i) => (value+max[i])/2);
  const packed = max.some((value,i) => value-min[i] > 1/255) ? downsample({width,height,data},channels) : null;
  const rm = packed && new Uint8Array(packed.width*packed.height*4);
  if (rm) for (let i=0; i<packed.width*packed.height; i++) {
    rm[4*i+1] = byte(packed.data[i*channels+3]);
    rm[4*i+2] = byte(packed.data[i*channels+4]);
    rm[4*i+3] = 255;
  }
  return {color:{width,height,pixels:rgb}, normal:nrm ? {width,height,pixels:nrm} : null,
    roughMetal:rm ? {width:packed.width,height:packed.height,pixels:rm} : null, values};
}

function mergedGeometry(charts,width,height,normals) {
  const groups = new Map();
  for (const chart of charts) {
    const {part,rect} = chart;
    if (!groups.has(part.side)) groups.set(part.side,{position:[],normal:[],uv:[],index:[],side:part.side});
    const group = groups.get(part.side), vertices = new Map();
    const centre = [rect.x+2,rect.y+2];
    // A normal atlas uses derivative tangents. Give plain faces a real UV
    // triangle inside the swatch so GLSL never forms a degenerate frame.
    const swatchUV = normals ? [[-.75,-.75],[.75,-.75],[-.75,.75]].map(([u,v]) => [centre[0]+u,centre[1]+v]) : [centre,centre,centre];
    for (const [faceIndex,face] of chart.faces.entries()) for (let i=0; i<3; i++) {
      const vertex = face.indices[i], key = part.flat ? faceIndex*3+i : rect.value && normals ? vertex*3+i : vertex;
      if (!vertices.has(key)) {
        vertices.set(key,group.position.length/3);
        group.position.push(...vector(part.position,vertex,3));
        group.normal.push(...(part.flat ? face.normal : vector(part.normal,vertex,3)));
        const [u,v] = (rect.value ? swatchUV : face.texels)[i];
        group.uv.push(u/width,v/height);
      }
      group.index.push(vertices.get(key));
    }
  }
  return [...groups.values()].map(group => ({side:group.side,position:Float32Array.from(group.position),
    normal:Float32Array.from(group.normal),uv:Float32Array.from(group.uv),index:Uint32Array.from(group.index)}));
}

export function bakeLook({parts, density, maxSide, auto, autoSide = 1024}, {releaseSources = false} = {}) {
  const charts = [];
  for (const part of parts) {
    const faces = facesOf(part), plain = plainSwatch(part);
    if (!faces.length && releaseSources) part.maps.fill(null);
    if (plain) charts.push({part,faces,plain,box:[0,0,0,0]});
    else for (const chart of unwrap(faces,part)) charts.push(chart);
  }
  if (!charts.length) throw new Error('There are no opaque faces to merge.');
  const normals = parts.some(part => part.maps[3]);
  const side = 2**Math.floor(Math.log2(auto ? Math.min(maxSide,autoSide) : maxSide));
  if (!(side >= SWATCH) || !Number.isFinite(side)) throw new Error('The texture limit must be at least 4 texels.');
  let reached = density, packed;
  const step = auto ? 2**(-1/4) : .5;
  for (let i=0; i<(auto ? 4400 : 1100); i++) {
    packed = layout(charts,reached,side,SWATCH);
    if (packed) break;
    const next = reached * step;
    if (!next || next === reached) break;
    reached = next;
  }
  if (!packed) throw new Error('The look cannot fit its swatches within the texture limit.');
  return { ...fillImage(packed,reached,normals,charts,releaseSources), geometry:mergedGeometry(charts,packed.width,packed.height,normals),
    density:reached, halved:reached<density && (!auto || maxSide<autoSide) };
}

if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
  globalThis.onmessage = ({data}) => {
    try {
      const result = bakeLook(data,{releaseSources:true});
      const arrays = result.geometry.flatMap(group => [group.position,group.normal,group.uv,group.index]);
      for (const image of [result.color,result.normal,result.roughMetal]) if (image) arrays.push(image.pixels);
      globalThis.postMessage({result},arrays.map(array => array.buffer));
    } catch (error) { globalThis.postMessage({error:error.message}); }
  };
}
