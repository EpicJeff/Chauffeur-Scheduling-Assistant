"""Offline Chromium look/interaction check: invented yard, no app or HA service."""
import functools
import http.server
import os
from pathlib import Path
import re
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]

PAGE = r"""<!doctype html><html data-twin-wall><head><meta charset="utf-8">
<style>__CSS__
body {margin:0;background:#111318} main {width:100vw;height:100vh} canvas{display:block}
</style><script type="importmap">{"imports":{"three":"/static/vendor/three-r187/three.module.js","three/addons/":"/static/vendor/three-r187/addons/"}}</script>
</head><body><main></main><script type="module">
import * as T from 'three';
import {mountMowers} from '/static/twin/live/mowers.js';
const scene=new T.Scene();scene.background=new T.Color('#192329');
const camera=new T.PerspectiveCamera(40,innerWidth/innerHeight,.1,200);camera.position.set(12,15,17);camera.lookAt(0,0,0);
const renderer=new T.WebGLRenderer({antialias:true});renderer.setSize(innerWidth,innerHeight);document.querySelector('main').append(renderer.domElement);
scene.add(new T.HemisphereLight('#d9e5ff','#34422b',2));const sun=new T.DirectionalLight('#fff0d4',3);sun.position.set(7,10,5);scene.add(sun);
const ground=new T.Mesh(new T.PlaneGeometry(22,20).rotateX(-Math.PI/2),new T.MeshStandardMaterial({color:'#425b3c',roughness:1}));ground.userData.terrain=true;scene.add(ground);
const model=new T.Group();model.userData.pieceId='robot';
const body=new T.Mesh(new T.BoxGeometry(.8,.24,.58),new T.MeshStandardMaterial({color:'#d66c32',roughness:.55}));body.position.y=.2;model.add(body);
const lid=new T.Mesh(new T.BoxGeometry(.43,.13,.4),new T.MeshStandardMaterial({color:'#303538'}));lid.position.set(0,.36,.02);model.add(lid);
for(const x of [-.39,.39])for(const z of [-.2,.2]){const wheel=new T.Mesh(new T.CylinderGeometry(.15,.15,.12,10).rotateZ(Math.PI/2),new T.MeshStandardMaterial({color:'#1e2224'}));wheel.position.set(x,.15,z);model.add(wheel);}
scene.add(model);
const dockNode=new T.Mesh(new T.BoxGeometry(1,.04,.85),new T.MeshStandardMaterial({color:'#8b9595'}));dockNode.position.set(-1.83,.02,-.61);scene.add(dockNode);
const mower={id:'robot',name:'Yard mower',object_kind:'mower',at:[0,0],mower_entity:'lawn_mower.yard',dock:'dock',gps_anchor:{lat:40,lon:-75}};
const dock={id:'dock',object_kind:'mower_dock',at:[-6,2],rotation:0};
const states={'lawn_mower.yard':{state:'mowing',attributes:{supported_features:7}},'sensor.battery':{state:'78'},'sensor.progress':{state:'31'},
 'device_tracker.yard':{state:'not_home',last_updated:new Date().toISOString(),attributes:{latitude:40+14/3.28084/110540,longitude:-75+8/3.28084/(111320*Math.cos(40*Math.PI/180))}}};
const layout={available:true,can_edit_house:true,devices:[{entity_id:'lawn_mower.yard',offered:true}],mower_sources:{robot:{mower:'lawn_mower.yard',position:'device_tracker.yard',battery:'sensor.battery',progress:'sensor.progress'}}};
const listeners=new Set(),calls=[],ops=[];
const live={peek:()=>states,layout:()=>layout,stale:()=>false,subscribe:f=>{listeners.add(f);return()=>listeners.delete(f);},control:async(...a)=>{calls.push(a);return true;}};
const view={scene,camera,renderer3:renderer,plan:{buildings:[],site:{furniture:[mower,dock]}},site:{front_bearing_deg:180},pick:()=>null,render:()=>renderer.render(scene,camera)};
const layer=mountMowers({view,live,edit:async op=>{ops.push(op);return{};}});
renderer.setAnimationLoop(()=>{layer.draw();renderer.render(scene,camera);});
window.fixture={layer,states,listeners,calls,ops,view,model};window.ready=true;
</script></body></html>"""


def run():
    from playwright.sync_api import sync_playwright
    css = re.search(r'<style>(.*?)</style>', (ROOT / 'templates/house_twin.html').read_text(encoding='utf-8'), re.S)[1]
    page_html = PAGE.replace('__CSS__', css).encode('utf-8')

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/':
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(page_html)
            else:
                super().do_GET()

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    output = Path(os.environ.get('MOWER_REVIEW_OUTPUT') or tempfile.mkdtemp(prefix='mower-look-'))
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--use-angle=gl', '--enable-gpu', '--ignore-gpu-blocklist'])
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080}, color_scheme='dark')
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.wait_for_function('window.ready')
                page.locator('[data-mower-label="robot"]').click()
                sheet = page.locator('[data-mower-card="robot"]')
                assert 'Battery: 78%' in sheet.inner_text()
                assert 'Progress: 31%' in sheet.inner_text()
                assert sheet.get_by_role('button', name='Pin to dock', exact=True).is_disabled()
                sheet.get_by_role('button', name='Start', exact=True).click()
                assert page.evaluate('fixture.calls[0][1]') == 'start_mowing'
                for button in sheet.get_by_role('button').all():
                    box = button.bounding_box()
                    assert box and box['x'] >= 0 and box['y'] >= 0 and box['x'] + box['width'] <= 1920 and box['y'] + box['height'] <= 1080
                page.screenshot(path=str(output / 'mower-sheet-wall.png'))
                page.evaluate("fixture.states['device_tracker.yard'].last_updated=new Date(Date.now()-130000).toISOString(); fixture.layer.update()")
                assert 'Position stale' in sheet.inner_text()
                page.screenshot(path=str(output / 'mower-stale-wall.png'))
                page.evaluate('fixture.layer.stop()')
                assert page.locator('[data-mower-card]').count() == 0
                assert page.evaluate('fixture.listeners.size') == 0
                assert not errors, errors
                print(f'Offline dark wall sheet, service, stale state and cleanup passed; pictures: {output}')
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == '__main__':
    run()
