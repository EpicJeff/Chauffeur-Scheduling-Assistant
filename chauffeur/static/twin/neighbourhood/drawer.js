import { base } from '../twin_library.js';
import { refreshState } from './contract.js';
import { readStyle } from './style_read.js';
import { loadKits, kitThumbnail, planThumbnail } from './kits.js';
import { withDraft } from '../draft_mode.js';

export function mixText(mix,kits) {
  return [...(mix||[])].sort((a,b)=>b.weight-a.weight)
    .map(row=>`${kits.get(row.kit)?.name||row.kit} ${Math.round(row.weight*100)}%`).join(' \u00b7 ');
}
const mixKey=mix=>JSON.stringify([...(mix||[])].sort((a,b)=>a.kit.localeCompare(b.kit)));
const setText=(node,text)=>{if(node&&node.textContent!==text)node.textContent=text;};

export function styleText(data) {
  if(data?.running)return 'Reading the house style\u2026';
  const p=data?.profile;
  if(!p)return '';
  return `Style: ${p.style} \u00b7 ${p.source==='vision'?'from the house':`from the plan (${p.reason||'using the plan'})`}`;
}

const woodKeys=['oak','ash','aspen','pine','brush'];
export function woodsShares(mix){
  if(!mix)return null;
  const total=woodKeys.reduce((n,k)=>n+mix[k],0);if(!total)return null;
  const raw=woodKeys.map(k=>mix[k]*100/total),shares=raw.map(Math.floor);
  const order=raw.map((n,i)=>i).sort((a,b)=>(raw[b]-shares[b])-(raw[a]-shares[a])||a-b);
  for(let i=0,left=100-shares.reduce((a,b)=>a+b,0);i<left;i++)shares[order[i]]++;
  return Object.fromEntries(woodKeys.map((k,i)=>[k,shares[i]]));
}
export function woodsText(hand,mounted){
  const shares=woodsShares(hand||mounted);
  return 'Woods: '+(hand?'your mix':'Automatic')+(shares?' ('+woodKeys.map(k=>k+' '+shares[k]+'%').join(', ')+')':'');
}

