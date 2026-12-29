"""Real street panel ends; household/volume positions stay identical to HEAD."""
import subprocess
import sys
from twin_neighbourhood_template_gate import DRIVER_SETUP, ROOT, template_kit
from twin_editor_dom import run_node

BASELINE_HOOK = r"""
registerHooks({resolve(spec,ctx,next){
 if(spec==='head-generator')return {url:file('static/twin/twin_generator.js')+'?head',shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){
 if(url.endsWith('/twin_generator.js?head'))return {format:'module',source:input.baseline,shortCircuit:true};
 return next(url,ctx);
}});
const HEAD=await import('head-generator');
"""
HEAD_POSITION_HASHES = {'true:openings:household': '692bf446078911a9e4df7d486ffaca234b404b103be3f742027da7fe1e9f1d9c', 'true:openings:volume': '692bf446078911a9e4df7d486ffaca234b404b103be3f742027da7fe1e9f1d9c', 'true:step:household': '04cf3979b6b02b5a0f104ca43dc2620c592d042c41aa77156acc4649127248a8', 'true:step:volume': '6d7bfa6759e6469122197449b4f435274be3fe2c8410fee134d2484bd7690e92', 'true:slope:household': '3454c5c6ca4ab4f7afffe721a9bea41553121c623c3abcf98cd870f678031426', 'true:slope:volume': '28b4e6d867c9b0b1102ec5643c9609f4b303b063cebb8bcbf374534a14b0fbd7', 'true:rotated:household': '5ebf33a626166be1676c35508d5c4e654bd8bbe225f444394553fd906bd431c8', 'true:rotated:volume': '5ebf33a626166be1676c35508d5c4e654bd8bbe225f444394553fd906bd431c8', 'true:sliver:household': 'b9f9d37b55fd82b02bbceb3b59106be13b8c3f9f2c2f23c9fc580da527e088c0', 'true:sliver:volume': 'b9f9d37b55fd82b02bbceb3b59106be13b8c3f9f2c2f23c9fc580da527e088c0', 'false:openings:household': '0ca77e319c07c83acf95edfe0089d283f4953f51b74be8a8b4a5fece52e69c11', 'false:openings:volume': '0ca77e319c07c83acf95edfe0089d283f4953f51b74be8a8b4a5fece52e69c11', 'false:step:household': 'cdac8b09c0a5fa008ba6bc8e99a883b6f8ab721e7b8da5b1f1e7a7e833cb8b51', 'false:step:volume': '649377aa365b53529789b79d851cc4db77c7ce064d63ba8683048d35975a3975', 'false:slope:household': '975e693fe7ae6291299b0d0bec58f732c1ee6a9777e506f3c48ba892eac90be5', 'false:slope:volume': '3d384f19e40f538ca7c3822790b6f63d6c9c549cb0059a316b6f814be8a9adfe', 'false:rotated:household': '3df61c923541aba93a335934151f6d8d85c8659c12e2b348dd381c3cda9cbd5e', 'false:rotated:volume': '3df61c923541aba93a335934151f6d8d85c8659c12e2b348dd381c3cda9cbd5e', 'false:sliver:household': '8f984d9abb6f90d8cdd66f3875ece7399d180e93456ab6ac76486c6d797aece7', 'false:sliver:volume': '8f984d9abb6f90d8cdd66f3875ece7399d180e93456ab6ac76486c6d797aece7'}

