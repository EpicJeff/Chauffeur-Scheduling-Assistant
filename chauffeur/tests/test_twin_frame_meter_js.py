"""The frame meter (?perf=1) runs in node against a small DOM double: numbers, render scale, software warning."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SCRIPT = r"""
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const node = tag => ({ tag, style: {}, children: [], listeners: {}, textContent: '', removed: false,
  append(...kids) { this.children.push(...kids); }, appendChild(kid) { this.children.push(kid); return kid; },
  addEventListener(name, fn) { this.listeners[name] = fn; }, remove() { this.removed = true; } });
globalThis.document = { createElement: node };
const { mountFrameMeter } = await import(pathToFileURL(process.argv[2]).href);
let passed = 0;
const check = (name, fn) => { fn(); ++passed; console.log('  ok  ', name); };
const mount = (gpu, lighting) => {
  const host = node('div'), ratios = [];
  const renderer3 = { domElement: { width: 1920, height: 1080 }, setPixelRatio: r => ratios.push(r) };
  const meter = mountFrameMeter(host, { renderer3, gpu, tier: 'low', pixelRatio: 1,
    stats: () => ({ drawCalls: 812, triangles: 240000 }), lighting });
  const [text, button] = host.children[0].children;
  return { host, ratios, meter, text, button, box: host.children[0] };
};

check('reports_frame_time_script_time_draws_and_size', () => {
  const m = mount('ANGLE (Broadcom, V3D 7.1)');
  const start = performance.now();
  // 20 frames, 50 ms apart, 30 ms of script each, one 200 ms hitch in the last half-second window.
  let now = start;
  for (let i = 0; i < 20; ++i) { now += i === 17 ? 200 : 50; m.meter.frame(now, 30); }
  const lines = m.text.textContent.split('\n');
  assert.match(lines[0], /fps/); assert.match(lines[0], /worst 200/);
  assert.equal(lines[1], 'script 30.0 ms a frame');
  assert.equal(lines[2], '812 draws   240000 triangles');
  assert.equal(lines[3], '1920 x 1080 px   tier low');
  assert.equal(lines[4], 'ANGLE (Broadcom, V3D 7.1)');
  assert.equal(lines.length, 5, 'no software warning on a real GPU');
});

check('render_scale_cycles_and_stop_restores_it', () => {
  const m = mount('gpu');
  assert.match(m.button.textContent, /100%/);
  m.button.listeners.click(); assert.match(m.button.textContent, /75%/);
  m.button.listeners.click(); assert.match(m.button.textContent, /50%/);
  m.button.listeners.click(); assert.match(m.button.textContent, /100%/);
  assert.deepEqual(m.ratios, [.75, .5, 1]);
  m.meter.stop();
  assert.equal(m.box.removed, true); assert.equal(m.ratios.at(-1), 1);
});

check('software_renderer_is_called_out', () => {
  const m = mount('Google SwiftShader');
  let now = performance.now();
  for (let i = 0; i < 12; ++i) { now += 60; m.meter.frame(now, 1); }
  assert.match(m.text.textContent, /SOFTWARE RENDERING/);
});
check('lighting_status_is_sampled_only_when_the_meter_writes', () => {
  let status, reads=0;
  const m = mount('gpu',()=>{reads++;return status;});
  let now=performance.now();
  m.meter.frame(now+100,0);
  assert.equal(reads,0);
  const cases=[
    [{state:'waiting for plants'},'waiting for plants'],
    [{state:'waiting for sign-in'},'waiting for sign-in'],
    [{state:'waiting for the yard'},'waiting for the yard'],
    [{state:'loading',step:'layout'},'loading, layout'],
    [{state:'loading',step:'bake list'},'loading, bake list'],
    [{state:'loading',step:'pages',done:2,total:7},'loading, pages (2 of 7)'],
    [{state:'loading',step:'shaders'},'loading, shaders'],
    [{state:'missing',key:'1a2b3c4d'},'no bake for this house (key 1a2b3c4d)'],
    [{state:'baked',lamps:29,total:29,stale:0},'baked, 29 of 29 lamps'],
    [{state:'baked',lamps:10,total:29,stale:19,starts:3},'baked, 10 of 29 lamps, 19 out of date, started 3 times'],
    [{state:'failed',reason:'Could not read the bake manifest'},'failed: Could not read the bake manifest'],
    [{state:'offline'},'offline'],
    [{state:'partial',reason:'receivers-changed',pieces:3,totalPieces:412,vertices:12,totalVertices:900,names:['yard: driveway'],tryingAgain:true},'partly baked, 3 of 412 pieces on Low (yard: driveway), trying again'],
    [{state:'partial',pieces:3,totalPieces:412,fullLow:true},'Low, 3 of 412 pieces changed or unmatched; whole house on Low'],
    [{state:'ready',updating:true},'ready, updating'],
    [{state:'ready',updating:true,lightCover:true,fullLow:false,pieces:0},'ready, Low light cover, updating'],
    [{state:'off (Unlit)'},'off (Unlit)'],
  ];
  for(const [value,label] of cases){
    status=value;m.meter.frame(now+=501,0);
    assert.equal(m.text.textContent.split('\n').at(-1),`lighting: ${label}`);
  }
  assert.equal(reads,cases.length);
});
console.log(`${passed}/4 passed`);
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, 'meter.mjs')
        with open(script, 'w', encoding='utf-8') as f:
            f.write(SCRIPT)
        r = subprocess.run(['node', script, os.path.join(ROOT, 'static', 'twin', 'frame_meter.js')],
                           capture_output=True, text=True, encoding='utf-8')
    print(r.stdout + r.stderr)
    sys.exit(0 if r.returncode == 0 and '4/4 passed' in r.stdout else 1)


if __name__ == '__main__':
    main()