// Parent drawer only; wall mounts have no section and make no requests here.
export function mountNeighbourhoodDrawer(view,{api=(path,init)=>fetch(base()+path,init),kitsLoader=loadKits}={}) {
  const section=document.getElementById('twin-neighbourhood-settings');
  const status=document.getElementById('twin-neighbourhood-status'),missing=document.getElementById('twin-neighbourhood-missing');
  const actions=document.getElementById('twin-neighbourhood-actions'),message=document.getElementById('twin-neighbourhood-message');
  const x=document.getElementById('twin-neighbourhood-x'),y=document.getElementById('twin-neighbourhood-y');
  const refresh=document.getElementById('twin-neighbourhood-refresh'),save=document.getElementById('twin-neighbourhood-save'),reset=document.getElementById('twin-neighbourhood-reset');
  const styleLine=document.getElementById('twin-neighbourhood-style'),restyle=document.getElementById('twin-neighbourhood-restyle');
  const mixNode=id=>document.getElementById('twin-neighbourhood-mix-'+id);
  const summary=mixNode('summary'),edit=mixNode('edit'),editor=mixNode('editor'),rows=mixNode('rows'),add=mixNode('add');
  const mixSave=mixNode('save'),cancel=mixNode('cancel'),suggestion=mixNode('suggestion'),use=mixNode('use');
  const woodNode=id=>document.getElementById('twin-neighbourhood-woods-'+id);
  let handWoods=null,woodsEditing=false,noticeWoodsKey="null",noticeVersion=0,savedWoodsKey;
  const mountedWoodsCurrent=()=>savedWoodsKey===undefined||JSON.stringify(view.neighbourhood&&'woodsMixHand' in view.neighbourhood?view.neighbourhood.woodsMixHand:view.neighbourhood?.data?.woods_mix??null)===savedWoodsKey;
  function renderWoods(){
    setText(woodNode('summary'),woodsText(handWoods,mountedWoodsCurrent()?view.neighbourhood?.woodsMix:null));
    if(woodNode('editor'))woodNode('editor').hidden=!woodsEditing;
    if(woodNode('edit'))woodNode('edit').hidden=woodsEditing;
  }
  async function storeWoods(mix){
    if(stopped||busy||styleCapturing||fetching||!allowed||!section)return;
    busy=true;++version;controls();if(message)message.textContent='';
    try{
      const data=await read('/woods',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({mix})});
      if(data&&!stopped){handWoods=data.woods_mix??null;savedWoodsKey=noticeWoodsKey=JSON.stringify(handWoods);woodsEditing=false;renderWoods();}
    }catch(error){if(!stopped&&message)message.textContent=error.message;}
    finally{busy=false;if(!stopped)controls();flushNotice();}
  }
  const events=new AbortController();let stopped=false,allowed=true,busy=false,fetching=false,hasMap=false,version=0,poll=null;
  let stylePoll=null,styleRunning=false,styleCapturing=false,styleVersion=0,styleData=null;
  let pendingNotice=false,noticeReads=0,domainReads=0,latestNoticeRequest=0;
  let kits=new Map(),kitsPromise=null,editing=null;
  const listen=(node,event,fn)=>node?.addEventListener(event,fn,{signal:events.signal});
  const pn=id=>document.getElementById('twin-neighbourhood-plans-'+id);
  let plansOpen=false,pv=0,plans=[],deleting=false;
  const planName=p=>p.name||p.id.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
  async function planRead(path='',init){
    const r=await api('api/house/street-houses'+path,init);
    if(r.status===401||r.status===403){allowed=false;controls();return null;}
    if(!r.ok)throw Error(init?'Could not use the original. Try again.':'Could not read house plans.');
    return r.json();
  }
  function renderPlans(){
    pn('list').replaceChildren();
    for(const p of plans.filter(p=>p.style.includes(pn('style').value))){
      const card=document.createElement('section');
      const image=document.createElement('img');image.src=p.thumbnail||planThumbnail(p.id);image.alt='';image.loading='lazy';image.width=128;image.height=96;
      image.addEventListener('error',()=>image.hidden=true,{once:true});card.append(image);
      for(const text of [planName(p),`${Math.round(p.frontage_ft)} by ${Math.round(p.depth_ft)} ft`,p.edited&&p.working?'Edited by you, with unsaved changes':p.working?'Unsaved changes':p.edited?'Edited by you':'']){const line=document.createElement('p');line.textContent=text;card.append(line);}
      const link=document.createElement('a');link.textContent='Edit in the editor';link.href=base()+'house/street/'+encodeURIComponent(p.id)+'/house/editor';card.append(link);
      if(p.edited){const b=document.createElement('button');b.type='button';b.textContent='Use the original';b.disabled=deleting;
        b.addEventListener('click',async()=>{
          if(stopped||!allowed||deleting)return;
          if(!await window.promptConfirm('Use the original '+planName(p)+'?', 'Your version and any unsaved changes to it are removed from every house on the street that uses it. This cannot be undone.', 'Use the original', 'Keep mine')||stopped||!allowed||deleting)return;
          deleting=true;++pv;renderPlans();
          try{await planRead('/'+encodeURIComponent(p.id),{method:'DELETE'});if(!stopped&&allowed){setText(pn('status'),'The original is now used.');await reloadPlans(true);}}
          catch(e){if(!stopped&&allowed)setText(pn('status'),e.message);}
          finally{deleting=false;if(!stopped&&allowed)renderPlans();}
        });card.append(b);}
      pn('list').append(card);
    }
  }
  async function reloadPlans(keep=false){
    if(!section||stopped||!allowed||!plansOpen)return;const request=++pv;
    if(!keep)setText(pn('status'),'Loading house plans…');pn('retry').hidden=true;
    try{
      const [data]=await Promise.all([planRead(),ensureKits()]);
      if(stopped||!allowed||request!==pv)return;
      if(!Array.isArray(data))throw Error('Could not read house plans.');plans=data;
      const chooser=pn('style'),before=chooser.value;chooser.replaceChildren();
      for(const [id,kit] of kits)if(plans.some(p=>p.style.includes(id))){const o=document.createElement('option');o.value=id;o.textContent=kit.name;chooser.append(o);}
      const ids=[...chooser.children].map(o=>o.value);chooser.value=ids.includes(before)?before:(styleData?.mix||[]).map(r=>r.kit).find(id=>ids.includes(id))||ids[0]||'';
      renderPlans();if(!keep)setText(pn('status'),plans.length?'':'No house plans are available.');
    }catch(e){if(!stopped&&allowed&&request===pv){setText(pn('status'),e.message);pn('retry').hidden=false;}}
  }
  listen(pn('open'),'click',()=>{if(!section||stopped||!allowed)return;plansOpen=!plansOpen;pn('body').hidden=!plansOpen;pn('open').setAttribute('aria-expanded',String(plansOpen));if(plansOpen)reloadPlans();else ++pv;});
  listen(pn('style'),'change',renderPlans);listen(pn('retry'),'click',()=>reloadPlans());
  function controls() {
    if(actions)actions.hidden=!allowed;
    for(const node of [refresh])if(node)node.disabled=busy||styleCapturing||fetching||!allowed;
    for(const node of [x,y,save,reset])if(node)node.disabled=busy||styleCapturing||fetching||!allowed||!hasMap;
    if(restyle)restyle.disabled=busy||styleRunning||styleCapturing||fetching||!allowed||!hasMap||!view.neighbourhood?.group.parent;
    const disabled=busy||styleCapturing||fetching||!allowed;
    for(const node of [edit,mixSave,cancel,use,...(rows?.querySelectorAll('input,button')||[])])if(node)node.disabled=disabled;
    for(const k of [...woodKeys,'edit','save','cancel','automatic'])if(woodNode(k))woodNode(k).disabled=disabled;
    renderWoods();
    if(add)add.disabled=disabled||!editing||editing.length>=8;
  }
  function renderMix() {
    setText(summary,mixText(styleData?.mix,kits)+(styleData?.mix_source==='hand'?' (your mix)':''));
    const differs=styleData?.mix_source==='hand'&&mixKey(styleData.mix)!==mixKey(styleData.read_mix);
    if(suggestion){suggestion.hidden=!differs;setText(suggestion,differs?'The style read suggests: '+mixText(styleData.read_mix,kits):'');}
    if(use)use.hidden=!differs;
    if(editor)editor.hidden=!editing;
    if(edit)edit.hidden=!!editing;
  }
  async function ensureKits() {
    if(!section||stopped||!allowed)return;
    kitsPromise??=kitsLoader().then(result=>{
      if(!stopped){kits=result.kits;renderMix();}
      if(result.problems?.length){
        if(!stopped&&message)message.textContent='Some neighbourhood styles could not load.';
        if(!result.kits.size)throw Error('Some neighbourhood styles could not load.');
      }
    }).catch(error=>{kitsPromise=null;if(!stopped&&message)message.textContent=error.message;throw error;});
    return kitsPromise;
  }
  function renderEditor() {
    if(!rows||!add)return;
    rows.replaceChildren();add.replaceChildren();
    const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Choose…';add.append(placeholder);
    for(const [id,kit] of kits)if(!editing.some(row=>row.kit===id)){
      const option=document.createElement('option');option.value=id;option.textContent=kit.name+(!kit.templates?.length?" \u00b7 No houses yet, borrows from other styles":"");add.append(option);
    }
    add.value='';
    for(const entry of editing){
      const kit=kits.get(entry.kit),row=document.createElement('div'),image=document.createElement('img');
      image.src=kitThumbnail(entry.kit);image.alt='';image.width=64;image.height=48;
      image.addEventListener('error',()=>{image.hidden=true;},{once:true});
      const label=document.createElement('label'),name=document.createElement('span'),unit=document.createElement('span');
      name.textContent=`${kit?.name||entry.kit} (${kit?.source?.era||''})`+(!kit?.templates?.length?' \u00b7 No houses yet, borrows from other styles':'');unit.textContent='%';
      const percent=document.createElement('input');percent.type='number';percent.min='1';percent.max='100';percent.step='1';percent.value=String(entry.weight);
      percent.addEventListener('input',()=>{entry.weight=Number(percent.value);});label.append(name,percent,unit);
      const remove=document.createElement('button');remove.type='button';remove.textContent='Remove';
      remove.setAttribute('aria-label','Remove '+(kit?.name||entry.kit));
      remove.addEventListener('click',()=>{if(!busy&&!styleCapturing&&allowed){editing=editing.filter(r=>r!==entry);renderEditor();}});
      row.append(image,label,remove);rows.append(row);
    }
    renderMix();controls();
  }
  async function storeMix(mix) {
    if(stopped||busy||styleCapturing||fetching||!allowed||!section)return;
    if(mix&&(!mix.length||mix.some(r=>!Number.isInteger(r.weight)||r.weight<1||r.weight>100))){
      if(message)message.textContent='Choose styles with whole percentages between 1 and 100.';return;
    }
    busy=true;++styleVersion;++noticeVersion;controls();if(message)message.textContent='';
    try {
      const data=await read('/style/mix',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({mix})});
      if(data&&!stopped){editing=null;applyStyle(data);}
    } catch(error){if(!stopped&&message)message.textContent=error.message;}
    finally{busy=false;if(!stopped)controls();flushNotice();}
  }
  function applyStyle(data) {
    if(stopped)return;
    styleData={...styleData,...data};styleRunning=!!data?.running;
    setText(styleLine,styleText(styleCapturing?{running:true}:data));
    renderMix();controls();clearTimeout(stylePoll);
    if(section&&allowed&&data?.mix?.length&&!kits.size)ensureKits().catch(()=>{});
    if(styleRunning&&!styleCapturing&&allowed)stylePoll=setTimeout(reloadStyle,3000);
  }
  function setStyleBusy(value) {styleCapturing=!!value;applyStyle(styleData);}
  async function reloadStyle() {
    if(!section||stopped||!allowed)return;
    const request=++styleVersion;++domainReads;
    try {const data=await read('/style');if(data&&!stopped&&request===styleVersion)applyStyle(data);}
    catch(error){if(!stopped&&request===styleVersion){styleRunning=false;controls();if(message)message.textContent=error.message;}}
    finally{--domainReads;flushNotice();}
  }
  const errorText=data=>typeof data?.detail==='string'?data.detail:Array.isArray(data?.detail)?data.detail.map(e=>e.msg).join('; '):'Could not update the map.';
  function apply(data) {
    handWoods=data.woods_mix??null;noticeWoodsKey=JSON.stringify(handWoods);if(savedWoodsKey!==undefined)savedWoodsKey=noticeWoodsKey;renderWoods();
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
    const response=await api(withDraft('api/house/twin/neighbourhood'+path),init);
    if(response.status===401||response.status===403){allowed=false;clearTimeout(stylePoll);controls();return null;}
    const data=await response.json();
    if(!response.ok)throw Object.assign(new Error(response.status===409&&path==='/refresh'?'Already fetching':errorText(data)),{status:response.status});
    return data;
  }
  async function reload() {
    if(!section||stopped||busy||!allowed)return;
    const request=++version;++domainReads;
    try{const data=await read('');if(data&&!stopped&&version===request)apply(data);}
    catch(error){if(!stopped&&version===request){if(status)status.textContent=`Failed: ${error.message}`;}}
    finally{--domainReads;flushNotice();}
  }
  async function store(path,body) {
    if(stopped||busy||styleCapturing||!allowed||fetching||!section)return;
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
    } finally {busy=false;if(!stopped)controls();flushNotice();}
  }
  listen(woodNode('edit'),'click',()=>{
    if(stopped||busy||styleCapturing||fetching||!allowed)return;
    const shares=woodsShares(handWoods||(mountedWoodsCurrent()?view.neighbourhood?.woodsMix:null))||{oak:0,ash:0,aspen:0,pine:0,brush:0};
    for(const k of woodKeys)if(woodNode(k))woodNode(k).value=String(shares[k]);
    woodsEditing=true;renderWoods();
  });
  listen(woodNode('cancel'),'click',()=>{if(!busy&&!styleCapturing){woodsEditing=false;renderWoods();}});
  listen(woodNode('save'),'click',()=>storeWoods(Object.fromEntries(woodKeys.map(k=>[k,woodNode(k)?.value.trim()?Number(woodNode(k).value):null]))));
  listen(woodNode('automatic'),'click',()=>storeWoods(null));
  listen(refresh,'click',()=>store('/refresh'));
  listen(edit,'click',async()=>{
    if(!section||stopped||busy||styleCapturing||fetching||!allowed)return;
    try{await ensureKits();}catch{return;}
    if(stopped||busy||styleCapturing||!allowed)return;
    editing=(styleData?.mix||[]).map(row=>({kit:row.kit,weight:Math.max(1,Math.round(row.weight*100))}));renderEditor();
  });
  listen(add,'change',()=>{
    if(!editing||busy||styleCapturing||!allowed||editing.length>=8||!kits.has(add.value)||editing.some(r=>r.kit===add.value))return;
    editing.push({kit:add.value,weight:10});renderEditor();
  });
  listen(cancel,'click',()=>{if(!busy&&!styleCapturing){editing=null;renderMix();}});
  listen(mixSave,'click',()=>{if(editing)return storeMix(editing);});
  listen(use,'click',()=>storeMix(null));
  listen(restyle,'click',async()=>{
    if(stopped||busy||styleRunning||styleCapturing||fetching||!hasMap||!allowed||!view.neighbourhood?.group.parent)return;
    busy=true;++version;++styleVersion;setStyleBusy(true);if(message)message.textContent='';
    try {applyStyle(await readStyle(view,view.neighbourhood,{api}));}
    catch(error){
      if(error.status===401||error.status===403)allowed=false;
      else if(!stopped&&message)message.textContent=error.message;
      // A conflicting read is already in flight; join its status poll.
      if(error.status===409)applyStyle({running:true});
    } finally {busy=false;setStyleBusy(false);flushNotice();}
  });
  // Server save_shift accepts shift_ft:[plan x, plan y], ±200 ft. +y is
  // into the lot, away from the street; +x follows the drawn street axis.
  listen(save,'click',()=>store('/shift',{shift_ft:[x?.value?.trim()?Number(x.value):null,y?.value?.trim()?Number(y.value):null]}));
  listen(reset,'click',()=>store('/shift',{shift_ft:[0,0]}));
  listen(window,'chf-settings-opened',event=>{if(event.detail?.tab==='twin'){reload();reloadStyle();}});
  // Only domain changes need a fresh read. A newer notice already covers an
  // older notice, including a burst while requests are in flight.
  const noticeVisible=()=>!!section?.closest('[data-settings-for][data-open]')&&!section.closest('[hidden]')&&!!section.getClientRects().length;
  function flushNotice(){
    if(!pendingNotice||stopped||busy||domainReads||noticeReads||!allowed||!noticeVisible())return;
    pendingNotice=false;readNotice(true);
  }
  function readNotice(replayed=false){
    if(busy||domainReads){pendingNotice=true;return;}
    const request=++noticeVersion,mapVersion=version,readStyleVersion=styleVersion;
    const current=()=>!stopped&&request===noticeVersion&&mapVersion===version&&readStyleVersion===styleVersion;
    latestNoticeRequest=request;++noticeReads;
    read('').then(data=>{
      if(!current()){if(!stopped&&request===latestNoticeRequest&&(mapVersion!==version||readStyleVersion!==styleVersion))pendingNotice=true;return;}
      if(!data)return;
      const before=noticeWoodsKey,styleChanged=mixKey(data.mix)!==mixKey(styleData?.mix)||data.mix_source!==styleData?.mix_source;
      handWoods=data.woods_mix??null;noticeWoodsKey=JSON.stringify(handWoods);if(savedWoodsKey!==undefined)savedWoodsKey=noticeWoodsKey;renderWoods();
      if(styleChanged||before===noticeWoodsKey)reloadStyle();
    }).catch(()=>{if(current())reloadStyle();else if(!stopped&&request===latestNoticeRequest&&(mapVersion!==version||readStyleVersion!==styleVersion))pendingNotice=true;})
      .finally(()=>{--noticeReads;flushNotice();});
  }
  listen(document,'chf-twin-update',()=>{
    if(fetching)reload();
    const drawer=section?.closest('[data-settings-for][data-open]');
    if(allowed&&drawer&&!section.closest('[hidden]')&&section.getClientRects().length){readNotice();if(plansOpen&&!deleting)reloadPlans(plans.length>0);}
  });
  listen(document,'twinneighbourhoodchange',()=>{if(view.neighbourhood?.data&&mountedWoodsCurrent())handWoods=view.neighbourhood.data.woods_mix??null;controls();});
  controls();return {reload,applyStyle,setStyleBusy,stop(){stopped=true;++version;++styleVersion;clearTimeout(poll);clearTimeout(stylePoll);events.abort();}};
}
