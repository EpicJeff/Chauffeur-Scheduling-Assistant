"""Every Bake lighting press ends with a result that stays, in real Chrome with a real PC runner page.

Opt in: python tests/test_twin_bake_press_live.py --live (about 10 minutes, needs a desktop GPU).
Without --live it skips, so suite and focused runs do not spend ten minutes baking.

Isolated: the live harness's scratch data dir and free port, and a runner credential made here.
One editor and one runner page walk a house through bake, edit, undo, re-bake all, a neutral
edit, a cancel and a failed job, and read the lighting strip after each.
"""
import hashlib
import json
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import test_house_twin_bake_live as T

L = T.L
RUNNER = 'press-live'
STRIP = """() => { const h = document.querySelector('#twin-bake-controls');
  return h ? [...h.children].filter(e => !e.hidden && e.tagName !== 'BUTTON' && e.textContent)
    .map(e => e.textContent) : []; }"""
STAYS_S = 6
JOB_S = 420
T0 = time.time()


def log(*parts):
    print(f'{time.time() - T0:6.1f}', *parts, flush=True)


def strip(page):
    return page.evaluate(STRIP)


def wait_strip(page, text, seconds=90):
    try:
        page.wait_for_function(f'text => ({STRIP})().includes(text)', arg=text, timeout=seconds * 1000)
    except Exception as error:
        raise AssertionError(f'strip never said {text!r}; it says {strip(page)}') from error


def settle(page):
    page.reload()
    page.wait_for_function('() => window.__editor?.ready && window.__twin?.ready', timeout=90000)
    page.wait_for_function(
        "() => /^Lighting /.test(document.querySelector('#twin-bake-controls output')?.textContent || '')",
        timeout=90000)


def edited_in_place(page, result):
    """No reload: the edit reaches the open editor and takes the last result with it."""
    page.wait_for_function(f'text => !({STRIP})().includes(text)', arg=result, timeout=90000)


def jobs():
    from services import twin_bake_queue
    return twin_bake_queue.status()


def press(page, label='Bake lighting', until=None):
    """Press, then return the job once `until` (default: it ended) holds."""
    before = {job['id'] for job in jobs()['recent']}
    until = until or (lambda job: job['state'] in ('done', 'failed', 'cancelled'))
    page.get_by_role('button', name=label, exact=True).click(timeout=60000)
    end = time.time() + JOB_S
    while time.time() < end:
        now = jobs()
        rows = ([now['active']] if now['active'] else []) + now['recent']
        job = next((row for row in rows if row['id'] not in before), None)
        if job and until(job):
            log(label, '->', {k: job.get(k) for k in ('state', 'error', 'baked', 'round')},
                f"{job['updated'] - job['created']:.0f}s", strip(page))
            return job
        page.wait_for_timeout(200)
    raise AssertionError(f'{label} did not get there in {JOB_S}s: {jobs()}')


def stays(page, text, status=None):
    wait_strip(page, text, 20)
    page.wait_for_timeout(STAYS_S * 1000)
    now = strip(page)
    assert text in now, f'{text!r} did not stay: {now}'
    if status:
        assert status in now, f'expected {status!r}: {now}'


def shift(model):
    next(b for b in model['buildings'] if b['id'] == 'pool-house')['position'][0] += 2
    return model


def rename(model):
    building = next(b for b in model['buildings'] if b['id'] == 'pool-house')
    building['name'] = 'Pool house, renamed'
    return model


def scenario_every_press_ends_with_a_result(served):
    from playwright.sync_api import sync_playwright
    from services import storage, twin_bake_queue, twin_store
    credential = 'press-' + os.urandom(12).hex()
    storage.update_settings({**storage.get_settings(),
                             'bake_runner_token_hash': hashlib.sha256(credential.encode()).hexdigest()})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True, args=[
            '--use-angle=d3d11', '--enable-gpu-rasterization', '--ignore-gpu-blocklist',
            '--disable-background-timer-throttling', '--disable-renderer-backgrounding'])
        runner = browser.new_context(viewport={'width': 800, 'height': 600}).new_page()
        saved = []
        runner.on('request', lambda r: saved.append(r.url)
                  if r.method == 'POST' and '/bakes/' in r.url and '.png' in r.url else None)
        request = Request(served.url('api/house/bake-queue/launch-code'), method='POST',
                          headers={'X-Runner-Token': credential})
        code = json.loads(urlopen(request).read())['code']
        runner.goto(served.url('house/twin/bake-runner') + '?'
                    + urlencode({'runner_code': code, 'runner': RUNNER}))
        page = browser.new_context(viewport={'width': 1400, 'height': 900}).new_page()
        T.open_editor(page, served)
        first = twin_store.current_id()

        log('1. first bake')
        job = press(page)
        assert job['state'] == 'done' and job['baked'] == 4, job
        once = len(saved)
        stays(page, 'Baked 4 lamps', 'Lighting is up to date')

        log('2. a building moves')
        twin_store.update_model(shift, 'edit', 'press-live')
        edited_in_place(page, 'Baked 4 lamps')
        settle(page)
        assert 'Lighting is up to date' not in strip(page), strip(page)
        job = press(page)
        assert job['state'] == 'done' and job['baked'] > 0, job
        stays(page, f"Baked {job['baked']} lamps", 'Lighting is up to date')

        log('3. the move is undone: the first bake is right again, with nothing to press')
        count = len(jobs()['recent'])
        twin_store.revert(first)
        edited_in_place(page, f"Baked {job['baked']} lamps")
        wait_strip(page, 'Lighting is up to date')
        assert not page.get_by_role('button', name='Bake lighting', exact=True).is_visible()
        assert len(jobs()['recent']) == count

        log('4. re-bake all bakes each lamp once')
        start = len(saved)
        job = press(page, 'Re-bake all lighting')
        assert job['state'] == 'done' and job['baked'] == 4, job
        log('page saves: first bake', once, 're-bake all', len(saved) - start)
        assert once and len(saved) - start <= once, (once, len(saved) - start)
        stays(page, 'Baked 4 lamps', 'Lighting is up to date')

        log('5. an edit that does not touch lighting')
        twin_store.update_model(rename, 'edit', 'press-live')
        settle(page)
        wait_strip(page, 'Lighting is up to date')

        log('6. cancelled')
        twin_store.update_model(shift, 'edit', 'press-live')
        twin_store.update_model(shift, 'edit', 'press-live')
        settle(page)
        press(page, until=lambda job: job['state'] == 'running')
        page.get_by_role('button', name='Cancel', exact=True).click()
        stays(page, 'Bake cancelled')

        log('7. failed, with its reason')
        job = press(page, until=lambda job: job['state'] == 'running')
        assert 'Bake cancelled' not in strip(page), strip(page)
        twin_bake_queue.finish(job['id'], job['claimed_by'], False, error='The graphics card stopped.')
        stays(page, 'Bake failed: The graphics card stopped.')
        browser.close()


if __name__ == '__main__':
    if '--live' not in sys.argv[1:]:
        print('skip: opt in with --live')
        sys.exit(0)
    served = L.serve()
    if served is None:
        sys.exit(0)
    L.reset()
    try:
        scenario_every_press_ends_with_a_result(served)
    except Exception as error:
        print('FAIL', repr(error))
        sys.stdout.flush()
        os._exit(1)
    print('ok   every press ends with a result that stays')
    served.stop()
