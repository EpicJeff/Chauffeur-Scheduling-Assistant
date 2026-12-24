"""Old and current streaming fingerprints under the same Node process."""
from pathlib import Path
import sys

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {fingerprint, authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
const encoder = new TextEncoder();
function reference() {
  let a=0x811c9dc5,b=0x9e3779b9,c=0x85ebca6b,d=0xc2b2ae35;
  return {
    add(value) {
      if (typeof value==='string' && /^[\x00-\x7f]*$/.test(value)) {
        for (let i=0;i<value.length;i++) {
          const x=value.charCodeAt(i);
          a=Math.imul(a^x,0x01000193); b=Math.imul(b^x,0x01000195);
          c=Math.imul(c^x,0x01000197); d=Math.imul(d^x,0x01000199);
        }
        return;
      }
      const bytes=typeof value==='string' ? encoder.encode(value) : new Uint8Array(value.buffer,value.byteOffset,value.byteLength);
      for (let i=0;i<bytes.length;i++) {
        const x=bytes[i];
        a=Math.imul(a^x,0x01000193); b=Math.imul(b^x,0x01000195);
        c=Math.imul(c^x,0x01000197); d=Math.imul(d^x,0x01000199);
      }
    },
    key:()=>[a,b,c,d].map(x=>(x>>>0).toString(16).padStart(8,'0')).join(''),
  };
}
const hash = (factory, inputs) => {
  const h = factory();
  for (const input of inputs) h.add(input);
  return h.key();
};
const bytes = new Uint8Array(136);
let seed = 13579;
const random = () => seed = (Math.imul(seed,1664525)+1013904223)>>>0;
for (let i=0;i<bytes.length;i++) bytes[i]=random()>>>24;
const names = ['Int8Array','Uint8Array','Uint8ClampedArray','Int16Array','Uint16Array','Float16Array',
  'Int32Array','Uint32Array','Float32Array','Float64Array','BigInt64Array','BigUint64Array'];
const views=names.filter(name=>globalThis[name]).flatMap(name=>{
  const View=globalThis[name], offset=View.BYTES_PER_ELEMENT;
  return [new View(bytes.buffer,offset,15),new View(bytes.buffer,offset,0)];
});
const plan = authoredGeometry({buildings:[{id:'entry',levels:[{id:'L1',outline:[[0,0],[5,0],[5,8],[0,8]]}]}],
  site:{lot:[[0,0],[10,0],[10,10],[0,10]]}});
await test('geometry fingerprint retains the original byte stream', () => {
  const inputs=['','0123456789abcdef','\x00\x7f','café 🙂','\uD800','\uDC00',plan,
    ...views,new DataView(bytes.buffer,3,19),Buffer.from(bytes.buffer,17,21)];
  assert.equal(hash(fingerprint,[]),hash(reference,[]));
  for (const value of inputs) assert.equal(hash(fingerprint,[value]),hash(reference,[value]));
  assert.equal(hash(fingerprint,inputs),hash(reference,inputs));
  for (let i=0;i<=bytes.length;i++)
    assert.equal(hash(fingerprint,[bytes.subarray(0,i),bytes.subarray(i)]),hash(reference,[bytes]));
  for(let i=0;i<128;i++) {
    const stream=Array.from({length:20},(_,p)=>{
      const value=random(), start=value%64;
      return p%2 ? bytes.subarray(start,start+(value>>>12)%32) : String.fromCharCode(value&65535,value>>>16);
    });
    assert.equal(hash(fingerprint,stream),hash(reference,stream));
  }
});
await test('mixed chart input benchmark retains the original fingerprint', () => {
  const address=bytes.subarray(8,56), rank=bytes.subarray(3,5);
  const batch=[plan,...Array.from({length:1200},()=>['374b509ced3a7ee2f8082e13fcfc2c28',rank,address]).flat()];
  const run = factory => {
    const start=performance.now();
    let key;
    for(let i=0;i<250;i++) key=hash(factory,batch);
    return [key,performance.now()-start];
  };
  run(reference);run(fingerprint);
  const times=[[],[]];
  for(let i=0;i<4;i++) {
    const [a,b]=(i%2 ? [fingerprint,reference] : [reference,fingerprint]).map(run);
    assert.equal(a[0],b[0]);
    times[i%2].push(a[1]);times[1-i%2].push(b[1]);
  }
  console.log('  fingerprint baseline ms: '+times[0].map(n=>n.toFixed(1)).join(', '));
  console.log('  fingerprint current ms: '+times[1].map(n=>n.toFixed(1)).join(', '));
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
