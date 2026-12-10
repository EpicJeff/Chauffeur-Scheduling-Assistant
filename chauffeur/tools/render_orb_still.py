"""Render the Argyle orb stills from the shipped shader, in headless Chrome.

Run from chauffeur/:
  python tools/render_orb_still.py                 # rebuild both stills
  python tools/render_orb_still.py --dark 1 --out static/argyle_orb_still_dark.png
  python tools/render_orb_still.py --cost          # translated shader size
  python tools/render_orb_still.py --compare-light <old argyle_orb.js>

The fragment shader is read out of static/argyle_orb.js, so a still is always
the live renderer's idle frame (uTime 1.5, the value a new orb starts at) on a
transparent ground, 192 px square, framed like the 170% canvas behind the glyph.
--compare-light renders the old shader at --old-dark and the new one at uDark 0
in every state and reports the largest per-channel difference, the check that
a dark-only retune left the light look alone. Before the renderer read the page
theme it drew every page at uDark 0.5, so that is the old light look:
  python tools/render_orb_still.py --compare-light old_argyle_orb.js --old-dark 0.5
"""
import argparse
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'static' / 'argyle_orb.js'
STILLS = {0: ROOT / 'static' / 'argyle_orb_still.png', 1: ROOT / 'static' / 'argyle_orb_still_dark.png'}
SIZE = 192
MAX_BYTES = 40 * 1024
STATES = {  # argyle_orb.js TARGETS, settled
    'idle': dict(swirl=0, ripple=0, glow=0, level=0),
    'listening': dict(swirl=0.15, ripple=1, glow=0.2, level=0.55),
    'thinking': dict(swirl=1, ripple=0.15, glow=0.6, level=0),
    'speaking': dict(swirl=0.3, ripple=0.35, glow=1, level=0.7),
}
CHROME_ARGS = ['--use-angle=gl', '--enable-gpu', '--ignore-gpu-blocklist']

PAGE = """<!doctype html><html><body style="margin:0;background:transparent">
<canvas id="c"></canvas>
<script>
window.orbRender = function (vs, fs, jobs, size) {
  const c = document.getElementById('c');
  c.width = size; c.height = size;
  const gl = c.getContext('webgl', { premultipliedAlpha: true, alpha: true, antialias: false,
                                     depth: false, stencil: false, preserveDrawingBuffer: true });
  if (!gl) return { error: 'no webgl' };
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const v = sh(gl.VERTEX_SHADER, vs), f = sh(gl.FRAGMENT_SHADER, fs);
  const p = gl.createProgram(); gl.attachShader(p, v); gl.attachShader(p, f); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  gl.useProgram(p);
  const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(p, 'a'); gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U = n => gl.getUniformLocation(p, n);
  const dbg = gl.getExtension('WEBGL_debug_shaders');
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const out = { frames: [], translated: dbg ? dbg.getTranslatedShaderSource(f) : null,
                renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER) };
  for (const j of jobs) {
    gl.viewport(0, 0, size, size);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(U('uRes'), size, size);
    gl.uniform1f(U('uTime'), j.time); gl.uniform1f(U('uLevel'), j.level);
    gl.uniform1f(U('uSwirl'), j.swirl); gl.uniform1f(U('uRipple'), j.ripple);
    gl.uniform1f(U('uGlow'), j.glow); gl.uniform1f(U('uDark'), j.dark);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const px = new Uint8Array(size * size * 4);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, px);
    let s = ''; for (let i = 0; i < px.length; i += 8192) s += String.fromCharCode.apply(null, px.subarray(i, i + 8192));
    out.frames.push(btoa(s));
  }
  return out;
};
</script></body></html>"""


def shaders(js_text):
    """The VS and FS strings exactly as argyle_orb.js compiles them."""
    vs = re.search(r"const VS = '([^']*)';", js_text).group(1)
    fs = re.search(r'const FS = `(.*?)`;', js_text, re.S).group(1)
    return vs, fs


