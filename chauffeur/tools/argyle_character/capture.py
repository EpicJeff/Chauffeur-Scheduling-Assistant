"""Render Argyle Drop (v2) stills, true-size 96 px sheets, round comparisons,
transition strips, 25s WebM clip, and startup/throttled benchmarks in Chrome.

Usage (from chauffeur/ or repo root):
  python chauffeur/tools/argyle_character/capture.py --out <output_dir>
  python chauffeur/tools/argyle_character/capture.py --out <output_dir> --skip-clip
  python chauffeur/tools/argyle_character/capture.py --out <output_dir> --skip-bench --skip-clip

Outputs in <output_dir> (all sheets <= 1800 px wide):
  - drop-true-size.png      (7 states at 96 CSS px, 1:1 with no enlargement, DPR 1/2/3 rows, light & dark, orb first)
  - drop-round.png          (last round HEAD vs this round, large, light & dark, with today's orb beside them + silhouettes)
  - drop-states-large.png   (7 states, labelled, light & dark)
  - drop-looks.png          (default, 3 colour combos, clear & milky, 2 eye shapes, hat & anchors)
  - drop-face.png           (close view: mouth closed/mid/open, eyes open/half/shut, happy/sorry/normal speech)
  - drop-changes.png        (80 ms frame strips: idle -> done -> idle, and asking -> couldnt -> idle)
  - drop-clip.webm          (~25s @ 30fps, 720px wide, <15MB, large left + true 96px right, light -> dark)
  - metrics.json            (budgets, cold compile, shader sizes, 1x/4x/6x CPU throttling, download sizes)
"""
import argparse
import base64
import functools
import gzip
import http.server
import io
import json
import math
import shutil
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
CHAUFFEUR_ROOT = HERE.parents[1]
REPO_ROOT = CHAUFFEUR_ROOT.parent

# Adult theme sky gradients from chauffeur/static/pwa_shell.css & pwa_shell.js
SKY_LIGHT = ((255, 244, 232), (241, 242, 250), (230, 239, 251))
SKY_DARK = ((45, 42, 44), (36, 44, 58), (34, 44, 62))

# Required for Three.js r187 WebGL2 on Windows Chrome
CHROME_ARGS = [
    '--use-angle=d3d11',
    '--enable-gpu',
    '--ignore-gpu-blocklist',
]

# Best expressive frame per state for the 7-state comparison sheets.
# Speaking uses normal mid-speech level 0.48 (within 0.3..0.6), not 1.0!
STATES_BEST = [
    ('idle',      'Idle',      0.00, 0.00),
    ('listening', 'Listening', 0.40, 0.35),
    ('thinking',  'Thinking',  0.55, 0.00),
    ('speaking',  'Speaking',  0.35, 0.48),
    ('done',      'Done',      0.40, 0.00),
    ('couldnt',   'Couldnt',   1.25, 0.00),
    ('asking',    'Asking',    0.35, 0.00),
]

# Look proof sheet tiles
LOOK_TILES = [
    ('Default',             {},                                                                         None,                                       'idle',   0.00, 0.0),
    ('Mint Glass',          {'tint': '#3aa89d', 'milk': '#dcfff8', 'iris': '#167f78'},                  None,                                       'idle',   0.00, 0.0),
    ('Peach Honey',         {'tint': '#d87a56', 'milk': '#fff0dc', 'iris': '#c04e28'},                  None,                                       'idle',   0.00, 0.0),
    ('Sky Cobalt',          {'tint': '#4b86d8', 'milk': '#e4f2ff', 'iris': '#2758d4'},                  None,                                       'idle',   0.00, 0.0),
    ('Clear Finish (0.0)',  {'finish': 0.0},                                                            None,                                       'idle',   0.00, 0.0),
    ('Milky Finish (1.0)',  {'finish': 1.0},                                                            None,                                       'idle',   0.00, 0.0),
    ('Eyes: Round',         {'eyeShape': 'round'},                                                      None,                                       'idle',   0.00, 0.0),
    ('Eyes: Almond',        {'eyeShape': 'almond'},                                                     None,                                       'idle',   0.00, 0.0),
    ('No Tip + Test Hat',   {'tip': False},                                                             {'hat': True},                              'idle',   0.00, 0.0),
    ('Anchors in Asking',   {'tip': False},                                                             {'hat': True, 'glasses': True, 'scarf': True}, 'asking', 0.35, 0.0),
]

# Close-up face sheet: mouth closed/mid/open + eyes open/half/shut + key expressions
FACE_TILES = [
    ('Mouth: Closed (Idle)',  'idle',     0.00,   0.00),
    ('Mouth: Speech 0.45',    'speaking', 0.20,   0.45),
    ('Mouth: Speech 0.85',    'speaking', 0.20,   0.85),
    ('Eyes: Open',            'idle',     0.00,   0.00),
    ('Eyes: Half Blink',      'idle',     2.7333, 0.00),
    ('Eyes: Shut Blink',      'idle',     2.80,   0.00),
    ('Done: Happy Eyes',      'done',     0.40,   0.00),
    ('Couldnt: Sorry Eyes',   'couldnt',  1.25,   0.00),
    ('Thinking: Up & Hm',     'thinking', 0.55,   0.00),
]


