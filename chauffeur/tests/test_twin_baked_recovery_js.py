"""Fake-clock recovery checks, without a browser or WebGL."""
import subprocess
import tempfile
from pathlib import Path

SCRIPT = r"""
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {createBakedRecovery,clearBakedCrash}=await import(pathToFileURL(process.argv[2]));
const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
function harness({standalone=true,choice='baked',href='http://test/house/twin?tier=baked',storage}={}) {
 let at=0,seq=0,reloads=[],data=new Map(),timers=new Map();
 storage ||= ()=>({getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)});
 const r=createBakedRecovery({enabled:true,standalone,choice,storage,location:{href,assign:u=>reloads.push(u)},setTimer:(f,ms)=>{timers.set(++seq,{f,at:at+ms});return seq;},clearTimer:k=>timers.delete(k)});
 return {r,data,storage,reloads,async tick(ms){at+=ms;for(const [k,t]of [...timers])if(t.at<=at){timers.delete(k);t.f();}await flush();}};
}
for(const storage of [undefined,()=>undefined,()=>{throw Error('blocked');}]) {
 const h=harness({storage});let finish;const saving=new Promise(r=>finish=r);let released=0;
 assert(h.r.lost({baked:true,panel:true,save:()=>saving,release:()=>released++}));assert(h.r.blocked);assert.equal(released,1);
 await h.tick(3000);assert.equal(h.reloads.length,0);finish();await flush();assert.equal(h.reloads.length,1);
 const next=harness({href:h.reloads[0],storage:h.storage});assert(next.r.blocked);assert(next.r.panelStopped);assert(!new URL(h.reloads[0]).searchParams.has('paneltest'));
 assert.equal(next.r.lost({baked:false}),false);await next.tick(20000);assert.equal(next.reloads.length,0);
 const repeat=harness({href:'http://test/house/twin?tier=baked&paneltest=1',storage:h.storage});assert.equal(repeat.r.blocked,false);
}
let h=harness();h.r.lost({baked:true,save:()=>new Promise(()=>{})});await h.tick(14999);assert.equal(h.reloads.length,0);await h.tick(1);assert.equal(h.reloads.length,1);
h=harness({standalone:false});h.r.lost({baked:true});await h.tick(200000);assert.equal(h.reloads.length,0);
let href='http://test/house/twin?tier=baked&twincrash=0';
for(let i=0;i<4;i++){h=harness({href,storage:()=>{throw Error('blocked');}});assert(h.r.refused());await h.tick(129999);assert.equal(h.reloads.length,0);await h.tick(1);assert.equal(h.reloads.length,i<3?1:0);if(i<3)href=h.reloads[0];}
h=harness();h.r.lost({baked:true});await flush();await h.tick(2999);assert.equal(h.reloads.length,0);await h.tick(1);assert.equal(h.reloads.length,1);clearBakedCrash(h.storage);assert.equal(h.data.size,0);
console.log('PASS crash mark, storage failures, repeat tests, save deadlines, embedded isolation, Low loss, capped retries');
"""
ENTRY = r"""
const marks=new Map();globalThis.sessionStorage={getItem:k=>marks.get(k),setItem:(k,v)=>marks.set(k,v),removeItem:k=>marks.delete(k)};
location.search='?tier=baked';location.href='http://test/house/twin?tier=baked';
const messages=[];
const v=await mount({viewer:true,bake:false,bakedStatus:m=>messages.push(m)});
assert.equal(v.tier,'baked');
fire(v.renderer3.domElement,'webglcontextlost',{preventDefault(){}});
assert.equal(v.tier,'low');assert.equal(v.bakedViewer,null);assert(marks.size);
fire(v.renderer3.domElement,'webglcontextrestored');await v.refreshBaked?.();
assert.equal(v.bakedViewer,null);assert.equal(v.tier,'low');
fire(v.renderer3.domElement,'webglcontextlost',{preventDefault(){}});
assert.match(messages.at(-1),/ran out of graphics resources/);v.dispose();
const suppressed=await mount({viewer:true,bake:false,qualityStorage:'baked'});assert.equal(suppressed.tier,'low');suppressed.dispose();
const {pickTier}=await import(file('static/twin/twin_tiers.js'));
for(const quality of ['high','medium','low','automatic']) {
 location.search='';location.href='http://test/house/twin';const text=[];
 const chosen=await mount({viewer:true,bake:false,qualityStorage:quality,bakedStatus:m=>text.push(m)});
 assert.equal(chosen.tier,quality==='automatic'?pickTier(new URLSearchParams()):quality,'crash suppression is confined to Baked');
 assert(!text.some(m=>m.includes('ran out of graphics resources')));chosen.dispose();
}
location.search='?tier=baked';location.href='http://test/house/twin?tier=baked';
marks.clear();const drawnView=await mount({viewer:true,bake:false});await drawnView.refreshBaked();globalThis.switchBakedLook(true);assert(drawnView.bakedViewer.displayed);fire(drawnView.renderer3.domElement,'webglcontextlost',{preventDefault(){}});assert.equal(drawnView.bakedViewer,null);fire(drawnView.renderer3.domElement,'webglcontextrestored');assert.equal(drawnView.tier,'low');drawnView.dispose();
const ed=await mount({viewer:true,tier:'low',bake:false},'editor-shell');assert.equal(ed.tier,'low');ed.dispose();
const oldContext=Element.prototype.getContext, oldTimer=globalThis.setTimeout, delays=[];
Element.prototype.getContext=()=>null;globalThis.setTimeout=(fn,ms)=>{delays.push(ms);return 0;};
try{const refused=await mount({viewer:true,standalone:true,bake:false,bakedStatus:m=>messages.push(m)});assert(refused.graphicsRefused);assert.equal(delays.at(-1),130000);assert.equal(messages.at(-1),'The graphics chip is restarting. This page will try again in 2 minutes.');}finally{Element.prototype.getContext=oldContext;globalThis.setTimeout=oldTimer;}
// Runner mounts pass bakedRecovery:false: prior crash marks are ignored, context loss
// releases bakedViewer without writing sessionStorage, and later cooks still get Baked.
marks.set('chauffeur.twin.baked-crash',JSON.stringify({crashed:true,retries:0,panel:false}));
const runner1=await mount({viewer:true,viewerTier:'baked',bake:false,bakedRecovery:false});
await runner1.refreshBaked();
assert.equal(runner1.tier,'baked');assert(runner1.bakedViewer,'bakedRecovery:false ignores prior crash mark');
marks.clear();
fire(runner1.renderer3.domElement,'webglcontextlost',{preventDefault(){}});
assert.equal(marks.size,0,'bakedRecovery:false must not persist crash mark');
assert.equal(runner1.bakedViewer,null,'context loss during cook still releases bakedViewer');
runner1.dispose();
const runner2=await mount({viewer:true,viewerTier:'baked',bake:false,bakedRecovery:false});
await runner2.refreshBaked();
assert.equal(runner2.tier,'baked');assert(runner2.bakedViewer,'subsequent cook still gets bakedViewer');
runner2.dispose();
console.log('PASS real mount loss during Baked loading, embedded restore, second Low loss, stored/URL suppression and editor isolation');
"""
if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / 'recovery.mjs'
        script.write_text(SCRIPT, encoding='utf-8')
        result = subprocess.run(['node', str(script), str(Path(__file__).resolve().parents[1] / 'static/twin/baked_recovery.js')], capture_output=True, text=True)
        print(result.stdout + result.stderr)
        if result.returncode: raise SystemExit(result.returncode)
    from test_twin_baked_viewer_js import MOUNT
    from twin_editor_dom import PRELUDE, run_node
    import sys
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from services.twin_library import kit
    from tools.demo_seed import demo_plan
    prefix = MOUNT[:MOUNT.index('const importedBaked')]
    code, output = run_node(PRELUDE + prefix + ENTRY, {'root':root.as_posix(), 'plan':demo_plan(), 'kit':kit('modern_farmhouse')}, timeout=180)
    print(output)
    raise SystemExit(code)