def render(sources, jobs, size=SIZE):
    """[(vs, fs)] x [uniform dicts] -> per source: (frames as premultiplied RGBA bytes, bottom row first,
    translated FS source, renderer)."""
    import base64
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', args=CHROME_ARGS)
        try:
            for vs, fs in sources:
                page = browser.new_page()  # one context per shader, as on a page
                page.set_content(PAGE)
                got = page.evaluate('([vs, fs, jobs, size]) => window.orbRender(vs, fs, jobs, size)',
                                    [vs, fs, jobs, size])
                page.close()
                if 'error' in got:
                    raise RuntimeError(got['error'])
                results.append(([base64.b64decode(f) for f in got['frames']], got['translated'], got['renderer']))
        finally:
            browser.close()
    return results


def to_image(raw, size=SIZE):
    """readPixels output (premultiplied, bottom row first) -> straight-alpha RGBA image, top row first."""
    from PIL import Image
    img = Image.frombytes('RGBA', (size, size), raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    px = bytearray(img.tobytes())
    for i in range(0, len(px), 4):
        a = px[i + 3]
        if 0 < a < 255:
            for k in range(3):
                px[i + k] = min(255, (px[i + k] * 255 + a // 2) // a)
        elif a == 0:
            px[i] = px[i + 1] = px[i + 2] = 0
    return Image.frombytes('RGBA', (size, size), bytes(px))


def encode(img):
    """Smallest of lossless and a 256-colour palette PNG that fits the budget."""
    buf = io.BytesIO()
    img.save(buf, 'PNG', optimize=True)
    if buf.tell() < MAX_BYTES:
        return buf.getvalue()
    from PIL import Image
    q = img.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    buf = io.BytesIO()
    q.save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def idle_job(dark):
    return dict(STATES['idle'], time=1.5, dark=float(dark))


def write_still(dark, out, js_text):
    (frames, _, renderer), = render([shaders(js_text)], [idle_job(dark)])
    data = encode(to_image(frames[0]))
    if len(data) >= MAX_BYTES:
        raise SystemExit(f'{out}: {len(data)} bytes, over the 40 KB budget')
    Path(out).write_bytes(data)
    print(f'{out}: {len(data)} bytes, uDark {dark}, {renderer}')


def compare_light(old_js, new_js, old_dark=0.0):
    jobs = [dict(v, time=t) for v in STATES.values() for t in (1.5, 4.25, 9.0)]
    (old, _, _), = render([shaders(old_js)], [dict(j, dark=old_dark) for j in jobs])
    (new, _, renderer), = render([shaders(new_js)], [dict(j, dark=0.0) for j in jobs])
    worst = 0
    for a, b in zip(old, new):
        worst = max(worst, max(abs(x - y) for x, y in zip(a, b)))
    print(json.dumps({'frames': len(jobs), 'max_channel_diff': worst, 'renderer': renderer}))
    return worst


def cost(js_text):
    (_, translated, renderer), = render([shaders(js_text)], [idle_job(0)])
    fs = shaders(js_text)[1]
    body = translated or ''
    stats = {
        'renderer': renderer,
        'glsl_chars': len(fs),
        'translated_chars': len(body),
        'translated_lines': body.count('\n'),
        'translated_statements': body.count(';'),
        'samplers': len(re.findall(r'\bsampler(2D|Cube)\b', fs)),
    }
    print(json.dumps(stats))
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--js', default=str(JS))
    ap.add_argument('--dark', type=float, choices=(0.0, 1.0))
    ap.add_argument('--out')
    ap.add_argument('--cost', action='store_true')
    ap.add_argument('--compare-light', metavar='OLD_JS')
    ap.add_argument('--old-dark', type=float, default=0.0,
                    help='uDark the old renderer drew light pages at (0.5 while it was hard-wired)')
    args = ap.parse_args(argv)
    js_text = Path(args.js).read_text(encoding='utf-8')
    if args.cost:
        cost(js_text)
        return 0
    if args.compare_light:
        worst = compare_light(Path(args.compare_light).read_text(encoding='utf-8'), js_text, args.old_dark)
        return 0 if worst <= 1 else 1
    if args.dark is not None:
        write_still(int(args.dark), args.out or STILLS[int(args.dark)], js_text)
        return 0
    for dark, out in STILLS.items():
        write_still(dark, out, js_text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