DRIVER = DRIVER_SETUP + BASELINE_HOOK + r"""
const {extractExterior}=await import(file('static/twin/neighbourhood/bake.js'));
const {createHash}=await import('node:crypto');
const rect=(a,b,c,d)=>[[a,b],[c,b],[c,d],[a,d]];
function fixture(kind,footprint=true){
 const turn=kind==='rotated'?Math.PI/5:0,xy=([x,y])=>[x*Math.cos(turn)-y*Math.sin(turn),x*Math.sin(turn)+y*Math.cos(turn)];
 const wall={id:'w',from:xy([0,0]),to:xy([20,0]),level:'L',height:9,thickness:.5,exterior:true,state:'settled',faces:{left:{},right:{}}};
 if(footprint)wall.footprint=rect(0,-.25,20,.25).map(xy);
 const b={id:'b',base:0,position:[0,0],rotation:0,levels:[{id:'L',elevation:0,ceiling:9,outline:rect(0,0,20,12).map(xy)}],
 walls:[wall],rooms:[],openings:[],roofs:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],roof:{sections:[],flags:[],extensions:[]}};
 if(['openings','rotated','sliver'].includes(kind))b.openings=[
 {id:'win',wall:'w',kind:'window',at:4.5,width:3,sill:3,head:7},
 {id:'door',wall:'w',kind:'door',at:11.5,width:3,sill:0,head:7}];
 if(kind==='sliver')b.openings.push({id:'tiny',wall:'w',kind:'passage',at:6.500025,width:.99995,sill:3,head:7});
 const roof=(id,r,plate,pitch=0)=>({id,roof:id,kind:'shed',rect:r,ridge:'y',plate,pitch,low_side:'x0',overhang:1,level:'L'});
 if(kind==='step')b.roof.sections=[{...roof('low',[0,0,10,12],6),overhang:0},{...roof('high',[10,0,20,12],9),overhang:0}];
 if(kind==='slope')b.roof.sections=[roof('slope',[0,0,20,12],9,4)];
 return {buildings:[b],site:{},materials:{},neighbourhoodType:{id:'fixture',template:'fixture'},turn};
}
function wallTriangles(out,plan,turn){
 const tris=[],baked=extractExterior(out,plan,'high');
 for(const g of Object.values(baked))for(const range of g.userData.partRanges.filter(r=>r.kind==='wall_skin')){
  const p=g.attributes.position;
  for(let i=range.start;i<range.start+range.count;i+=3){const t=[0,1,2].map(k=>{
   const v=new THREE.Vector3().fromBufferAttribute(p,g.index.getX(i+k)).divideScalar(.3048);
   return new THREE.Vector3(v.x*Math.cos(turn)-v.z*Math.sin(turn),v.y,v.x*Math.sin(turn)+v.z*Math.cos(turn));});
   const n=t[1].clone().sub(t[0]).cross(t[2].clone().sub(t[0]));if(n.length()>1e-7&&t.every(p=>Math.abs(p.z)<=.501))tris.push({t,n:n.clone().normalize(),area:n.length()/2});}
 }
 Object.values(baked).forEach(g=>g.dispose());return tris;
}
const hash=out=>{const h=createHash('sha256');out.root.traverse(o=>{if(o.isMesh){const a=o.geometry.attributes.position;h.update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));}});return h.digest('hex');};
for(const footprint of [true,false])for(const kind of ['openings','step','slope','rotated','sliver'])await test(kind+' footprint='+footprint,async()=>{
 const plan=fixture(kind,footprint),{turn}=plan;delete plan.turn;
 const build=async(module,p,options={viewing:true,exteriorBake:true})=>{const out=module.buildTwin(p,input.kit,'high',options);await out.ready;return out;};
 for(const mode of ['household','volume']){
  const p=structuredClone(plan);if(mode==='household')delete p.neighbourhoodType;else p.neighbourhoodType.volume=true;
  const a=await build({buildTwin},p),b=await build(HEAD,p);
  assert.equal(hash(a),input.hashes[footprint+':'+kind+':'+mode],mode+' frozen HEAD positions');assert.equal(hash(a),hash(b),mode+' positions');console.log('HASH '+JSON.stringify({kind,footprint,mode,hash:hash(b)}));disposeBuiltTwin(a);disposeBuiltTwin(b);
 }
 const current=await build({buildTwin},plan),before=await build(HEAD,plan);
 const now=wallTriangles(current,plan,turn),old=wallTriangles(before,plan,turn);
 const front=rows=>rows.filter(r=>Math.abs(r.n.z)>.99).reduce((sum,r)=>sum+r.area,0);
 assert.ok(old.length,'actual wall triangles');assert.ok(Math.abs(front(now)-front(old))<1e-4,'front/back area unchanged');
 const ends=rows=>rows.filter(r=>Math.abs(r.n.x)>.99&&r.t[0].x>1e-4&&r.t[0].x<19.9999);
 const e=ends(now),area=e.reduce((s,r)=>s+r.area,0);
 const expectedPlanes=['openings','rotated','sliver'].includes(kind)?[[3,2],[kind==='sliver'?7:6,2],[10,3.5],[13,3.5]]:kind==='step'?[[10,1.5]]:[];
 for(const r of e){const x=r.t[0].x,row=expectedPlanes.find(([u])=>Math.abs(x-u)<1e-4);assert.ok(row,'no covered interior end at '+x);
  const low=kind==='step'?6:row[0]>=10?0:3,high=kind==='step'?9:7;
  assert.ok(r.t.every(p=>p.y>=low-1e-4&&p.y<=high+1e-4),'only exposed height at '+x);
 }
 for(const [u,expected] of expectedPlanes)assert.ok(Math.abs(e.filter(r=>Math.abs(r.t[0].x-u)<1e-4).reduce((a,r)=>a+r.area,0)-expected)<.005,'exposed area at '+u);
 console.log('ENDS '+JSON.stringify({kind,footprint,old:ends(old).reduce((s,r)=>s+r.area,0),area,count:e.length,planes:[...new Set(e.map(r=>r.t[0].x.toFixed(4)))]}));
 const expected=['openings','rotated','sliver'].includes(kind)?11:kind==='step'?1.5:0;
 assert.ok(Math.abs(area-expected)<.005,`exposed end area ${area} expected ${expected}`);
 disposeBuiltTwin(current);disposeBuiltTwin(before);
});
console.log(JSON.stringify({passed,failed}));process.exitCode=failed?1:0;
"""

def main():
    baseline=subprocess.check_output(['git','show','HEAD:chauffeur/static/twin/twin_generator.js'],cwd=ROOT.parent).decode('utf-8')
    code,output=run_node(DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),baseline=baseline,hashes=HEAD_POSITION_HASHES),timeout=240)
    print(output)
    return code

if __name__=='__main__':sys.exit(main())
