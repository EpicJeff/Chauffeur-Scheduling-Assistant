"""Invented house shared by the new detail geometry tests. Scratch stays in TEMP."""
import json
from pathlib import Path
import sys
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PRELUDE = r"""
const roof = await import(file('static/twin/twin_roof.js'));
const detail = await import(file('static/twin/house_pieces.js'));
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const section={id:'roof',kind:'gable',rect:[0,0,40,30],ridge:'x',pitch:6,plate:10,overhang:0};
const square=[[0,0],[40,0],[40,30],[0,30]];
function house(){return {schema:2,units:'ft',site:{},buildings:[{id:'b',position:[0,0],rotation:0,base:0,
  levels:[{id:'L',elevation:0,ceiling:10,outline:square}],
  walls:square.map((p,i)=>({id:'w'+i,from:p,to:square[(i+1)%4],level:'L',height:10,thickness:.5,exterior:true})),
  rooms:[{id:'r',level:'L',polygon:square}],openings:[],roof:{sections:[structuredClone(section)],extensions:[]}}]};}
const near=(a,b,msg='')=>assert.ok(Math.abs(a-b)<1e-5,`${msg} ${a} != ${b}`);
const kit=config.kit;
async function build(plan,options={}){const t=buildTwin(plan,kit,'high',{viewing:true,...options});await t.ready;return t;}
function triangles(t){let n=0;t.root.traverse(o=>{if(o.isMesh)n+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;});return n;}
function vertices(t,kind){const out=[];for(const row of t.pieces.values())for(const o of row)if(o.userData.kind===kind){const p=o.geometry.attributes.position;for(let i=0;i<p.count;i++)out.push([p.getX(i),p.getY(i),p.getZ(i)]);}return out;}
"""


def test(driver, extra=None):
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    return run(PRELUDE + driver, {'kit': kit, **(extra or {})}, timeout=90)
