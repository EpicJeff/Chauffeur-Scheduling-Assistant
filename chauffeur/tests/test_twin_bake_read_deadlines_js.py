"""An entirely stalled manifest or page cannot strand a mounted viewer."""
import sys
import test_twin_bake_runtime_js as runtime


DRIVER = runtime.RUNTIME_SETUP + r"""
const desk=await context('high',null,[k1],{poll:0});
let key, server;
try {
 await until(()=>desk.controller.state().settled,'seed a stored lamp');
 assert.equal(desk.controller.fresh().length,1);
 key=desk.controller.state().key;server=desk.server;
}finally{desk.controller.stop();}

for(const target of ['manifest','page','streaming page']) await check(target,async()=>{
 const nativeSet=setTimeout,nativeClear=clearTimeout, tasks=new Map();
 let now=0,reads=0,signal,stream,saved;
 globalThis.setTimeout=(fn,ms,...args)=>{
  if(![30000,60000,111].includes(ms))return nativeSet(fn,ms,...args);
  const token={};tasks.set(token,{at:now+ms,fn:()=>fn(...args)});return token;
 };
 globalThis.clearTimeout=token=>{if(!tasks.delete(token))nativeClear(token);};
 const advance=async ms=>{
  now+=ms;
  for(const [token,task] of tasks)if(task.at<=now){tasks.delete(token);task.fn();}
  await sleep(20);
 };
 let viewer;
 try {
  viewer=await context('high',server,[k1],{mode:'readonly',parent:true,poll:111,
   async api(path,init,next){
    const watched=target==='manifest'?path===`api/house/bakes/${key}`:path.startsWith(`api/house/bakes/${key}/`)&&path.endsWith('.png');
    if(!watched||++reads!==1)return next(path,init);
    signal=init.signal;
    if(target==='streaming page'){
     const response=await next(path,init);saved=new Uint8Array(await response.arrayBuffer());
     return new Response(new ReadableStream({start(controller){stream=controller;}}),{headers:response.headers});
    }
    return new Promise(()=>{});
   }});
  await until(()=>target==='streaming page'?stream:signal,'read is pending');
  if(target==='streaming page'){
   for(let i=0;i<3;i++){
    await advance(45000);assert.equal(signal.aborted,false);
    stream.enqueue(saved.subarray(i,i+1));await advance(0);
   }
   stream.enqueue(saved.subarray(3));stream.close();
  }else{
   const deadline=target==='manifest'?30000:60000;
   await advance(deadline-1);assert.equal(signal.aborted,false);
   await advance(1);assert.equal(signal.aborted,true);
   assert.equal(viewer.controller.status().state,'offline');assert.equal(viewer.controller.state().error,null);
   await advance(111);assert.ok(reads>1,'normal poll retries');
  }
  await until(()=>viewer.controller.isFresh(k1.device),'viewer adopts the stored lamp');
 }finally{viewer?.controller.stop();globalThis.setTimeout=nativeSet;globalThis.clearTimeout=nativeClear;}
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
"""

if __name__ == '__main__':
    runtime.DRIVER = DRIVER
    sys.exit(runtime.run())
