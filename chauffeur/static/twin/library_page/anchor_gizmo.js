// Adapt an anchor to the editor's existing free-object transform contract.
// The proxy is private to this preview; only model-frame anchor fields are saved.
import * as THREE from 'three';
import { createGizmo3d } from '../editor/gizmo3d.js';
import { applyLocal } from '../editor/local_ops.js';
import { anchorRotation, normalizeRotation, orientedAnchor, copyPoint, modelPoint } from '../model_anchors.js';
import { fixTurnRadians } from '../model_parts.js';

const FT=.3048;
export function mountAnchorGizmo({view,layer,getAnchor,getFrame,isActive=()=>true,onPreview,onCommit,report=()=>{},signal}) {
  let plan=null,tool='move',identity=null,busy=false,enabled=true;
  const point = p => new THREE.Vector3(p.at[0]*FT,(p.elevation || 0)*FT,-p.at[1]*FT);
  function changes(p,frame) {
    return orientedAnchor({at:modelPoint(frame,point(p)),rotation_deg:normalizeRotation([
      p.pitch || 0,(p.rotation || 0)-fixTurnRadians(frame.fix)*180/Math.PI,p.roll || 0])});
  }
  function sync() {
    if(gizmo.active()) return;
    const anchor=getAnchor(),frame=getFrame();
    if(!enabled || !anchor || !frame){plan=null;identity=null;gizmo.clear();return;}
    const at=copyPoint(frame,anchor.at),[pitch,yaw,roll]=anchorRotation(anchor);
    identity={id:anchor.id,frame};
    plan={buildings:[],site:{terraces:[],furniture:[{id:anchor.id,at:[at.x/FT,-at.z/FT],elevation:at.y/FT,
      pitch,rotation:yaw+fixTurnRadians(frame.fix)*180/Math.PI,roll}]}};
    gizmo.draw();
  }
  const gizmo=createGizmo3d({getPlan:()=>plan,getSelection:()=>identity&&({kind:'furniture',id:identity.id}),getTool:()=>tool,
    view,layer,canEdit:()=>enabled&&!busy&&!!identity,
    onPreview:next=>{if(next?.site?.furniture?.[0]&&identity)onPreview?.(identity.id,changes(next.site.furniture[0],identity.frame));},
    op:async operation=>{
      const next=applyLocal(plan,operation)?.plan;if(!next||!identity)return;
      const saved=identity;busy=true;
      try{await onCommit(saved.id,changes(next.site.furniture[0],saved.frame),saved.frame.id);}
      finally{busy=false;}
    }});
  const canvas=view.renderer3.domElement;
  let pointer=null,wasEnabled=true;
  function release(){if(pointer===null)return;view.controls.enabled=wasEnabled;
    if(canvas.hasPointerCapture?.(pointer))canvas.releasePointerCapture(pointer);pointer=null;}
  canvas.addEventListener('pointerdown',event=>{
    if(event.button!==0 || busy)return;sync();const hit=gizmo.hit(event);if(!hit || !gizmo.begin(event,hit))return;
    event.preventDefault();event.stopImmediatePropagation();pointer=event.pointerId;wasEnabled=view.controls.enabled;view.controls.enabled=false;canvas.setPointerCapture?.(pointer);
  },{signal,capture:true});
  canvas.addEventListener('pointermove',event=>{
    if(pointer!==null){event.preventDefault();event.stopImmediatePropagation();gizmo.update(event);}else gizmo.hover(event);
  },{signal,capture:true});
  async function finish(event,cancel=false){if(pointer===null || event.pointerId!==pointer)return;
    event.preventDefault();event.stopImmediatePropagation();release();try{await gizmo.finish(cancel);}catch(e){report(e);}finally{sync();}}
  canvas.addEventListener('pointerup',event=>{finish(event);},{signal,capture:true});
  canvas.addEventListener('pointercancel',event=>{finish(event,true);},{signal,capture:true});
  document.addEventListener('keydown',event=>{
    if(event.target?.closest?.('input,textarea,select,[contenteditable="true"]')||event.ctrlKey||event.metaKey||event.altKey)return;
    if(!isActive()||!enabled||!getAnchor())return;
    const key=event.key.toLowerCase();
    if(key==='w'||key==='e'){tool=key==='w'?'move':'rotate';sync();event.preventDefault();}
    if(event.key==='Escape'&&gizmo.active()){release();gizmo.finish(true).finally(sync);event.preventDefault();}
  },{signal});
  signal?.addEventListener('abort',()=>{release();gizmo.dispose();},{once:true});
  return {sync,gizmo,setEnabled(on){enabled=!!on;if(!enabled){release();gizmo.finish(true);}sync();},
    setTool(next){tool=next==='rotate'?'rotate':'move';sync();},get tool(){return tool;}};
}
