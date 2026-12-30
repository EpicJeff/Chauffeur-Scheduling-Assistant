// Opt-in diagnostics for one context. Only calls already made by the page are
// observed: do not query the driver, wait on it, or keep shader source strings.
export const BLOCK_CALLS = [
  'compileShader','linkProgram','getProgramParameter','getShaderParameter','getProgramInfoLog','getShaderInfoLog',
  'getActiveUniform','getActiveAttrib','getUniformLocation','getAttribLocation','useProgram',
  'texImage2D','texSubImage2D','texImage3D','texSubImage3D','compressedTexImage2D','compressedTexSubImage2D',
  'compressedTexImage3D','compressedTexSubImage3D','texStorage2D','texStorage3D','generateMipmap','bufferData','bufferSubData',
  'drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced','drawRangeElements','clear',
  'readPixels','getBufferSubData','clientWaitSync','getSyncParameter','getQueryParameter','getParameter','getError',
  'finish','flush','checkFramebufferStatus',
];
const UPLOADS = new Set(BLOCK_CALLS.slice(11,24));
const NAMED_PROGRAM = new Set(['linkProgram','getProgramParameter','getProgramInfoLog','getActiveUniform',
  'getActiveAttrib','getUniformLocation','getAttribLocation','useProgram']);
const clean = (value, limit) => String(value ?? '').replace(/[^\x20-\x7e]/g,'').replace(/(?:\S*:)?\/\/\S*/g,'').slice(0,limit);
function hash(source) {
  let h = 2166136261;
  for (let i=0;i<source.length;i++) h = Math.imul(h ^ source.charCodeAt(i),16777619);
  return (h >>> 0).toString(16).padStart(8,'0');
}
function longest(rows, row, limit) {
  if (rows.length < limit) { rows.push(row); return; }
  let shortest = 0;
  for (let i=1;i<rows.length;i++) if (rows[i].ms < rows[shortest].ms) shortest=i;
  if (row.ms > rows[shortest].ms) rows[shortest]=row;
}
// Estimate submitted bytes without inspecting or copying pixel/array contents.
function uploadBytes(call, a) {
  if (call === 'bufferData' && typeof a[1] === 'number') return Math.max(0,a[1]);
  let data, offset=0, length;
  if (call === 'bufferData' || call === 'bufferSubData') {
    const i=call === 'bufferData' ? 1 : 2;
    data=a[i]; offset=a[i+2] || 0; length=a[i+3];
    // bufferSubData has no usage argument.
    if (call === 'bufferSubData') { offset=a[3] || 0; length=a[4]; }
  } else if (call.startsWith('compressed')) {
    const i=call === 'compressedTexImage2D' ? 6 : call === 'compressedTexSubImage2D' ? 7
      : call === 'compressedTexImage3D' ? 7 : 9;
    data=a[i]; offset=a[i+1] || 0; length=a[i+2];
  } else if (call === 'texImage2D') { data=a[a.length < 9 ? 5 : 8]; offset=a[9] || 0; }
  else if (call === 'texSubImage2D') { data=a[a.length < 9 ? 6 : 8]; offset=a[9] || 0; }
  else if (call === 'texImage3D') { data=a[9]; offset=a[10] || 0; }
  else if (call === 'texSubImage3D') { data=a[10]; offset=a[11] || 0; }
  if (ArrayBuffer.isView(data)) {
    const unit=data.BYTES_PER_ELEMENT || 1;
    return Math.max(0,Math.min(data.byteLength-offset*unit,length ? length*unit : Infinity));
  }
  if (data instanceof ArrayBuffer) return data.byteLength;
  if (data && typeof data === 'object') {
    const width=data.videoWidth || data.naturalWidth || data.width;
    const height=data.videoHeight || data.naturalHeight || data.height;
    if (Number.isFinite(width) && Number.isFinite(height)) return width*height*4;
  }
  // Storage/allocation sizes whose format is not known are counted as zero.
  return 0;
}

