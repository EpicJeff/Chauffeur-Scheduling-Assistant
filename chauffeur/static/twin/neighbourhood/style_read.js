import { withDraft } from '../draft_mode.js';
import { base } from '../twin_library.js';

const request=(path,init)=>fetch(base()+path,init);
const path=withDraft('api/house/twin/neighbourhood/style');
const attempted=new WeakSet();
export async function readStyle(view,neighbourhood,{api=request,cameras=['front','porch','rear','top']}={}) {
  const captures=await neighbourhood.hiddenFor(()=>view.capture(cameras,1024,640));
  const renders=captures.map(png=>png.replace(/^data:image\/png;base64,/,''));
  const run=globalThis.crypto?.randomUUID?.().slice(0,8)||Math.random().toString(36).slice(2,10)||Date.now().toString(36).slice(-8);
  const response=await api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run,renders,cameras})});
  const data=await response.json();
  if(!response.ok)throw Object.assign(new Error(typeof data?.detail==='string'?data.detail:'Could not read the house style.'),{status:response.status});
  return data;
}
// Called by onChange: one attempt per parent view, including failures. Parent
// qualification happens before marking it, since the drawer may mount later.
export async function autoReadStyle(view,neighbourhood,{api=request}={}) {
  if(!view.neighbourhoodDrawer||!neighbourhood?.group.parent||neighbourhood.data?.status!=='ready'||attempted.has(view))return;
  attempted.add(view);
  try {
    const response=await api(path);
    if(!response.ok)return;
    const data=await response.json();
    view.neighbourhoodDrawer.applyStyle?.(data);
    if(data.kept===false&&data.running===false){
      view.neighbourhoodDrawer.setStyleBusy?.(true);
      try {
        const result=await readStyle(view,neighbourhood,{api});
        view.neighbourhoodDrawer.applyStyle?.(result);
      }
      finally {view.neighbourhoodDrawer.setStyleBusy?.(false);}
    }
  } catch {} // Wall credentials, denied parents, offline and capture failures stay quiet.
}
