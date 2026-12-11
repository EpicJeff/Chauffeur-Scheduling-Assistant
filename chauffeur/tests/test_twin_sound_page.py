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
        assert tags['twin-sound'][0] == 'fieldset'
        assert tags['twin-sound-toggle'][1]['aria-pressed'] == 'false'
        assert tags['twin-sound-volume'][1]['type'] == 'range'
        assert tags['twin-sound-music'][1]['aria-pressed'] == 'true'
        assert tags['twin-sound-music-status'][1]['aria-live'] == 'polite'
        assert ':not(#twin-sound)' in response.text
        pages.append(response.text)
        print('PASS viewer sound controls ' + (query or 'desk'))
    response = client.get('/house/editor')
    assert response.status_code == 200
    assert 'twin-sound' not in Tags(response.text).ids
    print('PASS editor has no sound controls')
    if '--screenshots' in sys.argv:
        from playwright.sync_api import sync_playwright
        output = Path(sys.argv[sys.argv.index('--screenshots') + 1])
        output.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1400, 'height': 900}, color_scheme='dark')
            page = context.new_page()
            context.route('**/*', lambda route: route.abort())
            for name, html in zip(['desk', 'wall'], pages):
                # Actual TestClient-rendered shell and CSS, with no app startup
                # or network. Functional gestures run in the node mount test.
                html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S | re.I)
                page.set_content(html)
                page.add_style_tag(path=str(Path(__file__).resolve().parents[1] / 'static/tailwind.css'))
                assert page.locator('#twin-sound').is_visible()
                assert not page.locator('#twin-sound-volume').is_visible()
                page.screenshot(path=str(output / f'sound-{name}-off.png'))
                page.evaluate("document.getElementById('twin-sound-toggle').setAttribute('aria-pressed','true'); document.getElementById('twin-sound-volume-label').hidden=false")
                slider = page.locator('#twin-sound-volume')
                assert slider.is_visible()
                assert slider.bounding_box()['height'] >= 44
                page.screenshot(path=str(output / f'sound-{name}-on.png'))
                print('PASS dark ' + name + ' sound control layout')
            browser.close()
