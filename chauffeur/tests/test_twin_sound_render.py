"""Manager-run Chrome audio measurements; --wav FOLDER writes listening WAVs.

--cost reports uninterrupted ten-second render timing per type and for eight voices.
--cost-live reports stepped render timing minus the matching silent stepped baseline.

Uses only generated voices copied to a temporary HTTP root; no application or HA.
"""
import argparse
import base64
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import tempfile
import threading


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wav', type=Path, help='write one six-second PCM WAV per type')
    parser.add_argument('--cost', action='store_true', help='print ten-second render cost without suspend steps or cost assertions')
    parser.add_argument('--cost-live', action='store_true', help='print ten-second live-lookahead cost minus a silent stepped baseline; no assertions')
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright

    root = Path(__file__).resolve().parents[1]
    failures = []
    with tempfile.TemporaryDirectory(prefix='chauffeur_sound_render_') as scratch:
        folder = Path(scratch)
        for name in ('voices.js', 'types.js'):
            shutil.copyfile(root / 'static' / 'twin' / 'sound' / name, folder / name)
        shutil.copyfile(Path(__file__).with_name('twin_sound_render.mjs'), folder / 'render.mjs')
        (folder / 'index.html').write_text(
            '<!doctype html><title>Twin generated audio probe</title>'
            '<script type="module" src="./render.mjs"></script>', encoding='utf-8')
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=scratch))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='chrome', headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}/index.html')
                    page.wait_for_function('!!globalThis.soundRender')
                    if args.cost:
                        print('COST 10s at t=1 (upper bound: all grains scheduled before render): wall_ms excludes setup and grain prescheduling; no suspend steps')
                        for result in page.evaluate('soundRender.renderCost()'):
                            print(json.dumps(result), flush=True)
                        return
                    if args.cost_live:
                        print('COST LIVE 10s at t=1: 50 ms suspend steps, voice 100 ms lookahead; wall_ms = render_wall_ms minus baseline_wall_ms; no assertions')
                        for result in page.evaluate('soundRender.renderCostLive()'):
                            print(json.dumps(result), flush=True)
                        return
                    types = page.evaluate('soundRender.types')
                    assert {'mower', 'garage_door', 'fan', 'hvac'} <= set(types)
                    active_rms = {}
                    print('type t roof peak_dBFS RMS_dBFS render_ms (RMS after 0.5s)')
                    for kind in types:
                        for roof in ([0, 1] if kind == 'rain' else [0]):
                            for intensity in (0, 1):
                                result = page.evaluate('p => soundRender.renderVoice(p)', {
                                    'type': kind, 't': intensity, 'roof': roof})
                                print(json.dumps(result), flush=True)
                                if intensity == 0 and result['rms_dbfs'] >= -70:
                                    failures.append(f'{kind} roof={roof}: zero is audible')
                                if intensity == 1 and result['rms_dbfs'] <= -40:
                                    failures.append(f'{kind} roof={roof}: active voice is too quiet')
                                if intensity == 1 and roof == 0:
                                    active_rms[kind] = result['rms_dbfs']
                                if result['peak_dbfs'] > -1:
                                    failures.append(f'{kind} roof={roof}: peak exceeds -1 dBFS')
                    if abs(active_rms['fountain'] - active_rms['bubbler']) > 6:
                        failures.append('bubbler and fountain RMS differ by more than 6 dB')
                    if args.wav:
                        args.wav.mkdir(parents=True, exist_ok=True)
                        for kind in types:
                            result = page.evaluate('p => soundRender.renderVoice(p)', {
                                'type': kind, 't': 1, 'duration': 6, 'wav': True})
                            target = args.wav / f'{kind}.wav'
                            target.write_bytes(base64.b64decode(result.pop('wav_base64'), validate=True))
                            print(f'WAV {target} ' + json.dumps(result), flush=True)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    assert not failures, '\n'.join(failures)
    print(f'PASS all generated voice renders ({2 * (len(types) + 1)} cases)')


if __name__ == '__main__':
    main()
