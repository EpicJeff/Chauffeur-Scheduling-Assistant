"""Capture, one-shot auto style read and real drawer style controls under Node."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {readStyle,autoReadStyle}=await import(file('static/twin/neighbourhood/style_read.js'));
const {mountNeighbourhoodDrawer,styleText}=await import(file('static/twin/neighbourhood/drawer.js'));
const reply=(data,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data});
const profile={style:'Craftsman',source:'vision'};
const node=id=>document.getElementById('twin-neighbourhood-'+id);
const map={group:{parent:{}},data:{status:'ready'},async hiddenFor(fn){this.hidden=true;try{return await fn();}finally{this.hidden=false;}}};
const view=()=>({neighbourhood:map,neighbourhoodDrawer:{},async capture(cameras,w,h){assert.equal(map.hidden,true);assert.equal(w,1024);assert.equal(h,640);return cameras.map(()=> 'data:image/png;base64,AAAA');}});
let calls=[];
await readStyle(view(),map,{api:async(path,init)=>{calls.push([path,init]);return reply({running:true},202);}});
assert.equal(map.hidden,false);assert.equal(calls.length,1);
const body=JSON.parse(calls[0][1].body);assert.deepEqual(body.cameras,['front','porch','rear','top']);assert.deepEqual(body.renders,['AAAA','AAAA','AAAA','AAAA']);assert.ok(body.run.length>0&&body.run.length<=12);
for(const status of [400,409])await assert.rejects(readStyle(view(),map,{api:async()=>reply({detail:'Server detail'},status)}),e=>e.message==='Server detail'&&e.status===status);
for(const [kept,running,posts] of [[false,false,1],[true,false,0],[false,true,0]]){
 const v=view(),methods=[];const api=async(path,init)=>{methods.push(init?.method||'GET');return reply(init?{running:true}:{profile,kept,running});};
 await Promise.all([autoReadStyle(v,map,{api}),autoReadStyle(v,map,{api})]);await autoReadStyle(v,map,{api});
 assert.equal(methods.filter(m=>m==='POST').length,posts);assert.equal(methods.filter(m=>m==='GET').length,1);
}
const v=view();delete v.neighbourhoodDrawer;
let denied=0;const forbidden=async()=>{denied++;return reply({},403);};
await autoReadStyle(v,map,{api:forbidden});assert.equal(denied,0);
v.neighbourhoodDrawer={};await autoReadStyle(v,map,{api:forbidden});await autoReadStyle(v,map,{api:forbidden});assert.equal(denied,1);
await autoReadStyle(view(),map,{api:async()=>{throw Error('offline');}});
const unavailable=view();unavailable.neighbourhood.group.parent=null;await autoReadStyle(unavailable,map,{api:forbidden});assert.equal(denied,1);map.group.parent={};
const pendingView=view(),pendingMethods=[];
await autoReadStyle(pendingView,map,{api:async(path,init)=>{pendingMethods.push(init?.method||'GET');return reply(init?{running:true}:{profile:{style:'plan',source:'plan',reason:'Not read yet',pending:true},kept:false,running:false});}});
assert.deepEqual(pendingMethods,['GET','POST'],'pending plan profile still triggers automatic read');
assert.equal(styleText({profile}),'Style: Craftsman \u00b7 from the house');
assert.equal(styleText({profile:{style:'Ranch',source:'plan',reason:'No model key.'}}),'Style: Ranch \u00b7 from the plan (No model key.)');
assert.equal(styleText({running:true}),'Reading the house style\u2026');
// Own fake timers: prove the drawer polls at 3 seconds without waiting or
// letting a test write outside TEMP. Run its actual event handlers and awaits.
const realSetTimeout=globalThis.setTimeout,realClearTimeout=globalThis.clearTimeout,timers=new Map();let timerId=0;
globalThis.setTimeout=(fn,ms)=>{if(ms===0)return realSetTimeout(fn,ms);const id=++timerId;timers.set(id,{fn:()=>{timers.delete(id);return fn();},ms});return id;};globalThis.clearTimeout=id=>{if(!timers.delete(id))realClearTimeout(id);};
try {
 let running=false,releaseCapture,gets=0,posts=0,status=200,mapWrites=[];
 const v=view();v.capture=()=>new Promise(resolve=>releaseCapture=resolve);
 const api=async(path,init)=>{
  if(path.endsWith('/style')){if(init){posts++;running=true;return reply({running:true},202);}gets++;return reply({profile,kept:true,running},status);}
  if(init)mapWrites.push([path,init]);
  return reply({status:'ready',missing:[],frame:{shift_ft:[0,0]}});
 };
 const drawer=mountNeighbourhoodDrawer(v,{api});v.neighbourhoodDrawer=drawer;
 assert.equal(node('restyle').disabled,true,'no map');await drawer.reload();assert.equal(node('restyle').disabled,false);
 map.group.parent=null;document.dispatchEvent(new CustomEvent('twinneighbourhoodchange'));assert.equal(node('restyle').disabled,true);
 await click(node('restyle'));assert.equal(releaseCapture,undefined,'no capture before first group mount');
 map.group.parent={};document.dispatchEvent(new CustomEvent('twinneighbourhoodchange'));assert.equal(node('restyle').disabled,false);
 const pending=click(node('restyle'));assert.equal(node('restyle').disabled,true);assert.equal(node('refresh').disabled,true);assert.equal(node('style').textContent,'Reading the house style\u2026');
 for(const id of ['refresh','save','reset'])await click(node(id));assert.equal(mapWrites.length,0,'map writes blocked while capturing');
 releaseCapture(['data:image/png;base64,AAAA']);await pending;
 assert.equal(posts,1);assert.equal(node('restyle').disabled,true);
 for(const id of ['refresh','save','reset']){assert.equal(node(id).disabled,false,'map control available during model call');await click(node(id));}
 assert.deepEqual(mapWrites.map(([p])=>p.split('/').at(-1)),['refresh','shift','shift'],'actual map writes run during server-side style read');
 const poll=[...timers.values()].find(t=>t.ms===3000);assert.ok(poll);running=false;await poll.fn();
 assert.equal(gets,1);assert.equal(node('style').textContent,'Style: Craftsman \u00b7 from the house');assert.equal(node('restyle').disabled,false);
 drawer.applyStyle({profile:{style:'Ranch',source:'plan',reason:'No model key.'}});assert.match(node('style').textContent,/from the plan \(No model key\.\)/);
 drawer.setStyleBusy(true);assert.equal(node('restyle').disabled,true);for(const id of ['refresh','save','reset'])assert.equal(node(id).disabled,true);drawer.setStyleBusy(false);
 // A denied polling GET hides the entire parent action area.
 status=403;drawer.applyStyle({running:true});await [...timers.values()].at(-1).fn();assert.equal(node('actions').hidden,true);
 drawer.stop();assert.equal(timers.size,0);
} finally {globalThis.setTimeout=realSetTimeout;globalThis.clearTimeout=realClearTimeout;}
const html=readFileSync(input.root+'/templates/house_twin.html','utf8');
assert.match(html,/id="twin-neighbourhood-style"/);assert.match(html,/id="twin-neighbourhood-restyle"[^>]*>Re-read style/);
console.log('PASS style captures, one-shot auto read, denied requests, drawer states and busy controls');
"""
if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
