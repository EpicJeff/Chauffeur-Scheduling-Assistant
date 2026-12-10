"""Real editor gizmo drives Library anchor fields in the displayed copy frame."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {mountAnchorGizmo}=await import(file('static/twin/library_page/anchor_gizmo.js'));
const {copyPoint,anchorQuaternion}=await import(file('static/twin/model_anchors.js'));
await test('selected_anchor_gizmo_move_rotate_cancel_and_keyboard',async()=>{
 const canvas=document.createElement('canvas'),layer=document.createElement('div');document.body.append(canvas,layer);
 const camera=new THREE.PerspectiveCamera(50,1440/900,.01,100),scene=new THREE.Scene();
 camera.position.set(3,3,4);camera.lookAt(0,.5,0);camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
 const view={scene,camera,renderer3:{domElement:canvas},controls:{enabled:true},state:{camera:'orbit'},groups:{levels:{}}};
 let active=true;
 let anchor={id:'a',at:[.1,.3,.2],dir:[0,-1,0]},draft=null;
 const frame={id:'model',fix:{turn:90,height_m:2},size:[1,1,1]},saved=[],errors=[],abort=new AbortController();
 const api=mountAnchorGizmo({view,layer,isActive:()=>active,getAnchor:()=>anchor,getFrame:()=>frame,signal:abort.signal,report:e=>errors.push(String(e)),
  onPreview:(id,change)=>draft=change,onCommit:async(id,change,target)=>{saved.push({id,change,target});anchor={...anchor,...change};}});
 const event=p=>{const v=new THREE.Vector3(p[0]*.3048,p[2]*.3048,-p[1]*.3048).project(camera),r=canvas.getBoundingClientRect();return {clientX:r.left+(v.x+1)*r.width/2,clientY:r.top+(1-v.y)*r.height/2,button:0,pointerId:1};};
 api.sync();assert.ok(api.gizmo.attachedTo('a'));
 const before=copyPoint(frame,anchor.at),h=api.gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(h);
 await fire(canvas,'pointerdown',event(h.at));assert.ok(api.gizmo.active(),'real canvas press grabs a handle');assert.equal(view.controls.enabled,false);
 api.gizmo.update({...event(h.at),clientX:event(h.at).clientX+50},{free:true,typed:1});
 assert.ok(draft,'move updates live fields');await fire(canvas,'pointerup',event(h.at));api.sync();assert.equal(view.controls.enabled,true);
 const after=copyPoint(frame,anchor.at);assert.ok(Math.abs(after.x-before.x-.3048)<1e-6);assert.ok(Math.abs(after.y-before.y)<1e-6);
 await fire(document,'keydown',{key:'e'});assert.equal(api.tool,'rotate');
 const ring=api.gizmo.handles().find(h=>h.kind==='gizmo_turn_x');assert.ok(ring);
 const oldQ=anchorQuaternion(anchor.rotation_deg);assert.ok(api.gizmo.begin(event(ring.at),ring));
 api.gizmo.update({...event(ring.at),clientX:event(ring.at).clientX+50},{free:true,typed:35});await api.gizmo.finish(false,35);api.sync();
 assert.ok(oldQ.angleTo(anchorQuaternion(anchor.rotation_deg))>.5);assert.equal(saved.length,2);assert.equal(saved[1].target,'model');
 const input=document.createElement('input');document.body.append(input);await fire(input,'keydown',{key:'w'});assert.equal(api.tool,'rotate');
 active=false;const inactive=await fire(document,'keydown',{key:'w'});assert.equal(api.tool,'rotate');assert.equal(inactive.defaultPrevented,false);
 active=true;await fire(document,'keydown',{key:'w'});assert.equal(api.tool,'move');
 const move=api.gizmo.handles().find(h=>h.kind==='gizmo_move_z');api.gizmo.begin(event(move.at),move);api.gizmo.update(event(move.at),{free:true,typed:2});await api.gizmo.finish(true);assert.equal(saved.length,2);
 anchor=null;api.sync();assert.equal(api.gizmo.root,null);abort.abort();assert.deepEqual(errors,[]);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