def load_git_head_bytes(rel_path: str, fallback: Path) -> bytes:
    """Read HEAD's version of a file from git for authentic last-round vs this-round comparison."""
    try:
        proc = subprocess.run(
            ['git', 'show', f'HEAD:{rel_path}'],
            cwd=str(REPO_ROOT),
            capture_output=True,
            timeout=15,
            check=True,
        )
        return proc.stdout
    except Exception:
        return fallback.read_bytes()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    old_drop_js = b''
    old_drop_mesh = b''

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        path_only = self.path.split('?')[0]
        if path_only == '/tools/argyle_character/_old_drop.js':
            data = self.old_drop_js
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path_only == '/tools/argyle_character/_old_drop.mesh.bin':
            data = self.old_drop_mesh
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_server(root: Path, old_drop_js: bytes, old_drop_mesh: bytes):
    class Handler(QuietHandler):
        pass
    Handler.old_drop_js = old_drop_js
    Handler.old_drop_mesh = old_drop_mesh
    handler = functools.partial(Handler, directory=str(root))
    srv = ThreadedHTTPServer(('127.0.0.1', 0), handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, port


def make_sky_gradient(width: int, height: int, dark: bool) -> Image.Image:
    c0, c1, c2 = SKY_DARK if dark else SKY_LIGHT
    img = Image.new('RGB', (width, height))
    px = img.load()
    split = 0.42
    for y in range(height):
        t = y / max(height - 1, 1)
        if t <= split:
            u = t / split
            col = tuple(int(round(c0[k] + (c1[k] - c0[k]) * u)) for k in range(3))
        else:
            u = (t - split) / (1.0 - split)
            col = tuple(int(round(c1[k] + (c2[k] - c1[k]) * u)) for k in range(3))
        for x in range(width):
            px[x, y] = col
    return img


def load_font(size: int, bold: bool = False):
    candidates = (
        ['C:/Windows/Fonts/segoeuib.ttf', 'C:/Windows/Fonts/arialbd.ttf']
        if bold else
        ['C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/arial.ttf']
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def decode_data_url_png(data_url: str) -> Image.Image:
    raw = base64.b64decode(data_url.split(',', 1)[1])
    return Image.open(io.BytesIO(raw)).convert('RGBA')


def alpha_to_black_silhouette(rgba: Image.Image) -> Image.Image:
    """Turn a transparent character render into a clean crisp black silhouette on white."""
    alpha = rgba.split()[3]
    bg = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
    black = Image.new('RGBA', rgba.size, (18, 16, 26, 255))
    black.putalpha(alpha)
    return Image.alpha_composite(bg, black).convert('RGB')


def composite_over_sky(rgba: Image.Image, dark: bool) -> Image.Image:
    bg = make_sky_gradient(rgba.width, rgba.height, dark).convert('RGBA')
    return Image.alpha_composite(bg, rgba).convert('RGB')


def load_orb_tile(size: int, dark: bool) -> Image.Image:
    """Composite today's Argyle orb PNG over the app sky at the exact requested square size."""
    fname = 'argyle_orb_still_dark.png' if dark else 'argyle_orb_still.png'
    orb_rgba = Image.open(CHAUFFEUR_ROOT / 'static' / fname).convert('RGBA')
    if orb_rgba.size != (size, size):
        orb_rgba = orb_rgba.resize((size, size), Image.Resampling.LANCZOS)
    return composite_over_sky(orb_rgba, dark)


def draw_centered_text(draw: ImageDraw.ImageDraw, cx: int, y: int, text: str, font, fill):
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    draw.text((cx - tw // 2, y), text, fill=fill, font=font)


def build_true_size_sheet(out_path: Path, rows_light: dict, rows_dark: dict):
    """Build drop-true-size.png: 7 states at 96 CSS px, 1:1 with NO enlargement,
    three labelled rows (1x, 2x, 3x) for Light and Dark, with today's orb first in each row.
    Every tile is strictly 96x96 px (CSS 1:1). Width <= 1800 px."""
    tile = 96
    pad = 20
    row_label_w = 72
    gap = 10
    col_hdr_h = 24
    sec_hdr_h = 28
    row_gap = 10

    col_labels = ['Orb'] + [lbl for _, lbl, _, _ in STATES_BEST]
    n_cols = len(col_labels)
    width = pad * 2 + row_label_w + n_cols * tile + (n_cols - 1) * gap
    assert width <= 1800, f'drop-true-size.png width {width} > 1800'

    sec_h = sec_hdr_h + col_hdr_h + 3 * tile + 2 * row_gap + 18
    height = sec_h * 2
    sheet = Image.new('RGB', (width, height))

    hdr_font = load_font(15, bold=True)
    col_font = load_font(13, bold=True)
    row_font = load_font(13, bold=True)
    sub_font = load_font(11, bold=False)

    dpr_rows = [
        (1, '1x', '96 px'),
        (2, '2x', '192->96'),
        (3, '3x', '288->96'),
    ]

    for s_idx, (dark, dpr_map) in enumerate(((False, rows_light), (True, rows_dark))):
        bg = make_sky_gradient(width, sec_h, dark)
        draw = ImageDraw.Draw(bg)
        ink = (243, 242, 247) if dark else (31, 29, 43)
        muted = (183, 180, 201) if dark else (95, 92, 115)
        border = (62, 70, 90) if dark else (210, 210, 228)

        mode = 'Dark' if dark else 'Light'
        draw.text((pad, 8), f'{mode} — True 96 CSS px (1:1, no enlargement) at 1x, 2x, 3x device scale', fill=ink, font=hdr_font)

        # Column headers
        cy_hdr = sec_hdr_h + 2
        for c_idx, c_lbl in enumerate(col_labels):
            x0 = pad + row_label_w + c_idx * (tile + gap)
            draw_centered_text(draw, x0 + tile // 2, cy_hdr, c_lbl, col_font, ink if c_idx > 0 else muted)

        # 3 DPR rows
        orb_96 = load_orb_tile(tile, dark)
        for r_idx, (dpr, r_name, r_sub) in enumerate(dpr_rows):
            y0 = sec_hdr_h + col_hdr_h + r_idx * (tile + row_gap)
            draw.text((pad, y0 + 30), f'DPR {r_name}', fill=ink, font=row_font)
            draw.text((pad, y0 + 48), r_sub, fill=muted, font=sub_font)

            # Col 0: Today's Orb
            x_orb = pad + row_label_w
            bg.paste(orb_96, (x_orb, y0))
            draw.rectangle([x_orb, y0, x_orb + tile - 1, y0 + tile - 1], outline=border, width=1)

            # Cols 1..7: Seven states (exact 96x96; 1x untouched, 2x/3x downsampled to 96 CSS px)
            for idx, (_, img) in enumerate(dpr_map[dpr]):
                x0 = pad + row_label_w + (idx + 1) * (tile + gap)
                thumb = img if img.size == (tile, tile) else img.resize((tile, tile), Image.Resampling.LANCZOS)
                bg.paste(thumb, (x0, y0))
                draw.rectangle([x0, y0, x0 + tile - 1, y0 + tile - 1], outline=border, width=1)

        sheet.paste(bg, (0, s_idx * sec_h))

    sheet.save(out_path, 'PNG', optimize=True)


def build_round_sheet(
    out_path: Path,
    old_light: Image.Image,
    old_dark: Image.Image,
    old_sil: Image.Image,
    new_light: Image.Image,
    new_dark: Image.Image,
    new_sil: Image.Image,
    new_notip_sil: Image.Image,
):
    """Build drop-round.png: Today's Orb vs Last Round (HEAD) vs This Round,
    large, light and dark, plus a silhouette inspection row (old, new, new tip:false)."""
    tile = 520
    pad = 26
    gap = 20
    hdr_h = 42
    label_h = 34
    width = pad * 2 + tile * 3 + gap * 2
    assert width <= 1800, f'drop-round.png width {width} > 1800'

    row_h = tile + label_h + 18
    height = pad + hdr_h + row_h * 3 + pad

    sheet = Image.new('RGB', (width, height), (244, 245, 250))
    draw = ImageDraw.Draw(sheet)
    title_font = load_font(24, bold=True)
    col_font = load_font(19, bold=True)
    ink = (31, 29, 43)

    draw.text((pad, pad - 4), "Drop: Today's Orb vs Last Round vs This Round (Light, Dark & Silhouettes)", fill=ink, font=title_font)

    orb_light = load_orb_tile(tile, False)
    orb_dark = load_orb_tile(tile, True)

    rows = [
        (False, [
            ("Today's Orb (Light)", orb_light),
            ('Last Round (Light)', old_light),
            ('This Round (Light)', new_light),
        ]),
        (True, [
            ("Today's Orb (Dark)", orb_dark),
            ('Last Round (Dark)', old_dark),
            ('This Round (Dark)', new_dark),
        ]),
        (None, [
            ('Last Round Silhouette', old_sil),
            ('This Round Silhouette', new_sil),
            ('This Round (tip: false)', new_notip_sil),
        ]),
    ]

    for r_idx, (dark_mode, cols) in enumerate(rows):
        y_row = pad + hdr_h + r_idx * row_h
        if dark_mode is not None:
            row_bg = make_sky_gradient(width, row_h, dark_mode)
            sheet.paste(row_bg, (0, y_row))
            draw = ImageDraw.Draw(sheet)
            t_ink = (243, 242, 247) if dark_mode else (31, 29, 43)
            b_col = (64, 72, 92) if dark_mode else (210, 210, 228)
        else:
            t_ink = (31, 29, 43)
            b_col = (205, 205, 218)

        y0 = y_row + 8
        for c_idx, (lbl, img) in enumerate(cols):
            x0 = pad + c_idx * (tile + gap)
            thumb = img if img.size == (tile, tile) else img.resize((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (x0, y0))
            draw.rectangle([x0, y0, x0 + tile - 1, y0 + tile - 1], outline=b_col, width=1)
            draw_centered_text(draw, x0 + tile // 2, y0 + tile + 8, lbl, col_font, t_ink)

    sheet.save(out_path, 'PNG', optimize=True)


def build_states_sheet(out_path: Path, tiles_light: list, tiles_dark: list, tile_size: int, tag_text: str):
    """Build 7-state labelled sheet (Light row on top, Dark row on bottom). Width <= 1800 px."""
    n = len(tiles_light)
    pad = 20
    gap = 12
    label_h = 36
    tag_h = 28
    row_h = tag_h + tile_size + label_h + 16
    width = pad * 2 + n * tile_size + (n - 1) * gap
    assert width <= 1800, f'{out_path.name} width {width} > 1800'
    height = row_h * 2

    sheet = Image.new('RGB', (width, height))
    font = load_font(19 if tile_size >= 200 else 16, bold=True)
    tag_font = load_font(15, bold=False)

    for r_idx, (dark, tiles) in enumerate(((False, tiles_light), (True, tiles_dark))):
        bg = make_sky_gradient(width, row_h, dark)
        draw = ImageDraw.Draw(bg)
        ink = (243, 242, 247) if dark else (31, 29, 43)
        muted = (183, 180, 201) if dark else (95, 92, 115)
        border = (62, 70, 90) if dark else (214, 214, 232)

        mode = 'Dark' if dark else 'Light'
        draw.text((pad, 8), f'{mode} — {tag_text}', fill=muted, font=tag_font)
        y0 = tag_h + 6
        for idx, (label, img) in enumerate(tiles):
            x0 = pad + idx * (tile_size + gap)
            thumb = img.resize((tile_size, tile_size), Image.Resampling.LANCZOS) if img.size != (tile_size, tile_size) else img
            bg.paste(thumb, (x0, y0))
            draw.rectangle([x0, y0, x0 + tile_size - 1, y0 + tile_size - 1], outline=border, width=1)
            draw_centered_text(draw, x0 + tile_size // 2, y0 + tile_size + 9, label, font, ink)

        sheet.paste(bg, (0, r_idx * row_h))

    sheet.save(out_path, 'PNG', optimize=True)


def build_grid_sheet(out_path: Path, tiles: list, cols: int, tile_size: int, title: str, dark: bool = False):
    rows = math.ceil(len(tiles) / cols)
    pad = 24
    gap = 16
    hdr_h = 42
    label_h = 34
    width = pad * 2 + cols * tile_size + (cols - 1) * gap
    assert width <= 1800, f'{out_path.name} width {width} > 1800'
    height = pad * 2 + hdr_h + rows * (tile_size + label_h) + (rows - 1) * gap

    sheet = make_sky_gradient(width, height, dark)
    draw = ImageDraw.Draw(sheet)
    ink = (243, 242, 247) if dark else (31, 29, 43)
    border = (62, 70, 90) if dark else (210, 210, 228)
    title_font = load_font(22, bold=True)
    font = load_font(17, bold=True)

    draw.text((pad, pad - 4), title, fill=ink, font=title_font)

    for idx, (label, img) in enumerate(tiles):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (tile_size + gap)
        y0 = pad + hdr_h + r * (tile_size + label_h + gap)
        thumb = img.resize((tile_size, tile_size), Image.Resampling.LANCZOS) if img.size != (tile_size, tile_size) else img
        sheet.paste(thumb, (x0, y0))
        draw.rectangle([x0, y0, x0 + tile_size - 1, y0 + tile_size - 1], outline=border, width=1)
        draw_centered_text(draw, x0 + tile_size // 2, y0 + tile_size + 7, label, font, ink)

    sheet.save(out_path, 'PNG', optimize=True)


def build_changes_sheet(out_path: Path, seq_done: list, seq_couldnt: list):
    """Build drop-changes.png: 80 ms frame strips of idle -> done -> idle and asking -> couldnt -> idle.
    10 frames per row (2 rows per sequence = 20 frames each). Width <= 1800 px."""
    cols = 10
    tile = 164
    pad = 20
    gap = 8
    label_h = 26
    sec_hdr_h = 34
    sec_gap = 20
    width = pad * 2 + cols * tile + (cols - 1) * gap
    assert width <= 1800, f'drop-changes.png width {width} > 1800'

    def seq_height(n):
        r = math.ceil(n / cols)
        return sec_hdr_h + r * (tile + label_h) + (r - 1) * gap

    h1 = seq_height(len(seq_done))
    h2 = seq_height(len(seq_couldnt))
    height = pad * 2 + h1 + sec_gap + h2

    sheet = make_sky_gradient(width, height, False)
    draw = ImageDraw.Draw(sheet)
    ink = (31, 29, 43)
    border = (210, 210, 228)
    sec_font = load_font(20, bold=True)
    lbl_font = load_font(13, bold=True)

    sections = [
        ('Idle -> Done -> Idle (every 80 ms)', seq_done, pad),
        ('Asking -> Couldnt -> Idle (every 80 ms)', seq_couldnt, pad + h1 + sec_gap),
    ]
    for title, frames, y_base in sections:
        draw.text((pad, y_base), title, fill=ink, font=sec_font)
        for idx, (lbl, img) in enumerate(frames):
            r = idx // cols
            c = idx % cols
            x0 = pad + c * (tile + gap)
            y0 = y_base + sec_hdr_h + r * (tile + label_h + gap)
            thumb = img.resize((tile, tile), Image.Resampling.LANCZOS) if img.size != (tile, tile) else img
            sheet.paste(thumb, (x0, y0))
            draw.rectangle([x0, y0, x0 + tile - 1, y0 + tile - 1], outline=border, width=1)
            draw_centered_text(draw, x0 + tile // 2, y0 + tile + 5, lbl, lbl_font, ink)

    sheet.save(out_path, 'PNG', optimize=True)


def capture_changes_strips(page, out_path: Path):
    """Capture 80 ms frame strips for:
       1) idle -> done -> idle
       2) asking -> couldnt -> idle
    """
    def run_sequence(init_pose, init_t, timeline):
        # timeline: list of (target_state, level) at each 80ms step after frame 0
        page.evaluate('() => window.__argyleCapture.beginClip({ dark: false, view: "threequarter", cssSize: 240, dpr: 1 })')
        page.evaluate(
            '([s, t]) => window.__argyleCapture.renderPose({ dark: false, view: "threequarter", cssSize: 240, dpr: 1, pose: s, t, level: 0 })',
            [init_pose, init_t],
        )
        frames = []
        url0 = page.evaluate('() => window.__argyleCapture.renderClipView({ view: "threequarter", cssSize: 240, dpr: 1 })')
        frames.append((f'{init_pose} 0ms', composite_over_sky(decode_data_url_png(url0), False)))
        # Advance in 4 sub-steps of 20 ms per 80 ms frame for smooth easing
        for step_idx, (st, lv) in enumerate(timeline, start=1):
            for _ in range(4):
                page.evaluate(
                    '([s, l]) => window.__argyleCapture.stepClip({ state: s, level: l, dt: 0.02 })',
                    [st, lv],
                )
            url = page.evaluate('() => window.__argyleCapture.renderClipView({ view: "threequarter", cssSize: 240, dpr: 1 })')
            frames.append((f'{st} {step_idx * 80}ms', composite_over_sky(decode_data_url_png(url), False)))
        return frames

    # 19 steps x 80 ms = 1520 ms (20 frames total):
    # Frame 0: idle. Steps 1..12 (80..960 ms): done (hop + happy eyes + land). Steps 13..19 (1040..1520 ms): idle.
    tl_done = [('done', 0.0)] * 12 + [('idle', 0.0)] * 7
    seq_done = run_sequence('idle', 0.0, tl_done)

    # Frame 0: asking (settled at 0.35s). Steps 1..14 (80..1120 ms): couldnt (wilt, look down, look up). Steps 15..19 (1200..1520 ms): idle.
    tl_couldnt = [('couldnt', 0.0)] * 14 + [('idle', 0.0)] * 5
    seq_couldnt = run_sequence('asking', 0.35, tl_couldnt)

    build_changes_sheet(out_path, seq_done, seq_couldnt)


def speech_level_py(t: float) -> float:
    phrase = math.sin(t * 2.1) * 0.5 + 0.5
    pause = 1.0 if math.sin(t * 1.15 - 0.8) > -0.62 else 0.08
    syl = max(0.0, Math.sin(t * 9.6) * 0.55 if False else math.sin(t * 9.6) * 0.55 + math.sin(t * 15.3 + 0.9) * 0.35 + 0.25)
    return max(0.0, min(1.0, syl * (0.45 + 0.55 * phrase) * pause))


def render_clip_webm(page, out_path: Path):
    """Render ~25s @ 30fps, 720px wide WebM showing all 7 states in use, light then dark."""
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg not found on PATH; cannot encode drop-clip.webm')

    fps = 30
    dt = 1.0 / fps
    w, h = 720, 420
    large_size = 360
    small_size = 96

    schedule = [
        ('idle',      'Idle',      1.6),
        ('listening', 'Listening', 1.3),
        ('thinking',  'Thinking',  1.5),
        ('speaking',  'Speaking',  2.2),
        ('done',      'Done',      1.5),
        ('idle',      'Idle',      0.8),
        ('asking',    'Asking',    1.5),
        ('couldnt',   'Couldnt',   1.4),
        ('idle',      'Idle',      0.7),
    ]

    bg_light = make_sky_gradient(w, h, False)
    bg_dark = make_sky_gradient(w, h, True)
    label_font = load_font(22, bold=True)
    sub_font = load_font(14, bold=False)

    cmd = [
        ffmpeg, '-y',
        '-f', 'rawvideo',
        '-vcodec', 'rawvideo',
        '-pix_fmt', 'rgb24',
        '-s', f'{w}x{h}',
        '-r', str(fps),
        '-i', '-',
        '-c:v', 'libvpx-vp9',
        '-crf', '30',
        '-b:v', '0',
        '-deadline', 'good',
        '-cpu-used', '4',
        '-pix_fmt', 'yuv420p',
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    try:
        for dark in (False, True):
            theme_name = 'Dark' if dark else 'Light'
            ink = (243, 242, 247) if dark else (31, 29, 43)
            muted = (183, 180, 201) if dark else (95, 92, 115)
            border = (64, 72, 94) if dark else (212, 212, 232)
            base_bg = bg_dark if dark else bg_light

            page.evaluate('([d]) => window.__argyleCapture.beginClip({ dark: d, view: "threequarter", cssSize: 360, dpr: 1 })', [dark])
            t_theme = 0.0

            for st_name, st_label, dur in schedule:
                n_frames = int(round(dur * fps))
                for _ in range(n_frames):
                    if st_name == 'speaking':
                        lv = speech_level_py(t_theme)
                    elif st_name == 'listening':
                        lv = 0.28 + 0.18 * math.sin(t_theme * 3.4)
                    else:
                        lv = 0.0

                    page.evaluate(
                        '([s, l, d]) => window.__argyleCapture.stepClip({ state: s, level: l, dt: d })',
                        [st_name, lv, dt],
                    )
                    large_url = page.evaluate(
                        '([sz]) => window.__argyleCapture.renderClipView({ view: "threequarter", cssSize: sz, dpr: 1 })',
                        [large_size],
                    )
                    small_url = page.evaluate(
                        '([sz]) => window.__argyleCapture.renderClipView({ view: "small96", cssSize: sz, dpr: 1 })',
                        [small_size],
                    )

                    large_rgba = decode_data_url_png(large_url)
                    small_rgba = decode_data_url_png(small_url)

                    frame = base_bg.copy().convert('RGBA')
                    frame.alpha_composite(large_rgba, (36, 30))
                    rx, ry = 512, 146
                    frame.alpha_composite(small_rgba, (rx, ry))

                    out_rgb = frame.convert('RGB')
                    draw = ImageDraw.Draw(out_rgb)
                    draw.rounded_rectangle([rx - 6, ry - 6, rx + small_size + 6, ry + small_size + 6], radius=20, outline=border, width=1)
                    draw_centered_text(draw, rx + small_size // 2, ry - 32, '96 px (1:1)', sub_font, muted)
                    draw_centered_text(draw, rx + small_size // 2, ry + small_size + 22, st_label, label_font, ink)
                    draw_centered_text(draw, rx + small_size // 2, ry + small_size + 52, f'{theme_name} theme', sub_font, muted)

                    proc.stdin.write(out_rgb.tobytes())
                    t_theme += dt

        proc.stdin.close()
        stderr = proc.stderr.read().decode('utf-8', errors='replace')
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f'ffmpeg failed (rc={rc}):\n{stderr}')
    finally:
        if proc.poll() is None:
            proc.kill()


def measure_file_sizes():
    common_raw = (HERE / 'common.js').read_bytes()
    drop_raw = (CHAUFFEUR_ROOT / 'static' / 'argyle_character.js').read_bytes()
    mesh_raw = (CHAUFFEUR_ROOT / 'static' / 'argyle_character.mesh.bin').read_bytes()
    return {
        'common_bytes_raw': len(common_raw),
        'common_bytes_gzip': len(gzip.compress(common_raw, 9)),
        'drop_js_bytes_raw': len(drop_raw),
        'drop_js_bytes_gzip': len(gzip.compress(drop_raw, 9)),
        'drop_mesh_bytes_raw': len(mesh_raw),
        'drop_mesh_bytes_gzip': len(gzip.compress(mesh_raw, 9)),
        'drop_only_bytes_raw': len(drop_raw) + len(mesh_raw),
        'drop_only_bytes_gzip': len(gzip.compress(drop_raw, 9)) + len(gzip.compress(mesh_raw, 9)),
        'total_with_common_bytes_raw': len(common_raw) + len(drop_raw) + len(mesh_raw),
        'total_with_common_bytes_gzip': len(gzip.compress(common_raw, 9)) + len(gzip.compress(drop_raw, 9)) + len(gzip.compress(mesh_raw, 9)),
    }


def capture_all(out_dir: Path, skip_clip: bool = False, skip_bench: bool = False):
    out_dir.mkdir(parents=True, exist_ok=True)
    old_drop_js = load_git_head_bytes('chauffeur/tools/argyle_character/drop.js', CHAUFFEUR_ROOT / 'static' / 'argyle_character.js')
    old_drop_mesh = load_git_head_bytes('chauffeur/tools/argyle_character/drop.mesh.bin', CHAUFFEUR_ROOT / 'static' / 'argyle_character.mesh.bin')
    srv, port = start_server(CHAUFFEUR_ROOT, old_drop_js, old_drop_mesh)
    url = f'http://127.0.0.1:{port}/tools/argyle_character/index.html?capture=1'
    errors = []
    metrics = {'sizes': measure_file_sizes(), 'drop': {}, 'throttled': {}}

    def attach_error_hooks(page, tag):
        page.on('pageerror', lambda e: errors.append(f'pageerror({tag}): {e}'))
        page.on('console', lambda m: errors.append(f'console.{m.type}({tag}): {m.text}') if m.type == 'error' else None)
        page.on('response', lambda r: errors.append(f'http {r.status}({tag}): {r.url}') if r.status >= 400 else None)

    try:
        with sync_playwright() as pw:
            # 1. Cold-cache benchmark (1x, 4x, 6x CPU throttling) with disk shader cache disabled
            if not skip_bench:
                browser_bench = pw.chromium.launch(
                    channel='chrome',
                    args=CHROME_ARGS + ['--disable-gpu-shader-disk-cache'],
                )
                try:
                    for rate in (1, 4, 6):
                        ctx_b = browser_bench.new_context(viewport={'width': 900, 'height': 900}, device_scale_factor=1)
                        page_b = ctx_b.new_page()
                        attach_error_hooks(page_b, f'bench_{rate}x')
                        if rate > 1:
                            cdp = ctx_b.new_cdp_session(page_b)
                            cdp.send('Emulation.setCPUThrottlingRate', {'rate': rate})
                        page_b.goto(url, wait_until='networkidle')
                        page_b.wait_for_function('() => !!window.__argyleCapture')
                        stat = page_b.evaluate('() => window.__argyleCapture.setupDrop({ dark: false, view: "threequarter", cssSize: 900, dpr: 1 })')
                        if rate == 1:
                            metrics['drop'] = stat
                        metrics['throttled'][f'cpu_{rate}x'] = {
                            'geo_block_ms': stat['geo_block_ms'],
                            'warm_sync_block_ms': stat['warm_sync_block_ms'],
                            'warm_max_slice_ms': stat.get('warm_max_slice_ms', 0),
                            'warm_slices_ms': stat.get('warm_slices_ms', []),
                            'first_render_sync_ms': stat.get('first_render_sync_ms', stat['first_render_ms']),
                            'first_render_ms': stat['first_render_ms'],
                            'compile_ms': stat['compile_ms'],
                            'longest_block_ms': stat['longest_block_ms'],
                            'longest_block_with_finish_ms': stat.get('longest_block_with_finish_ms', stat['longest_block_ms']),
                            'speaking_median_ms': stat['speaking_median_ms'],
                            'speaking_p95_ms': stat['speaking_p95_ms'],
                        }
                        ctx_b.close()
                finally:
                    browser_bench.close()

                if errors:
                    raise RuntimeError('Errors during benchmarks:\n' + '\n'.join(errors))

            # 2. Main visual captures in Chrome
            browser = pw.chromium.launch(channel='chrome', args=CHROME_ARGS)
            try:
                ctx = browser.new_context(viewport={'width': 900, 'height': 900}, device_scale_factor=1)
                page = ctx.new_page()
                attach_error_hooks(page, 'main')
                page.goto(url, wait_until='networkidle')
                page.wait_for_function('() => !!window.__argyleCapture')

                # --- Last Round (HEAD): light, dark, black silhouette ---
                page.evaluate('() => window.__argyleCapture.setupOldDrop({ dark: false, view: "threequarter", cssSize: 900, dpr: 1 })')
                old_light = composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: true, view: "threequarter", cssSize: 900, dpr: 1 })')
                old_dark = composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), True)
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: false, view: "front", cssSize: 900, dpr: 1, hideGround: true })')
                old_sil = alpha_to_black_silhouette(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')))

                # --- This Round: light, dark, silhouette, and tip:false silhouette ---
                stat_main = page.evaluate('() => window.__argyleCapture.setupDrop({ dark: false, view: "threequarter", cssSize: 900, dpr: 1 })')
                if not metrics['drop']:
                    metrics['drop'] = stat_main
                new_light = composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: true, view: "threequarter", cssSize: 900, dpr: 1 })')
                new_dark = composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), True)
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: false, view: "front", cssSize: 900, dpr: 1, hideGround: true })')
                new_sil = alpha_to_black_silhouette(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')))
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: false, view: "front", cssSize: 900, dpr: 1, look: { tip: false }, hideGround: true })')
                new_notip_sil = alpha_to_black_silhouette(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')))
                # Restore default look + ground
                page.evaluate('() => window.__argyleCapture.renderPose({ dark: false, view: "threequarter", cssSize: 900, dpr: 1, look: {}, hideGround: false })')

                build_round_sheet(out_dir / 'drop-round.png', old_light, old_dark, old_sil, new_light, new_dark, new_sil, new_notip_sil)

                # --- Seven states large (light & dark) ---
                large_light = []
                large_dark = []
                for st_name, st_label, t_val, lv_val in STATES_BEST:
                    page.evaluate(
                        '([s, t, l]) => window.__argyleCapture.renderPose({ dark: false, view: "threequarter", cssSize: 600, dpr: 1, pose: s, t, level: l })',
                        [st_name, t_val, lv_val],
                    )
                    large_light.append((st_label, composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)))
                    page.evaluate(
                        '([s, t, l]) => window.__argyleCapture.renderPose({ dark: true, view: "threequarter", cssSize: 600, dpr: 1, pose: s, t, level: l })',
                        [st_name, t_val, lv_val],
                    )
                    large_dark.append((st_label, composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), True)))
                build_states_sheet(out_dir / 'drop-states-large.png', large_light, large_dark, tile_size=236, tag_text='Seven states (large)')

                # --- Looks proof sheet ---
                look_imgs = []
                for label, lk, acc, st_name, t_val, lv_val in LOOK_TILES:
                    page.evaluate(
                        '([lk, acc, s, t, l]) => window.__argyleCapture.renderPose({ dark: false, view: "threequarter", cssSize: 540, dpr: 1, pose: s, t, level: l, look: lk, accessories: acc })',
                        [lk, acc, st_name, t_val, lv_val],
                    )
                    look_imgs.append((label, composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)))
                build_grid_sheet(out_dir / 'drop-looks.png', look_imgs, cols=5, tile_size=330, title='Drop — Looks, Finishes, Eye Shapes & Anchors (Zero Shader Recompile)', dark=False)

                # --- Close-up Face sheet ---
                face_imgs = []
                for label, st_name, t_val, lv_val in FACE_TILES:
                    page.evaluate(
                        '([s, t, l]) => window.__argyleCapture.renderPose({ dark: false, view: "close", cssSize: 600, dpr: 1, pose: s, t, level: l, look: {}, accessories: null })',
                        [st_name, t_val, lv_val],
                    )
                    face_imgs.append((label, composite_over_sky(decode_data_url_png(page.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)))
                build_grid_sheet(out_dir / 'drop-face.png', face_imgs, cols=3, tile_size=460, title='Drop — Face Close-Up (Mouth, Eyes, Happy, Sorry & Thinking)', dark=False)

                # --- State change strips (every 80 ms) ---
                capture_changes_strips(page, out_dir / 'drop-changes.png')

                # --- 25s @ 30fps WebM clip ---
                if not skip_clip:
                    clip_path = out_dir / 'drop-clip.webm'
                    render_clip_webm(page, clip_path)
                    metrics['clip_bytes'] = clip_path.stat().st_size

                ctx.close()

                # --- True 96 CSS px (1:1, no enlargement) at DPR 1, 2, 3, light & dark ---
                rows_light = {}
                rows_dark = {}
                for dpr in (1, 2, 3):
                    ctx96 = browser.new_context(viewport={'width': 96, 'height': 96}, device_scale_factor=dpr)
                    page96 = ctx96.new_page()
                    attach_error_hooks(page96, f'96px_{dpr}x')
                    page96.goto(url, wait_until='networkidle')
                    page96.wait_for_function('() => !!window.__argyleCapture')
                    page96.evaluate('([d]) => window.__argyleCapture.setupDrop({ dark: false, view: "small96", cssSize: 96, dpr: d })', [dpr])

                    lst_l = []
                    lst_d = []
                    for st_name, st_label, t_val, lv_val in STATES_BEST:
                        page96.evaluate(
                            '([s, t, l, d]) => window.__argyleCapture.renderPose({ dark: false, view: "small96", cssSize: 96, dpr: d, pose: s, t, level: l })',
                            [st_name, t_val, lv_val, dpr],
                        )
                        lst_l.append((st_label, composite_over_sky(decode_data_url_png(page96.evaluate('() => window.__argyleCapture.readCanvasPng()')), False)))
                        page96.evaluate(
                            '([s, t, l, d]) => window.__argyleCapture.renderPose({ dark: true, view: "small96", cssSize: 96, dpr: d, pose: s, t, level: l })',
                            [st_name, t_val, lv_val, dpr],
                        )
                        lst_d.append((st_label, composite_over_sky(decode_data_url_png(page96.evaluate('() => window.__argyleCapture.readCanvasPng()')), True)))
                    rows_light[dpr] = lst_l
                    rows_dark[dpr] = lst_d
                    ctx96.close()

                build_true_size_sheet(out_dir / 'drop-true-size.png', rows_light, rows_dark)
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    if errors:
        raise RuntimeError('Errors during capture:\n' + '\n'.join(errors))

    d = metrics['drop']
    sz = metrics['sizes']
    t4 = metrics.get('throttled', {}).get('cpu_4x', {})
    metrics['within_budgets'] = (
        d['draws'] <= 6
        and d['triangles'] <= 15000
        and d['programs'] <= 2
        and d['texture_units'] <= 4
        and d['geo_block_ms'] <= 50.0
        and d['compile_ms'] <= 500.0
        and d['speaking_median_ms'] <= 4.0
        and d['look_compiled_programs'] == 0
        and sz['drop_mesh_bytes_raw'] <= 150 * 1024
        and sz['total_with_common_bytes_raw'] <= 250 * 1024
        and (not t4 or t4.get('longest_block_ms', 0) <= 50.0)
    )

    (out_dir / 'metrics.json').write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    print(json.dumps(metrics, indent=2))
    return metrics


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True, help='Output directory for stills, clip, and metrics.json')
    ap.add_argument('--skip-clip', action='store_true', help='Skip WebM clip encoding (faster art-direction rounds)')
    ap.add_argument('--skip-bench', action='store_true', help='Skip 1x/4x/6x cold-cache benchmark (faster mid-round captures)')
    args = ap.parse_args(argv)
    capture_all(Path(args.out), skip_clip=args.skip_clip, skip_bench=args.skip_bench)
    return 0


if __name__ == '__main__':
    sys.exit(main())
