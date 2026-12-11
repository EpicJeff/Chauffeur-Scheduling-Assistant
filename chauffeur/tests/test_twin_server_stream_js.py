"""Two independent module instances simulate tabs sharing a browser lock/channel."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const sources=[],channels=[],locks=[];let held=false;
globalThis.EventSource=class{constructor(url){this.url=url;sources.push(this);}close(){this.closed=true;}};
globalThis.BroadcastChannel=class{constructor(name){this.name=name;channels.push(this);}postMessage(data){for(const c of channels)if(c!==this&&!c.closed)c.onmessage?.({data});}close(){this.closed=true;}};
Object.defineProperty(globalThis,'navigator',{configurable:true,value:{locks:{request(name,{signal},fn){return new Promise(resolve=>{
 const run=()=>{if(signal.aborted){resolve();return;}if(held){locks.push(run);return;}held=true;Promise.resolve(fn()).finally(()=>{held=false;resolve();locks.shift()?.();});};run();
});}}}});
let timers=new Map(),id=0;globalThis.setTimeout=(fn,delay)=>{timers.set(++id,{fn,delay});return id;};globalThis.clearTimeout=id=>timers.delete(id);
const advance=delay=>{for(const [i,t]of [...timers])if(t.delay===delay){timers.delete(i);t.fn();}};
const docA=new EventTarget(),docB=new EventTarget();let a=0,b=0,updatesA=0,updatesB=0;
docA.addEventListener('chf-twin-update',()=>a++);docB.addEventListener('chf-twin-update',()=>b++);
docA.addEventListener('chf-server-update',()=>updatesA++);docB.addEventListener('chf-server-update',()=>updatesB++);
const {shareServerStream}=await import(file('static/twin/server_stream.js')+'?tab=a');
const {shareServerStream:shareB}=await import(file('static/twin/server_stream.js')+'?tab=b');
const stopA=shareServerStream({doc:docA,panel:false}),stopB=shareB({doc:docB,panel:false});
assert.equal(sources.length,1,'one holder across two tabs');
sources[0].onerror?.();sources[0].onopen?.();advance(400);assert.equal(a+b,0,'first open does not trigger a plan check, even after an initial connection error');
sources[0].onerror?.();sources[0].onopen?.();advance(400);
assert.equal(a,1,'reconnect checks the holder');assert.equal(b,1,'reconnect checks followers too');
sources[0].onopen?.();advance(400);assert.equal(a,1,'open without another error does not repeat');
a=0;b=0;
for(let i=0;i<4;i++)sources[0].onmessage({data:'twin'});
assert.equal(a+b,0);advance(400);assert.equal(a,1);assert.equal(b,1);
sources[0].onmessage({data:'update'});advance(400);assert.equal(updatesA+updatesB,0);advance(1500);assert.equal(updatesA,1);assert.equal(updatesB,1);
stopA();await new Promise(r=>setImmediate(r));assert.equal(sources.length,2,'follower takes over');assert.ok(sources[0].closed);
sources[1].onmessage({data:'twin'});advance(400);assert.equal(b,2);stopB();await new Promise(r=>setImmediate(r));
// Panels already have nav's stream and must not open another.
const stopPanel=shareServerStream({doc:docA,panel:true});assert.equal(sources.length,2);stopPanel();
// Fallback browsers share within a page and keep serving the remaining user.
delete navigator.locks;const fallbackA=shareServerStream({doc:docA,panel:false}),fallbackB=shareServerStream({doc:docA,panel:false});
assert.equal(sources.length,3);fallbackA();sources[2].onmessage({data:'twin'});advance(400);assert.equal(a,2);fallbackB();assert.ok(sources[2].closed);
// Execute the actual nav panel holder's message handler too.
globalThis.document=docA;window.chfAuthUrl=url=>url;
new Function('isPanel','apiBase',input.panelScript)(true,'/');
const nav=sources.at(-1),before=a,beforeUpdate=updatesA;
for(let i=0;i<4;i++)nav.onmessage({data:'twin'});advance(400);assert.equal(a,before+1);assert.equal(updatesA,beforeUpdate);
nav.onmessage({data:'update'});advance(1500);assert.equal(updatesA,beforeUpdate+1);
console.log('PASS shared stream');
"""

if __name__ == '__main__':
    nav = (ROOT / 'templates/nav.html').read_text(encoding='utf-8')
    start = nav.index("if (isPanel && typeof EventSource !== 'undefined')")
    end = nav.index('\n        }', start) + len('\n        }')
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix(), 'panelScript': nav[start:end]})
    print(output)
    raise SystemExit(code)
