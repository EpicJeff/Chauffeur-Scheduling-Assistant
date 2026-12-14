"""Render the actual viewer controls on desk and wall; editor stays silent."""
import os
import sys
import tempfile
import re
from pathlib import Path
from html.parser import HTMLParser

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_sound_page_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        if 'id' in row:
            self.ids[row['id']] = (tag, row)

if __name__ == '__main__':
    from fastapi.testclient import TestClient
    import main
    main.trigger_background_refresh = lambda *a, **k: None
    client = TestClient(main.app)
    pages = []
    for query in ['', '?panel=true&kiosk=true']:
        response = client.get('/house/twin' + query)
        assert response.status_code == 200, response.status_code
        tags = Tags(response.text).ids
        assert tags['twin-modes'][0] == 'fieldset'
        assert 'twin-sound' not in tags
        assert 'twin-sound-toggle' not in tags
        assert ':not(#twin-sound)' not in response.text
        pages.append(response.text)
        print('PASS viewer sound controls ' + (query or 'desk'))
    response = client.get('/house/editor')
    assert response.status_code == 200
    assert 'twin-sound' not in Tags(response.text).ids
    print('PASS editor has no sound controls')
    view_source = (Path(__file__).resolve().parents[1] / 'static/twin/twin_view.js').read_text(encoding='utf-8')
    sound_args = view_source.split('const soundArgs = {', 1)[1].split('};', 1)[0]
    assert re.search(r'\blevel:\s*null\b', sound_args), 'soundArgs declares its shared view level'
    print('PASS soundArgs declares level')
    if '--screenshots' in sys.argv:
        from playwright.sync_api import sync_playwright
        output = Path(sys.argv[sys.argv.index('--screenshots') + 1])
        output.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1400, 'height': 900}, color_scheme='dark')
            page = context.new_page()
            root = Path(__file__).resolve().parents[1]
            def route_static(route):
                from urllib.parse import urlparse
                path = urlparse(route.request.url).path
                if path.startswith('/static/'):
                    asset = (root / path.lstrip('/')).resolve()
                    if asset.is_relative_to(root / 'static') and asset.is_file():
                        route.fulfill(path=str(asset), headers={'Access-Control-Allow-Origin': '*'})
                        return
                route.abort()
            context.route('**/*', route_static)
            for name, html in zip(['desk', 'wall'], pages):
                html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S | re.I)
                page.set_content(html)
                page.add_style_tag(path=str(root / 'static/tailwind.css'))
                page.add_script_tag(type='importmap', content='{"imports":{"three":"http://twin.test/static/vendor/three-r187/three.module.js","three/addons/":"http://twin.test/static/vendor/three-r187/addons/"}}')
                page.evaluate("""async () => {
                  const THREE=await import('http://twin.test/static/vendor/three-r187/three.module.js');
                  const {mountSound}=await import('http://twin.test/static/twin/sound/mount.js');
                  const {mountLive}=await import('http://twin.test/static/twin/live/live.js');
                  const canvas=document.createElement('canvas');document.getElementById('twin-canvas').append(canvas);
                  const view={ready:true,tier:'low',plan:{buildings:[]},scene:new THREE.Scene(),
                    camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()},
                    renderer3:{domElement:canvas},groups:{levels:{}},render(){}};
                  window.__soundTest=view;view.sound=mountSound(view);
                  view.live=await mountLive(view,{api:async path=>({ok:true,json:async()=>path==='api/house/live'
                    ? {available:true,devices:[],markers:[],rooms:[]} : {states:{}}})});
                  view.live.setModes([]);
                }""")
                sound = page.locator('[data-mode="sound"]')
                assert sound.is_visible()
                assert page.locator('#twin-sound-volume').count() == 0
                page.screenshot(path=str(output / f'sound-{name}-off.png'))
                sound.click()
                slider = page.locator('#twin-sound-volume')
                assert slider.is_visible()
                assert slider.bounding_box()['height'] >= 44
                assert page.locator('#twin-sound-env').bounding_box()['height'] >= 44
                page.screenshot(path=str(output / f'sound-{name}-on.png'))
                page.evaluate('() => {window.__soundTest.sound.stop();window.__soundTest.live.stop()}')
                print('PASS dark ' + name + ' sound control layout')
            browser.close()
