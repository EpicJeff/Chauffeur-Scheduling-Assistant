"""Invented camera seed, multipart frames and capture readiness (no browser)."""
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.demo_capture import isolated_data, OPT_IN_SHOTS, SHOTS, SURFACE_STATE
from tools.demo_seed import demo_camera_frame, seed, seed_camera, DEMO_CAMERA_ENTITY
from PIL import Image


def main():
    frames = [demo_camera_frame(n) for n in (0, 20)]
    assert frames[0] != frames[1]
    assert all(Image.open(io.BytesIO(f)).size == (640, 360) for f in frames)
    for shot in ('twin-camera-live', 'twin-security-cameras'):
        assert shot in OPT_IN_SHOTS and shot not in SHOTS
    assert 'data-state="mjpeg"' in SURFACE_STATE
    # Run the capture guard against the same DOM rig as the live-camera tests.
    sys.path.insert(0, str(ROOT / 'tests'))
    from twin_live_node_rig import run
    assert run(r'''
location.pathname='/house/twin';
window.__twin={ready:true,plan:{buildings:[{id:'synth-house'}]},stats:()=>({triangles:1})};
document.body.append(document.createElement('canvas'));
const ready=eval('('+config.guard+')');
for(const shot of ['twin-camera-live','twin-security-cameras']) {
 const root=document.createElement('div');document.body.append(root);
 const card=document.createElement('div');root.append(card);
 if(shot==='twin-camera-live') root.setAttribute('data-ring','');
 else card.className='twin-security-card';
 const img=document.createElement('img');card.append(img);img.naturalWidth=640;
 card.setAttribute('data-state','connecting');assert.equal(ready({shot,final:true}).ready,false);
 card.setAttribute('data-state','still');assert.equal(ready({shot,final:true}).ready,false);
 card.setAttribute('data-state','mjpeg');img.naturalWidth=0;assert.equal(ready({shot,final:true}).ready,false);
 img.naturalWidth=640;assert.equal(ready({shot,final:true}).ready,true);
 card.hidden=true;assert.equal(ready({shot,final:true}).ready,false);root.remove();
}
console.log('ok both capture guards require visible MJPEG media with decoded dimensions');
process.exit(0);
''', {'guard': SURFACE_STATE}) == 0
    with isolated_data():
        data, fake = seed()
        from services import ha_api, twin_store, camera_webrtc
        previous_fetch, previous_stream = ha_api.fetch_binary, ha_api.stream_binary
        forwarded = []

        def other_fetch(path, **kw):
            if path == '/api/demo-other-still':
                forwarded.append((path, kw))
                return b'other frame', 'image/png'
            return previous_fetch(path, **kw)

        def other_stream(path, **kw):
            if path == '/api/demo-other-stream':
                forwarded.append((path, kw))
                return 'other stream'
            return previous_stream(path, **kw)

        ha_api.fetch_binary, ha_api.stream_binary = other_fetch, other_stream
        seed_camera(fake)
        assert ha_api.fetch_binary('/api/demo-other-still', limit=10) == (b'other frame', 'image/png')
        assert ha_api.stream_binary('/api/demo-other-stream', timeout=2) == 'other stream'
        assert forwarded == [('/api/demo-other-still', {'limit': 10}), ('/api/demo-other-stream', {'timeout': 2})]
        assert fake.states[DEMO_CAMERA_ENTITY]['attributes']['friendly_name'] == 'Porch camera'
        assert camera_webrtc.client_config(DEMO_CAMERA_ENTITY) == {'ice_servers': [], 'stream_types': ['mjpeg']}
        model = twin_store.current_model()
        placed = next(d for d in model['buildings'][0]['devices'] if d['device'] == 'demo-porch-camera')
        assert placed.get('state') != 'ghost', placed
        assert model['camera_views'][DEMO_CAMERA_ENTITY]['aim'] == [10, -24, 3]
        picture, mime = ha_api.fetch_binary('/api/camera_proxy/' + DEMO_CAMERA_ENTITY)
        assert mime == 'image/jpeg' and picture == frames[0]
        stream = ha_api.stream_binary('/api/camera_proxy_stream/' + DEMO_CAMERA_ENTITY)
        assert 'boundary=demo-frame' in stream.headers['Content-Type']
        chunks = stream.iter_content()
        assert next(chunks).startswith(b'--demo-frame\r\nContent-Type: image/jpeg\r\n')
        stream.close()
        assert list(chunks) == []
        # Exercise the real live-layout and gated still/config entry points.
        from fastapi.testclient import TestClient
        from services import storage
        import main as app_main
        client = TestClient(app_main.app)
        headers = {'X-Member-Token': storage.create_member_token('avery')}
        layout = client.get('/api/house/live', headers=headers)
        assert layout.status_code == 200, layout.text
        camera = next(m for m in layout.json()['markers'] if m['entity_id'] == DEMO_CAMERA_ENTITY)
        assert camera['kind'] == 'camera' and camera['name'] == 'Porch camera' and camera['at']
        still = client.get('/api/house/camera/' + DEMO_CAMERA_ENTITY, headers=headers)
        assert still.status_code == 200 and still.content == frames[0]
        config = client.get('/api/house/camera/' + DEMO_CAMERA_ENTITY + '/webrtc/config', headers=headers)
        assert config.status_code == 200 and config.json()['stream_types'] == ['mjpeg']
        client.close()
        print('ok invented camera placement, MJPEG-only capabilities, JPEG and closable multipart stream')
    return 0


if __name__ == '__main__':
    sys.exit(main())
