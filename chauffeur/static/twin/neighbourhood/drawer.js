import { base } from '../twin_library.js';
import { refreshState } from './contract.js';

// Parent drawer only; wall mounts have no section and make no requests here.
export function mountNeighbourhoodDrawer(view,{api=(path,init)=>fetch(base()+path,init)}={}) {
  const section=document.getElementById('twin-neighbourhood-settings');
  const status=document.getElementById('twin-neighbourhood-status'),missing=document.getElementById('twin-neighbourhood-missing');
  const actions=document.getElementById('twin-neighbourhood-actions'),message=document.getElementById('twin-neighbourhood-message');
  const x=document.getElementById('twin-neighbourhood-x'),y=document.getElementById('twin-neighbourhood-y');
  const refresh=document.getElementById('twin-neighbourhood-refresh'),save=document.getElementById('twin-neighbourhood-save'),reset=document.getElementById('twin-neighbourhood-reset');
  const events=new AbortController();let stopped=false,allowed=true,busy=false,fetching=false,hasMap=false,version=0,poll=null;
  const listen=(node,event,fn)=>node?.addEventListener(event,fn,{signal:events.signal});
  function controls() {
    if(actions)actions.hidden=!allowed;
    for(const node of [refresh])if(node)node.disabled=busy||fetching||!allowed;
    for(const node of [x,y,save,reset])if(node)node.disabled=busy||fetching||!allowed||!hasMap;
  }
  const errorText=data=>typeof data?.detail==='string'?data.detail:Array.isArray(data?.detail)?data.detail.map(e=>e.msg).join('; '):'Could not update the map.';
  function apply(data) {
    const refresh=refreshState(data);
    const keptMap=hasMap&&data.status==='fetching';
    hasMap=data.status==='ready'||keptMap;fetching=data.status==='fetching'||refresh.running;
    if(status)status.textContent=hasMap?(fetching?'Fetching…':refresh.error?`Refresh failed: ${refresh.error}`:`Ready (${data.fetched_at ? new Date(data.fetched_at).toLocaleDateString() : 'fetched date unavailable'})`)
      :fetching?'Fetching the map…':`${data.status==='none'?'No map':'Failed'}: ${data.reason || 'The map is unavailable.'}`;
    if(missing&&!keptMap)missing.textContent=(data.missing || []).map(k=>({elevation:'No elevation',land_cover:'No land cover',footprints:'No building footprints'})[k] || '').filter(Boolean).join(' · ');
    if(hasMap&&!keptMap){if(x)x.value=String(data.frame?.shift_ft?.[0]??0);if(y)y.value=String(data.frame?.shift_ft?.[1]??0);}
    controls();clearTimeout(poll);
    if(fetching&&!stopped)poll=setTimeout(reload,3000);
  }
  async function read(path,init) {
    const response=await api('api/house/twin/neighbourhood'+path,init);
    if(response.status===401||response.status===403){allowed=false;controls();return null;}
    const data=await response.json();
    if(!response.ok)throw Object.assign(new Error(response.status===409&&path==='/refresh'?'Already fetching':errorText(data)),{status:response.status});
    return data;
  }
  async function reload() {
    if(!section||stopped||busy||!allowed)return;
    const request=++version;
    try{const data=await read('');if(data&&!stopped&&version===request)apply(data);}
    catch(error){if(!stopped&&version===request){if(status)status.textContent=`Failed: ${error.message}`;}}
  }
  async function store(path,body) {
    if(stopped||busy||!allowed||fetching||!section)return;
    busy=true;++version;controls();if(message)message.textContent='';
    try {
      const data=await read(path,{method:path==='/refresh'?'POST':'PUT',headers:{'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});
      if(!data||stopped)return;
      if(path==='/refresh')apply(data);
      else {
        // The revision watcher owns the single map fetch/build after this write.
        if(x)x.value=String(data.shift_ft?.[0]??body.shift_ft[0]);
        if(y)y.value=String(data.shift_ft?.[1]??body.shift_ft[1]);
      }
    } catch(error) {
      if(!stopped){if(message)message.textContent=error.message;if(error.status===409&&path==='/refresh')apply({status:'fetching'});}
    } finally {busy=false;if(!stopped)controls();}
  }
  listen(refresh,'click',()=>store('/refresh'));
  // Server save_shift accepts shift_ft:[plan x, plan y], ±200 ft. +y is
  // into the lot, away from the street; +x follows the drawn street axis.
  listen(save,'click',()=>store('/shift',{shift_ft:[x?.value?.trim()?Number(x.value):null,y?.value?.trim()?Number(y.value):null]}));
  listen(reset,'click',()=>store('/shift',{shift_ft:[0,0]}));
  listen(window,'chf-settings-opened',event=>{if(event.detail?.tab==='twin')reload();});
  listen(document,'chf-twin-update',()=>{if(fetching)reload();});
  controls();return {reload,stop(){stopped=true;++version;clearTimeout(poll);events.abort();}};
}