export function createBlockRecorder(gl, {now = () => performance.now(), limitMs = 250} = {}) {
  const shaders = new WeakMap(), programs = new WeakMap(), undo = [], extensions = new WeakSet();
  const blocks = [], totals = new Map(), scripts = [], recent = [], first = [];
  let active = null, bytes = 0, uploads = 0, links = 0, blockedMs = 0, observer = null, restored = false;
  function program(p) {
    if (!p || typeof p !== 'object') return null;
    let value=programs.get(p);
    if (!value) { value={id:'',name:'',fragment_chars:0,vertex:null,fragment:null,linked:0,drawn:false}; programs.set(p,value); }
    return value;
  }
  function submitted(call, a, result, at) {
    if (call === 'createShader' && result) shaders.set(result,{type:a[0],hash:'',name:'',chars:0});
    else if (call === 'shaderSource') {
      const s=shaders.get(a[0]);
      if (s && typeof a[1] === 'string') {
        s.hash=hash(a[1]); s.chars=a[1].length;
        // An unnamed material leaves the name blank. Stay on that line, then
        // fall back to the kind of material.
        s.name=s.type === 35632 ? clean((a[1].match(/^[ \t]*#define[ \t]+SHADER_NAME[ \t]+([^\s][^\r\n]*)/m)
          || a[1].match(/^[ \t]*#define[ \t]+SHADER_TYPE[ \t]+([^\s][^\r\n]*)/m))?.[1]?.trim(),60) : '';
      }
    } else if (call === 'attachShader' || call === 'detachShader') {
      const p=program(a[0]), s=shaders.get(a[1]);
      if (p && s) p[s.type === 35633 ? 'vertex' : 'fragment']=call === 'attachShader' ? s : null;
    } else if (call === 'linkProgram') {
      const p=program(a[0]);
      if (!p) return;
      p.id=(p.vertex?.hash || '00000000')+(p.fragment?.hash || '00000000');
      p.name=p.fragment?.name || ''; p.fragment_chars=p.fragment?.chars || 0; p.linked=at; p.drawn=false;
      const index=recent.indexOf(p); if (index !== -1) recent.splice(index,1);
      recent.unshift(p); if (recent.length > 6) recent.pop(); links++;
    } else if (call === 'useProgram') active=program(a[0]);
    else if (call.startsWith('draw') || call.startsWith('multiDraw')) {
      // Ordinary draws only touch a flag. Allocate once on the first draw.
      if (active && !active.drawn) {
        active.drawn=true;
        if (first.length === 6) first.shift();
        first.push({id:active.id,name:active.name,at});
      }
    } else if (UPLOADS.has(call)) {
      uploads++; const size=uploadBytes(call,a); if (Number.isFinite(size) && size > 0) bytes+=size;
    } else if (call === 'getExtension' && a[0] === 'WEBGL_multi_draw' && result && !extensions.has(result)) {
      extensions.add(result);
      const names=new Set(); let object=result;
      while (object && object !== Object.prototype) {
        for (const name of Object.getOwnPropertyNames(object)) if (/^multiDraw[A-Za-z0-9_]*$/.test(name)) names.add(name);
        object=Object.getPrototypeOf(object);
      }
      for (const name of names) wrap(result,name,true);
    }
  }
  function block(call, a, at, ms) {
    const p=NAMED_PROGRAM.has(call) ? program(a[0]) : active;
    const row={at_ms:Math.max(0,at), ms, call, program:p?.id || '',
      recent_programs:recent.map(p=>({id:p.id,name:p.name,fragment_chars:p.fragment_chars,
        linked_ms_ago:Math.max(0,at-p.linked),drawn:p.drawn})),
      first_draws:first.filter(p=>at-p.at <= 10000).map(p=>({id:p.id,name:p.name})),
      upload_mb:bytes/1048576, uploads, links};
    longest(blocks,row,40); blockedMs+=ms;
    let total=totals.get(call);
    if (!total) { total={call,count:0,ms:0}; totals.set(call,total); }
    total.count++; total.ms+=ms;
    bytes=uploads=links=0; first.length=0;
  }
  function wrap(object, call, timed) {
    const original=object[call]; if (typeof original !== 'function') return;
    const descriptor=Object.getOwnPropertyDescriptor(object,call);
    const wrapped=function() {
      let at; try { at=now(); } catch {}
      let result, succeeded=false;
      try { result=Reflect.apply(original,this,arguments); succeeded=true; return result; }
      finally {
        // A recorder failure must never replace a driver's return or exception.
        try {
          const end=now();
          if (succeeded) submitted(call,arguments,result,at);
          if (timed && Number.isFinite(at) && Number.isFinite(end) && end-at >= limitMs) block(call,arguments,at,end-at);
        } catch {}
      }
    };
    Object.defineProperty(object,call,{configurable:true,writable:true,value:wrapped,enumerable:descriptor?.enumerable ?? false});
    undo.push(()=>{if(descriptor)Object.defineProperty(object,call,descriptor);else delete object[call];});
  }
  try {
    for (const call of BLOCK_CALLS) wrap(gl,call,true);
    for (const call of ['createShader','shaderSource','attachShader','detachShader','getExtension']) wrap(gl,call,false);
  } catch { for (const restore of undo.reverse()) { try { restore(); } catch {} } undo.length=0; }
  try {
    const types=globalThis.PerformanceObserver?.supportedEntryTypes || [];
    const type=types.includes('long-animation-frame') ? 'long-animation-frame' : types.includes('longtask') ? 'longtask' : null;
    if (type) {
      observer=new PerformanceObserver(list=>{
        try {
          for (const entry of list.getEntries()) {
            if (!Number.isFinite(entry.duration) || entry.duration < 1000) continue;
            const details=[];
            for (const script of entry.scripts || []) {
              const ms=script.duration;
              if (!Number.isFinite(ms) || ms < 0) continue;
              const file=String(script.sourceURL || '').split(/[?#]/,1)[0].split(/[\\/]/).pop();
              longest(details,{ms,name:clean(script.sourceFunctionName || script.invoker,60),file:clean(file,120).replace(/[:?#\\/]/g,''),
                at:Number.isFinite(script.sourceCharPosition) ? Math.max(0,script.sourceCharPosition) : 0},3);
            }
            longest(scripts,{at_ms:Number.isFinite(entry.startTime) ? Math.max(0,entry.startTime) : 0,ms:entry.duration,
              blocking_ms:Number.isFinite(entry.blockingDuration) ? Math.max(0,entry.blockingDuration) : 0,
              scripts:details.sort((a,b)=>b.ms-a.ms)},20);
          }
        } catch {}
      });
      observer.observe({type,buffered:true});
    }
  } catch { try { observer?.disconnect(); } catch {} observer=null; }
  return {
    get blockedMs() { return blockedMs; },
    snapshot() {
      return {gl:blocks.slice().sort((a,b)=>a.at_ms-b.at_ms),totals:[...totals.values()].map(row=>({...row})),
        script:scripts.slice().sort((a,b)=>a.at_ms-b.at_ms)};
    },
    restore() {
      if (restored) return; restored=true;
      try { observer?.disconnect(); } catch {}
      for (let i=undo.length-1;i>=0;i--) { try { undo[i](); } catch {} }
    },
  };
}
