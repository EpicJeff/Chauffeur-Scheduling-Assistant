"""Render Argyle Drop stills from the live ES module in headless Chrome.

Run from chauffeur/ or repo root:
  python tools/render_character_stills.py

Outputs under static/argyle_stills/ (WebP, transparent ground, fetched only when used):
  - {idle,listening,thinking,speaking,done,couldnt,asking}_{light,dark}.webp (256x256, HOME_CAMERA)
  - small_{light,dark}.webp (128x128, SMALL_CAMERA, face-forward for 44 px tab bar & grid tile)
"""
import argparse
import base64
import functools
import http.server
import io
import json
import socketserver
import sys
import threading
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / 'static' / 'argyle_stills'
CHROME_ARGS = ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist']

HOME_SIZE = 256
SMALL_SIZE = 128
MAX_STILL_BYTES = 35 * 1024

STATE_POSES = [
    ('idle',      0.00, 0.00),
    ('listening', 0.40, 0.35),
    ('thinking',  0.55, 0.00),
    ('speaking',  0.35, 0.48),
    ('done',      0.40, 0.00),
    ('couldnt',   1.25, 0.00),
    ('asking',    0.35, 0.00),
]

PAGE_HTML = """<!doctype html>
<html><head><link rel="icon" href="data:,"></head><body style="margin:0;background:transparent">
<canvas id="c" width="256" height="256"></canvas>
<script type="module">
import * as THREE from '/static/vendor/three-r187/three.module.js';
import { build, HOME_CAMERA, SMALL_CAMERA, loadMesh } from '/static/argyle_character.js';

const canvas = document.getElementById('c');
const gl = canvas.getContext('webgl2', {
  alpha: true, antialias: true, depth: true, stencil: false,
  premultipliedAlpha: true, preserveDrawingBuffer: true,
});
if (!gl) throw new Error('WebGL2 unavailable');

const renderer = new THREE.WebGLRenderer({
  canvas, context: gl, alpha: true, antialias: true, stencil: false, premultipliedAlpha: true,
});
renderer.setClearColor(0x000000, 0);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NoToneMapping;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 50);

const meshBuf = await loadMesh('/static/argyle_character.mesh.bin');
const ch = build(THREE, { dark: false, mesh: meshBuf });
scene.add(ch.root);
await ch.warm(renderer, camera);

function applyCam(cam) {
  const az = (cam.az * Math.PI) / 180;
  const el = (cam.el * Math.PI) / 180;
  camera.fov = cam.fov;
  camera.aspect = 1;
  camera.updateProjectionMatrix();
  camera.position.set(
    Math.sin(az) * Math.cos(el) * cam.dist,
    cam.targetY + Math.sin(el) * cam.dist,
    Math.cos(az) * Math.cos(el) * cam.dist,
  );
  camera.lookAt(0, cam.targetY, 0);
  camera.updateMatrixWorld();
}

window.__renderStill = ({ size, dark, pose, t, level, small }) => {
  renderer.setPixelRatio(1);
  renderer.setSize(size, size, false);
  applyCam(small ? SMALL_CAMERA : HOME_CAMERA);
  ch.setDark(!!dark);
  const gMesh = ch.root.getObjectByName('ground_contact');
  if (gMesh) gMesh.visible = !small;
  ch.pose(pose, t, level);
  renderer.render(scene, camera);
  gl.finish();
  return canvas.toDataURL('image/png');
};
window.__stillsReady = true;
</script>
</body></html>
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path.split('?')[0] == '/__render.html':
            data = PAGE_HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def render_all(out_dir: Path = OUT_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    srv = ThreadedServer(('127.0.0.1', 0), handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()

    manifest = {}
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(channel='chrome', args=CHROME_ARGS)
            except Exception:
                browser = pw.chromium.launch(args=CHROME_ARGS)
            try:
                page = browser.new_page(viewport={'width': 320, 'height': 320}, device_scale_factor=1)
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.goto(f'http://127.0.0.1:{port}/__render.html', wait_until='networkidle')
                page.wait_for_function('() => !!window.__stillsReady', timeout=30000)
                if errors:
                    raise RuntimeError('Renderer errors: ' + '; '.join(errors))

                jobs = []
                for state, t_val, lvl in STATE_POSES:
                    for dark in (False, True):
                        suffix = 'dark' if dark else 'light'
                        jobs.append((f'{state}_{suffix}.webp', HOME_SIZE, dark, state, t_val, lvl, False))
                for dark in (False, True):
                    suffix = 'dark' if dark else 'light'
                    jobs.append((f'small_{suffix}.webp', SMALL_SIZE, dark, 'idle', 0.0, 0.0, True))

                for filename, size, dark, state, t_val, lvl, small in jobs:
                    data_url = page.evaluate(
                        '(arg) => window.__renderStill(arg)',
                        {'size': size, 'dark': dark, 'pose': state, 't': t_val, 'level': lvl, 'small': small},
                    )
                    raw_png = base64.b64decode(data_url.split(',', 1)[1])
                    img = Image.open(io.BytesIO(raw_png)).convert('RGBA')
                    # Verify transparent background (corners must be alpha == 0)
                    for cx, cy in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
                        if img.getpixel((cx, cy))[3] != 0:
                            raise RuntimeError(f'{filename}: corner ({cx},{cy}) is not transparent (clipping!)')
                    buf = io.BytesIO()
                    img.save(buf, 'WEBP', quality=90, method=6)
                    webp_bytes = buf.getvalue()
                    if len(webp_bytes) > MAX_STILL_BYTES:
                        raise RuntimeError(f'{filename}: {len(webp_bytes)} bytes exceeds {MAX_STILL_BYTES}')
                    out_path = out_dir / filename
                    out_path.write_bytes(webp_bytes)
                    manifest[filename] = {'bytes': len(webp_bytes), 'size': size}
                    print(f'  {filename}: {len(webp_bytes)} bytes ({size}x{size})')
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    total = sum(v['bytes'] for v in manifest.values())
    print(f'Rendered {len(manifest)} stills to {out_dir} (total {total} bytes)')
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', default=str(OUT_DIR))
    args = ap.parse_args(argv)
    render_all(Path(args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
