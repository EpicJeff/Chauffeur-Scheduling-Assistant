"""Offline page lookup acceptance tests. Run as a plain script."""
import json
import socket
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from harness import check
from services import storage, page_lookup as p, page_facts, net_guard, browse, twin_material_sources as twin
RENDER_PAGE = browse.render_page

HTML = '''<title>Fallback</title><meta property="og:title" content="Party shoes">
<meta property="og:site_name" content="Test Store"><script type="application/ld+json">
{"@graph":[{"@type":["Thing","Product"],"image":[{"url":"/shoe.png"}],
"offers":{"@type":"Offer","price":"79","priceCurrency":"USD","availability":"https://schema.org/InStock"}}]}</script>'''

def scenario_realweb_svg_skips_to_next_image():
    for image, expected in [(['/logo.SVG?v=1', {'url': '/photo.png'}], 'https://demo.test/photo.png'),
                             ('/logo.svg', 'https://demo.test/fallback.jpg')]:
        html = '<meta property="og:image" content="/fallback.jpg"><script type="application/ld+json">' + json.dumps(
            {'@type': 'Product', 'image': image}) + '</script>'
        check(p.extract(html, 'https://demo.test')['image_url'] == expected, image)
    check(p.extract('<meta property="og:image" content="/logo.svg">', 'https://demo.test')['image_url'] is None, 'logo alone has no image')


def scenario_realweb_lookup_zero_price_not_stored():
    _fresh()
    html = '<title>Demo pumps</title><script type="application/ld+json">{"@type":"Product","offers":{"price":0,"priceCurrency":"USD"}}</script>'
    with patch.object(p, 'read_page', return_value=('https://demo.test/item', html)), \
         patch.object(page_facts, 'default_call', return_value={'price': {'value': '$0', 'quote': '$0'}}):
        result = p.look_up_page('https://demo.test/item', 'm', facts=['price'])
    record = p.get(result['lookup']['lookup'])
    check(record['price'] is None and record['price_source'] is None and record['facts'] == [], record)


def scenario_round4_free_event_lookup():
    _fresh()
    html = '<title>Demo Event</title><script type="application/ld+json">{"@type":"Event","offers":{"price":0,"priceCurrency":"USD"}}</script>'
    with patch.object(p, 'read_page', return_value=('https://demo.test/event', html)):
        result = p.look_up_page('https://demo.test/event', 'm', facts=['price'])
    record = p.get(result['lookup']['lookup'])
    check(record['price'] is None and record['price_source'] is None, record)
    check(record['facts'][0]['value'] == 'Free' and record['facts'][0]['source'] == 'page', record)


def scenario_round5_lookup_free_to_paid_range():
    _fresh()
    html = '''<title>Demo Event</title><meta property="og:price:amount" content="350">
    <meta property="og:price:currency" content="USD"><script type="application/ld+json">
    {"@type":"Event","offers":{"@type":"AggregateOffer","lowPrice":"0.00",
    "highPrice":"350.00","priceCurrency":"USD"}}</script>'''
    with patch.object(p, 'read_page', return_value=('https://demo.test/event', html)):
        result = p.look_up_page('https://demo.test/event', 'm', facts=['price'])
    record = p.get(result['lookup']['lookup'])
    check(record['price'] is None and record['price_source'] is None, record)
    check(record['facts'][0]['value'] == 'Free to $350' and record['facts'][0]['source'] == 'page', record)

class Response:
    def __init__(self, status=200, body=HTML, headers=None):
        self.status_code = status
        self.content = body.encode() if isinstance(body, str) else body
        self.headers = headers or {'Content-Type': 'text/html'}
        self.encoding = 'utf-8'
    def iter_content(self, chunk_size=65536):
        yield self.content
    def close(self):
        pass

def public(host, port, **kw):
    address = host if host in ('127.0.0.1', '192.168.1.10', '::1') else '93.184.216.34'
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port))]

def _fresh():
    storage.lookups_table.truncate()
    storage.page_checks_table.truncate()
    storage.get_settings = lambda: {}

WALL_HTML = '<title>Amazon.com</title><p>Click the button below to continue shopping</p><button>Continue shopping</button>'
BLOCKED_NOTE = 'That store blocks automated readers.'


def scenario_amazon_wall_render_wins():
    _fresh()
    final = 'https://www.amazon.com/dp/B0H39PXN9K?th=1&psc=1'
    with patch.object(p.requests, 'get', return_value=Response(body=WALL_HTML)), \
         patch.object(browse, 'render_page', return_value=(final, '<title>Amazon.com: Velvet midi dress</title>')):
        r = p.look_up_page('https://www.amazon.com/dp/B0H39PXN9K', 'm')
    check(r['status'] == 'ok', r)
    check(r['lookup']['title'] == 'Amazon.com: Velvet midi dress' and r['lookup']['missing'] == ['price', 'image'], r)
    check(p.get(r['lookup']['lookup'])['final_url'] == final, r)


def scenario_wall_both_ways_is_an_error():
    for rendered in (('https://www.amazon.com/dp/item', WALL_HTML), None):
        _fresh()
        with patch.object(p.requests, 'get', return_value=Response(body=WALL_HTML)), \
             patch.object(browse, 'render_page', return_value=rendered):
            r = p.look_up_page('https://www.amazon.com/dp/item', 'm')
        check(r == {'status': 'error', 'note': BLOCKED_NOTE} and not p.for_mission('m'), r)


def scenario_cookie_failure_url_is_a_wall():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response(body='<title>Old Navy</title>')), \
         patch.object(browse, 'render_page', return_value=(
             'https://oldnavy.gap.com/CookieFailure.do?pid=1', '<title>Old Navy</title>')):
        r = p.look_up_page('https://www.oldnavy.com/browse/product.do?pid=1', 'm')
    check(r == {'status': 'error', 'note': BLOCKED_NOTE} and not p.for_mission('m'), r)


def scenario_generic_title_loses_to_render():
    _fresh()
    html = ('<title>Ribbed midi dress | Old Navy</title><script type="application/ld+json">'
            '{"@type":"Product","offers":{"price":30,"priceCurrency":"USD"}}</script>')
    with patch.object(p.requests, 'get', return_value=Response(body='<title>Old Navy</title>')), \
         patch.object(browse, 'render_page', return_value=('https://oldnavy.gap.com/item', html)):
        r = p.look_up_page('https://www.oldnavy.com/item', 'm')
    check(r['status'] == 'ok' and r['lookup']['title'] == 'Ribbed midi dress | Old Navy' and
          r['lookup']['price'] == 30 and r['lookup']['missing'] == ['image'], r)


def scenario_generic_title_without_product_tags_loses_to_render():
    for title, url in (('www.Amazon.com!', 'https://www.amazon.com/item'),
                       ('Old Navy', 'https://www.oldnavy.com/item')):
        _fresh()
        raw = f'<title>{title}</title>'
        with patch.object(p.requests, 'get', return_value=Response(body=raw)), \
             patch.object(browse, 'render_page', return_value=(url + '?render=1', '<title>Velvet midi dress</title>')):
            r = p.look_up_page(url, 'm')
        check(r['status'] == 'ok' and r['lookup']['title'] == 'Velvet midi dress', r)


def scenario_wall_markers_are_case_insensitive():
    for phrase in ('click the button below to continue shopping', 'enter the characters you see below',
                   "sorry, we just need to make sure you're not a robot", 'to discuss automated access to amazon data',
                   'press & hold to confirm you are a human', 'please enable cookies', 'cookies are disabled'):
        check(p._is_wall(p.extract('<title>Store</title><p>' + phrase.upper() + '</p>', 'https://store.test'),
                         'https://store.test/item'), phrase)
    for path in ('/CAPTCHA', '/CookieFailure.do', '/errors/ValidateCaptcha'):
        check(p._is_wall(p.extract('<title>Store</title>', 'https://store.test'), 'https://store.test' + path), path)
    check(not p._is_wall(p.extract('<title>Dress</title>', 'https://store.test'),
                         'https://store.test/item?next=captcha'), 'only the URL path marks a wall')


def scenario_url_identified_walls_never_render():
    for path in ('blocked', 'CAPTCHA', 'errors/ValidateCaptcha', 'CookieFailure.do'):
        with patch.object(p, 'fetch', return_value=('https://shop.test/' + path, 200, b'<title>Store</title>')), \
             patch.object(browse, 'render_page', side_effect=AssertionError('wall must not render')) as render:
            try: p.read_page('https://shop.test/item')
            except ValueError as error: check(str(error) == BLOCKED_NOTE, error)
            else: raise AssertionError('URL wall read as content')
            check(not render.called, path)


def scenario_wall_with_product_tags_still_renders():
    _fresh()
    # Challenge titles remain walls even when product data is present.
    challenge = HTML.replace('Party shoes', 'Access Denied')
    with patch.object(p.requests, 'get', return_value=Response(body=challenge)), \
         patch.object(browse, 'render_page', return_value=('https://store.test/render', '<title>Real dress</title>')) as render:
        r = p.look_up_page('https://store.test/item', 'm')
    check(render.called and r['status'] == 'ok' and r['lookup']['title'] == 'Real dress', r)


def scenario_product_data_ignores_cookie_banner():
    for banner in ('<noscript>Please enable cookies to continue</noscript>',
                   '<div style="display:none">It looks like cookies are disabled</div>'):
        _fresh()
        with patch.object(p.requests, 'get', return_value=Response(body=banner + HTML)), \
             patch.object(browse, 'render_page') as render:
            r = p.look_up_page('https://store.test/item', 'm')
        check(r['status'] == 'ok' and r['lookup']['price'] == 79 and not render.called, r)


def scenario_recaptcha_product_slug_is_not_a_wall():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response()), patch.object(browse, 'render_page') as render:
        r = p.look_up_page('https://store.test/p/recaptcha-escape-room-game', 'm')
    check(r['status'] == 'ok' and r['lookup']['price'] == 79 and not render.called, r)


def scenario_wall_paths_match_whole_segments_only():
    data = p.extract('<title>Escape room game</title>', 'https://store.test')
    for segment in ('recaptcha-escape-room-game', 'captcha-game', 'cookiefailure.doormat', 'validatecaptcha-game'):
        check(not p._is_wall(data, 'https://store.test/p/' + segment), segment)
    for path in ('/CAPTCHA', '/CookieFailure.do', '/errors/validateCaptcha', '/captcha/item'):
        check(p._is_wall(data, 'https://store.test' + path), path)


def scenario_generic_empty_record_after_render_timeout_is_an_error():
    for failure in (None, TimeoutError('render timeout')):
        _fresh()
        kwargs = {'side_effect': failure} if isinstance(failure, Exception) else {'return_value': failure}
        with patch.object(p.requests, 'get', return_value=Response(body='<title>Old Navy</title>')), \
             patch.object(browse, 'render_page', **kwargs):
            r = p.look_up_page('https://www.oldnavy.com/item', 'm')
        check(r == {'status': 'error', 'note': 'That page shows no product.'} and not p.for_mission('m'), r)


def scenario_generic_same_title_keeps_existing_image():
    _fresh()
    raw = '<title>Old Navy</title><meta property="og:image" content="/dress.png">'
    with patch.object(p.requests, 'get', return_value=Response(body=raw)), \
         patch.object(browse, 'render_page', return_value=('https://www.oldnavy.com/render', '<title>Old Navy</title>')):
        r = p.look_up_page('https://www.oldnavy.com/item', 'm')
    check(r['status'] == 'ok' and r['lookup']['missing'] == ['price'], r)
    check(p.get(r['lookup']['lookup'])['image_url'] == 'https://www.oldnavy.com/dress.png', r)


def scenario_missing_field_lists():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response()):
        r = p.look_up_page('https://store.test/item', 'm')
    check(r['status'] == 'ok' and r['lookup']['missing'] == [], r)


def scenario_extracts_jsonld_product():
    d = p.extract(HTML, 'https://store.test/item')
    check((d['title'], d['store'], d['image_url'], d['price'], d['currency'], d['available']) ==
          ('Party shoes', 'Test Store', 'https://store.test/shoe.png', 79.0, 'USD', True), d)

def scenario_product_group_supplies_variant_metadata():
    html = (Path(__file__).parent / 'fixtures/pages/product_variants.html').read_text(encoding='utf-8')
    data = p.extract(html, 'https://demo.test/heels')
    check(data['image_url'] == 'https://demo.test/heel.jpg' and data['price'] == 49, data)
    without_title = html.replace('<title>Demo velvet block heels</title>', '')
    data = p.extract(without_title, 'https://demo.test/heels')
    check(data['title'] == 'Demo velvet block heels' and data['image_url'] == 'https://demo.test/heel.jpg', data)

def scenario_meta_tag_price_fallback():
    d = p.extract('<meta property="product:price:amount" content="12.50"><meta property="product:price:currency" content="EUR">', 'https://store.test')
    check(d['price'] == 12.5 and d['currency'] == 'EUR', d)

def scenario_no_price_without_structured_data():
    check(p.extract('<title>Plain</title><body>$79</body>', 'https://store.test')['price'] is None, 'body is not a price source')

def scenario_rejects_non_http_urls():
    d = p.extract('<meta property="og:image" content="javascript:x"><link rel="canonical" href="javascript:x">', 'https://store.test')
    check(d['image_url'] is None and d['canonical'] is None, d)
    check(p.look_up_page('javascript:x', 'm')['status'] == 'error', 'unsafe input')

def scenario_refuses_private_and_redirect_to_private():
    _fresh()
    calls = []
    p.requests.get = lambda *a, **k: Response(302, '', {'Location': 'http://127.0.0.1/'})
    browse.render_page = lambda *a, **k: calls.append(a)
    for url in ('http://127.0.0.1/', 'http://192.168.1.10/', 'http://localhost:8099/', 'https://store.test/item'):
        check(p.look_up_page(url, 'm')['status'] == 'error', url)
    check(not calls and not p.for_mission('m'), 'no fallback or records after guard refusal')

def scenario_chromium_fallback_on_403():
    _fresh()
    p.requests.get = lambda *a, **k: Response(403)
    browse.render_page = lambda *a, **k: ('https://store.test/final', HTML)
    r = p.look_up_page('https://store.test/item', 'm')
    check(r['status'] == 'ok', r)
    check(p.get(r['lookup']['lookup'])['final_url'] == 'https://store.test/final', r)
    check(p.delete_for_mission('m', {r['lookup']['lookup']}) == 0, 'kept lookup survives')

PLAIN_HTML = '<title>Plain shoes</title><meta property="og:image" content="/plain.png"><meta property="og:site_name" content="Plain Store">'

def scenario_plain_200_kept_when_render_fails():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response(body=PLAIN_HTML)), \
         patch.object(browse, 'render_page', return_value=None):
        r = p.look_up_page('https://store.test/plain', 'm')
    check(r['status'] == 'ok', r)
    record = p.get(r['lookup']['lookup'])
    check((record['title'], record['image_url'], record['store'], record['final_url']) ==
          ('Plain shoes', 'https://store.test/plain.png', 'Plain Store', 'https://store.test/plain'), record)

def scenario_plain_200_kept_over_interstitial():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response(body=PLAIN_HTML)), \
         patch.object(browse, 'render_page', return_value=('https://store.test/challenge', '<title>Just a moment...</title>')):
        r = p.look_up_page('https://store.test/plain', 'm')
    check(r['status'] == 'ok', r)
    record = p.get(r['lookup']['lookup'])
    check(record['title'] == 'Plain shoes' and record['store'] == 'Plain Store' and
          record['image_url'] == 'https://store.test/plain.png' and record['final_url'] == 'https://store.test/plain', record)

def scenario_render_used_when_it_adds_product_data():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response(body='<title>Store shell</title>')), \
         patch.object(browse, 'render_page', return_value=('https://store.test/product', HTML)):
        r = p.look_up_page('https://store.test/plain', 'm')
    check(r['status'] == 'ok', r)
    record = p.get(r['lookup']['lookup'])
    check(record['price'] == 79 and record['image_url'] == 'https://store.test/shoe.png' and
          record['final_url'] == 'https://store.test/product', record)

def scenario_403_render_fails_is_error():
    for status in (401, 403, 429):
        for rendered in (None, ('https://store.test', '<html></html>'),
                         ('https://store.test', '<script type="application/ld+json">{"@type":"Product"}</script>')):
            _fresh()
            with patch.object(p.requests, 'get', return_value=Response(status)), \
                 patch.object(browse, 'render_page', return_value=rendered):
                r = p.look_up_page('https://store.test/plain', 'm')
            check(r['status'] == 'error' and not p.for_mission('m'), r)

def scenario_render_image_improvement_needs_a_title():
    for title in ('', '<title>Just a moment...</title>', '<title>Plain shoes</title>'):
        _fresh()
        html = title + '<meta property="og:image" content="/render.png">'
        with patch.object(p.requests, 'get', return_value=Response(body='<title>Plain shoes</title>')), \
             patch.object(browse, 'render_page', return_value=('https://store.test/render', html)):
            r = p.look_up_page('https://store.test/plain', 'm')
        check(r['status'] == 'ok', r)
        record = p.get(r['lookup']['lookup'])
        check(record['title'] == 'Plain shoes' and record['image_url'] ==
              ('https://store.test/render.png' if title == '<title>Plain shoes</title>' else None), record)

def scenario_empty_200_shell_with_failed_render_is_error():
    for html in ('<html><div id="app"></div></html>', '<body>Loading the app...</body>'):
        _fresh()
        with patch.object(p.requests, 'get', return_value=Response(body=html)), \
             patch.object(browse, 'render_page', return_value=None):
            r = p.look_up_page('https://store.test/shell', 'm')
        check(r == {'status': 'error', 'note': 'The page could not be read.'}, r)
        check(not p.for_mission('m'), 'unusable shell must not consume a lookup')

def scenario_403_challenge_render_is_error():
    titles = ('just a moment', 'attention required', 'access denied', 'are you a robot',
              'please verify you are a human', 'checking your browser', 'pardon our interruption')
    for status in (401, 403, 429):
        for title in titles:
            for meta in ('', '<meta property="product:price:amount" content="12"><meta property="product:price:currency" content="USD">'):
                _fresh()
                html = f'<title>  {title.upper()}...  </title><meta property="og:image" content="/challenge.png">' + meta
                with patch.object(p.requests, 'get', return_value=Response(status)), \
                     patch.object(browse, 'render_page', return_value=('https://store.test/challenge', html)):
                    r = p.look_up_page('https://store.test/item', 'm')
                check(r == {'status': 'error', 'note': BLOCKED_NOTE} and not p.for_mission('m'), (status, title, r))

def scenario_200_challenge_render_never_replaces_plain():
    challenge = '<title> Just a moment...</title><meta property="og:image" content="/challenge.png">' + \
                '<meta property="product:price:amount" content="12"><meta property="product:price:currency" content="USD">'
    for plain in (PLAIN_HTML, '<html></html>'):
        _fresh()
        with patch.object(p.requests, 'get', return_value=Response(body=plain)), \
             patch.object(browse, 'render_page', return_value=('https://store.test/challenge', challenge)):
            r = p.look_up_page('https://store.test/plain', 'm')
        if plain == PLAIN_HTML:
            check(r['status'] == 'ok', r)
            record = p.get(r['lookup']['lookup'])
            check((record['title'], record['image_url'], record['price'], record['final_url']) ==
                  ('Plain shoes', 'https://store.test/plain.png', None, 'https://store.test/plain'), record)
        else:
            check(r['status'] == 'error' and not p.for_mission('m'), r)

def scenario_403_product_render_is_ok():
    cases = [(HTML, True),
             # A zero-price tag alone provides no usable page content.
             ('<meta property="product:price:amount" content="0"><meta property="product:price:currency" content="USD">', False),
             ('<meta property="product:price:amount" content="12"><meta property="product:price:currency" content="USD">', True),
             ('<title>Venue</title><meta property="og:image" content="/venue.png">', True),
             ('<title>Store shell</title>', False),
             ('<meta property="og:image" content="/logo.png">', False)]
    for html, accepted in cases:
        _fresh()
        with patch.object(p.requests, 'get', return_value=Response(403)), \
             patch.object(browse, 'render_page', return_value=('https://store.test/rendered', html)):
            r = p.look_up_page('https://store.test/item', 'm')
        check((r['status'] == 'ok') == accepted and len(p.for_mission('m')) == int(accepted), (html, r))
        if html == HTML:
            record = p.get(r['lookup']['lookup'])
            check(record['price'] == 79 and record['image_url'] == 'https://store.test/shoe.png', record)

def scenario_cap():
    _fresh()
    for i in range(30):
        storage.lookups_table.insert({'id': str(i), 'mission_id': 'm'})
    check('30 page look-ups' in p.look_up_page('https://store.test', 'm')['note'], 'cap')

def scenario_compact_is_small():
    _fresh()
    p.requests.get = lambda *a, **k: Response()
    r = p.look_up_page('https://store.test/item', 'm')
    check(r['status'] == 'ok' and len(json.dumps(r['lookup'])) < 900, r)

def scenario_twin_guard_unchanged():
    try:
        twin._check_public('http://127.0.0.1/')
    except twin.DownloadError:
        return
    raise AssertionError('twin guard must refuse loopback')

def scenario_render_page_guards_requests_and_closes():
    calls = []; routes = []; private = [False]
    class Session:
        def on(self, name, guard): routes[:] = [guard]
        def send(self, name, args=None):
            calls.append(name)
            if name == 'Page.getFrameTree': return {'frameTree': {'frame': {'id': 'main'}}}
    class Page:
        url = 'https://store.test/final'
        def goto(self, url, **kw):
            check(kw['wait_until'] == 'load', kw)
            calls.append('goto'); routes[0]({'requestId':'first','frameId':'main','resourceType':'Document','request':{'url':url}})
            if private[0]: routes[0]({'requestId':'redirect','redirectedRequestId':'first','frameId':'main','resourceType':'Document','request':{'url':'http://127.0.0.1/'}})
        def wait_for_load_state(self, state, timeout):
            check(state == 'networkidle' and 0 < timeout <= 1500, (state, timeout))
            calls.append('settle')
            from playwright.sync_api import TimeoutError
            raise TimeoutError('Tracker never goes idle')
        def content(self): return HTML
    class Context:
        def route_web_socket(self, pattern, handler):
            check(pattern.fullmatch('ws://127.0.0.1/private'), 'all sockets intercepted')
            calls.append('websocket handler')
            socket_calls = []
            handler(SimpleNamespace(**{name: lambda *a, _name=name, **k: socket_calls.append(_name)
                                       for name in ('connect_to_server', 'close', 'send', 'on_message', 'on_close')}))
            check(not socket_calls, f'WebSocket handler must stay mocked without sync calls: {socket_calls}')
        def new_cdp_session(self, page): return Session()
        def new_page(self): return Page()
        def close(self): calls.append('context closed')
    class Browser:
        def new_context(self, **kw): return Context()
        def close(self): calls.append('browser closed')
    class PW:
        def stop(self): calls.append('stopped')
    old, old_render = browse._render_launch, browse.render_page
    browse.render_page = RENDER_PAGE
    browse._render_launch = lambda: (calls.append('launch') or PW(), Browser())
    try:
        check(browse.render_page('https://store.test') == ('https://store.test/final', HTML), calls)
        check(calls.index('websocket handler') < calls.index('goto'), calls)
        check(calls.count('launch') == calls.count('goto') == 1 and calls[-3:] == ['context closed','browser closed','stopped'], calls)
        private[0] = True
        check(browse.render_page('https://store.test') is None and 'Fetch.failRequest' in calls, 'private browser redirect refused')
        before = calls.count('launch')
        check(browse.render_page('http://127.0.0.1/') is None and calls.count('launch') == before, 'no browser for private initial URL')
    finally: browse._render_launch, browse.render_page = old, old_render

def scenario_refused_image_does_not_fail_render():
    callbacks = {}; failed = []
    class Session:
        def on(self, name, fn): callbacks[name] = fn
        def send(self, name, args=None):
            if name == 'Page.getFrameTree': return {'frameTree': {'frame': {'id':'main'}}}
            if name == 'Fetch.failRequest': failed.append(args['requestId'])
    class Page:
        url = 'https://store.test/final'
        def wait_for_load_state(self, *a, **k): pass
        def goto(self, *a, **k):
            for kind, frame in [('Image','main'), ('Document','child')]:
                callbacks['Fetch.requestPaused']({'requestId':kind, 'resourceType':kind,'frameId':frame,
                                                 'request':{'url':'http://127.0.0.1/tracker'}})
        def content(self): return HTML
    context = SimpleNamespace(new_page=Page, new_cdp_session=lambda page: Session(), close=lambda: None,
                              route_web_socket=lambda *a: None)
    browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
    pw = SimpleNamespace(stop=lambda: None)
    with patch.object(browse, '_render_launch', return_value=(pw,browser)):
        check(RENDER_PAGE('https://store.test') == ('https://store.test/final',HTML), 'subresources must not fail the page')
    check(failed == ['Image','Document'], failed)

def scenario_render_remembers_driver_inside_chromium_launch():
    entered = threading.Event(); release = threading.Event(); stopped = threading.Event(); killed = threading.Event()
    remembered = []; launch_args = []; result = []
    proc = SimpleNamespace(pid=987654, returncode=None)
    browser = SimpleNamespace(close=lambda: None)
    def launch(**kw):
        launch_args.append(kw)
        remembered.append(browse._render_worker.state['process'] is proc)
        entered.set(); release.wait()
        return browser
    pw = SimpleNamespace(chromium=SimpleNamespace(executable_path='fake-bundled', launch=launch), stop=stopped.set,
                         _impl_obj=SimpleNamespace(_connection=SimpleNamespace(_transport=SimpleNamespace(_proc=proc))))
    def kill(state):
        remembered.append(state['process'] is proc)
        killed.set()
    with patch('playwright.sync_api.sync_playwright', return_value=SimpleNamespace(start=lambda: pw)), \
         patch.object(browse, '_system_chromium', return_value='fake-system'), \
         patch.object(browse, '_headless', return_value=True), \
         patch.object(browse, '_launch', side_effect=AssertionError('render must use its own launcher')), \
         patch.object(browse, '_kill_render_driver', side_effect=kill), \
         patch.object(browse, 'RENDER_TIMEOUT_MARGIN_S', 0.03):
        caller = threading.Thread(target=lambda: result.append(RENDER_PAGE('https://store.test', timeout_s=0.03)), daemon=True)
        caller.start()
        try:
            check(entered.wait(0.5), 'Chromium launch was actually entered')
            caller.join(0.5)
            check(not caller.is_alive() and result == [None] and killed.wait(0.5), result)
            check(remembered and all(remembered), 'driver must be captured before the launch block and available to teardown')
            check(launch_args == [{'headless': True, 'args': [f'--window-size={browse.W},{browse.H}'],
                                   'executable_path': 'fake-system'}], launch_args)
        finally:
            release.set(); caller.join(1); stopped.wait(1)

def scenario_render_wall_clock_bounds_goto_and_cleanup():
    for blocked in ('launch', 'goto', 'close'):
        release = threading.Event(); entered = threading.Event(); finished = threading.Event()
        worker_finished = threading.Event()
        result = []; errors = []; killed = []
        def block():
            entered.set()
            release.wait()
        page = SimpleNamespace(url='https://store.test', goto=lambda *a, **k: block() if blocked == 'goto' else None,
                               content=lambda: HTML, wait_for_load_state=lambda *a, **k: None)
        session = SimpleNamespace(on=lambda *a: None, send=lambda *a: {'frameTree': {'frame': {'id':'main'}}})
        context = SimpleNamespace(new_page=lambda: page, new_cdp_session=lambda p: session,
                                  route_web_socket=lambda *a: None,
                                  close=lambda: block() if blocked == 'close' else None)
        pw = SimpleNamespace(stop=worker_finished.set)
        browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
        def launch():
            if blocked == 'launch': block()
            return pw, browser
        def kill(state):
            killed.append(True)
            # Even emergency teardown itself may hang; the caller must still return.
            release.wait()
        def call():
            try: result.append(RENDER_PAGE('https://store.test', timeout_s=0.03))
            except Exception as exc: errors.append(exc)
            finally: finished.set()
        with patch.object(browse, '_render_launch', side_effect=launch), \
             patch.object(browse, 'RENDER_TIMEOUT_MARGIN_S', 0.03), \
             patch.object(browse, '_kill_render_driver', side_effect=kill):
            caller = threading.Thread(target=call, daemon=True)
            start = time.monotonic(); caller.start()
            try:
                check(entered.wait(0.5), f'{blocked} was actually reached')
                check(finished.wait(0.5), f'{blocked} exceeded the whole-render deadline')
                check(time.monotonic() - start < 0.6 and result == [None] and not errors, (result, errors))
                # Teardown is asynchronous and must never hold up the caller.
                for _ in range(100):
                    if killed: break
                    threading.Event().wait(0.001)
                check(killed, 'timed-out browser teardown requested')
            finally:
                release.set(); caller.join(1); worker_finished.wait(1)

def scenario_render_driver_tree_teardown_is_bounded():
    calls = []
    proc = SimpleNamespace(pid=987654, returncode=None, kill=lambda: calls.append('kill'))
    pw = SimpleNamespace(_impl_obj=SimpleNamespace(_connection=SimpleNamespace(_transport=SimpleNamespace(_proc=proc))))
    state = {'cancelled': threading.Event(), 'process': None}
    browse._render_worker.state = state
    try:
        browse._remember_render_driver(pw)
        check(state['process'] is proc, 'capture the driver before Chromium launch')
        with patch.object(browse.os, 'name', 'nt'), \
             patch.object(browse.subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
             patch.object(browse.subprocess, 'run') as run:
            browse._kill_render_driver(state)
        check(run.call_args.args[0] == ['taskkill','/PID','987654','/T','/F'], run.call_args)
        check(run.call_args.kwargs['timeout'] == 2 and calls == ['kill'], (run.call_args, calls))
        calls.clear()
        # Linux add-on: include browser/grandchildren, leave unrelated processes alone.
        stats = {'/proc/10/stat': '10 (driver) S 1', '/proc/11/stat': '11 (browser) S 10',
                 '/proc/12/stat': '12 (renderer) S 11', '/proc/13/stat': '13 (other) S 1'}
        from io import StringIO
        proc.pid = 10
        with patch.object(browse.os, 'name', 'posix'), patch.object(browse.os, 'listdir', return_value=['10','11','12','13']), \
             patch.object(browse.signal, 'SIGKILL', 9, create=True), \
             patch('builtins.open', side_effect=lambda path: StringIO(stats[path])), \
             patch.object(browse.os, 'kill', side_effect=lambda pid, sig: calls.append(pid)):
            browse._kill_render_driver(state)
        check(calls == [12,11,10,'kill'], calls)
    finally:
        del browse._render_worker.state

def scenario_title_without_product_data_uses_fallback():
    _fresh(); calls=[]
    with patch.object(p.requests,'get',return_value=Response(body='<title>Store app</title>')), \
         patch.object(browse,'render_page',side_effect=lambda u: calls.append(u) or (u,HTML)):
        r=p.look_up_page('https://store.test/app','m')
    check(calls == ['https://store.test/app'] and r['lookup']['price']==79, r)

def scenario_price_meta_does_not_need_fallback():
    _fresh()
    html='<title>Meta</title><meta property="product:price:amount" content="12"><meta property="product:price:currency" content="USD">'
    with patch.object(p.requests,'get',return_value=Response(body=html)), patch.object(browse,'render_page') as render:
        r=p.look_up_page('https://store.test/meta','m')
    check(r['status']=='ok' and r['lookup']['price']==12 and not render.called,r)

def scenario_guard_names_dns_rebinding_limit():
    check('rebind' in net_guard.__doc__.lower(),'guard must document DNS rebinding limit')

def scenario_non_product_page_is_readable():
    _fresh()
    html = (Path(__file__).parent / 'fixtures/pages/camp_noschema.html').read_text(encoding='utf-8')
    with patch.object(p.requests, 'get', return_value=Response(body=html)), \
         patch.object(browse, 'render_page', return_value=None), \
         patch.object(page_facts, 'default_call', return_value={'ages': {'value': '6 to 11', 'quote': 'We welcome ages 6 to 11.'}}):
        r = p.look_up_page('https://demo.test/camp', 'm', facts=['ages'])
    check(r['status'] == 'ok' and r['lookup']['title'] == 'Demo Springfield Summer Camp', r)
    record = p.get(r['lookup']['lookup'])
    check(record['checked'] == 'page' and record['facts'][0]['quote'] == 'We welcome ages 6 to 11.', record)

def scenario_lookup_record_has_sources():
    _fresh()
    with patch.object(p.requests, 'get', return_value=Response()), \
         patch.object(page_facts, 'default_call', return_value={}):
        r = p.look_up_page('https://store.test/item', 'm', facts=['cost', 'sizes'])
    check(r['status'] == 'ok', r)
    d = p.get(r['lookup']['lookup'])
    check(d['origin'] == d['checked'] == 'page' and d['price_source'] == 'page', d)
    check(d['requested'] == ['price', 'sizes'] and d['missing'] == ['sizes'], d)
    check(d['facts'][0] == {'key': 'price', 'label': 'Price', 'value': '79',
          'source': 'page', 'url': 'https://store.test/item'}, d)

def scenario_lookup_control_exceptions_propagate_and_release_checks():
    from services import budget_guard, deletion
    html=(Path(__file__).parent/'fixtures/pages/camp_noschema.html').read_text(encoding='utf-8')
    for control in (budget_guard.BudgetExhausted, deletion.Cancelled):
        _fresh()
        with patch.object(p,'read_page',return_value=('https://demo.test/camp',html)), \
             patch.object(page_facts,'default_call',side_effect=control('probe control')):
            try: p.look_up_page('https://demo.test/camp','m',facts=['ages'])
            except control: pass
            else: raise AssertionError('lookup swallowed '+control.__name__)
        check(not p.for_mission('m') and not p._check_reservations.get('m'),'no stored record or held reservation')

def scenario_lookup_rejects_malformed_fact_names_before_fetch():
    for facts in ('ages', ['ages', {}], ['   '], ['!']):
        _fresh()
        with patch.object(p,'read_page') as read:
            result=p.look_up_page('https://demo.test/camp','m',facts=facts)
        check(result['status']=='error' and 'fact' in result['note'] and not read.called,result)
        check(not p.for_mission('m') and not p._check_reservations.get('m'),'invalid facts reserve no checks')

def scenario_render_control_exceptions_propagate():
    from services import budget_guard, deletion
    for control in (budget_guard.BudgetExhausted, deletion.Cancelled):
        _fresh()
        with patch.object(p.requests,'get',return_value=Response(body=WALL_HTML)), \
             patch.object(browse,'render_page',side_effect=control('probe render')):
            try: p.look_up_page('https://demo.test/camp','m',facts=['ages'])
            except control: pass
            else: raise AssertionError('render swallowed '+control.__name__)
        check(not p.for_mission('m') and not p._check_reservations.get('m'),'render control releases checks')

def scenario_generic_price_is_duplicated_on_record():
    _fresh()
    html = (Path(__file__).parent / 'fixtures/pages/camp_noschema.html').read_text(encoding='utf-8')
    with patch.object(p.requests, 'get', return_value=Response(body=html)), \
         patch.object(browse, 'render_page', return_value=None), \
         patch.object(page_facts, 'default_call', return_value={'price': {'value': '$199', 'quote': 'The price is $199.'}}):
        r = p.look_up_page('https://demo.test/camp', 'm', facts=['price'])
    check(r['status'] == 'ok', r)
    record = p.get(r['lookup']['lookup'])
    check((record['price'], record['currency'], record['price_source']) == (199.0, 'USD', 'page'), record)
    check(record['facts'][0]['value'] == '$199' and record['facts'][0]['source'] == 'page', record)

def scenario_walmart_robot_page_is_a_wall():
    _fresh()
    html = (Path(__file__).parent / 'fixtures/pages/robot_wall.html').read_text(encoding='utf-8')
    url = 'https://www.walmart.com/blocked?url=L2lwL3g='
    with patch.object(p.requests, 'get', return_value=Response(body=html)), \
         patch.object(browse, 'render_page', return_value=(url, html)):
        r = p.look_up_page(url, 'm')
    check(r == {'status': 'error', 'note': BLOCKED_NOTE} and not p.for_mission('m'), r)

def scenario_chromium_not_used_for_text_rich_page():
    _fresh()
    html = '<title>Demo camp</title><p>' + ('Springfield camp activities. ' * 120) + '</p>'
    with patch.object(p.requests, 'get', return_value=Response(body=html)), \
         patch.object(browse, 'render_page', side_effect=AssertionError('render called')) as render:
        final, saved = p.read_page('https://demo.test/camp')
    check(final == 'https://demo.test/camp' and saved == html and not render.called, final)

def scenario_page_deadline_aborts_slow_chunks_and_redirects():
    _fresh(); clock=[0.0]; closed=[]
    class Slow(Response):
        def iter_content(self, chunk_size=65536):
            for _ in range(2):
                clock[0]+=11
                yield b'<title>Slow</title>'
        def close(self): closed.append(True)
    with patch.object(p,'time',SimpleNamespace(monotonic=lambda:clock[0])), \
         patch.object(p.requests,'get',return_value=Slow()), patch.object(browse,'render_page') as render:
        r=p.look_up_page('https://store.test/slow','m')
    check(r['status']=='error' and 'long' in r['note'].lower() and closed and not render.called,r)
    check(not p.for_mission('m'),'timed out lookups are not stored')
    clock[0]=0; calls=[]
    def redirects(*a,**k):
        calls.append(a);clock[0]+=11
        return Response(302,'',{'Location':'https://store.test/again'})
    with patch.object(p,'time',SimpleNamespace(monotonic=lambda:clock[0])), patch.object(p.requests,'get',side_effect=redirects):
        r=p.look_up_page('https://store.test/slow','m')
    check(r['status']=='error' and 'long' in r['note'].lower() and len(calls)==2,r)

def scenario_find_expiry_and_staleness_escape_every_render_path():
    from services import find_options
    _fresh()
    failures = []
    for status in (200, 401, 403, 429):
        for raw_wall in (True, False):
            for signal in (find_options._Expired('probe expiry'), find_options._Stale('probe stale')):
                body = b'<title>Just a moment...</title>' if raw_wall else b'<html></html>'
                with patch.object(p, 'fetch', return_value=('https://demo.test/item', status, body)), \
                     patch.object(browse, 'render_page', side_effect=signal):
                    try: p.read_page('https://demo.test/item')
                    except type(signal) as actual:
                        if actual is not signal: failures.append((status, raw_wall, 'changed exception identity'))
                    except Exception as actual: failures.append((status, raw_wall, type(signal).__name__, repr(actual)))
                    else: failures.append((status, raw_wall, 'control exception swallowed'))
    check(not failures, failures)
    check(not p.for_mission('m') and not storage.page_checks_table.all(), 'control signals cannot store records or cache')


def scenario_product_price_overflow_keeps_readable_page_and_photo():
    _fresh()
    html = '<title>Demo Camp</title><meta property="og:image" content="/photo.jpg">' + \
        '<script type="application/ld+json">' + json.dumps({
            '@type': 'Product', 'name': 'Demo Camp', 'brand': 'Demo', 'startDate': '2026-07-01',
            'offers': {'price': 10**400, 'priceCurrency': 'USD'}}) + '</script>'
    with patch.object(p.requests, 'get', return_value=Response(body=html)), \
         patch.object(browse, 'render_page', side_effect=AssertionError('typed readable page needs no renderer')):
        result = p.look_up_page('https://demo.test/camp', 'm', facts=['dates', 'brand', 'price'])
    check(result['status'] == 'ok', result)
    record = p.get(result['lookup']['lookup'])
    check(record['checked'] == 'page' and record['check_note'] is None and record['image_url'] == 'https://demo.test/photo.jpg', record)
    check(record['price'] is None and record['currency'] == 'USD' and record['missing'] == ['price'], record)
    check({f['key']: f['value'] for f in record['facts']} == {'dates': '2026-07-01', 'brand': 'Demo'}, record)


if __name__ == '__main__':
    old = p.requests.get, browse.render_page, net_guard._resolve, twin._resolve
    net_guard._resolve = twin._resolve = public
    failed = 0
    try:
        for name, fn in list(globals().items()):
            if name.startswith('scenario_'):
                try:
                    fn(); print('PASS', name)
                except Exception:
                    failed += 1; print('FAIL', name); traceback.print_exc()
    finally:
        p.requests.get, browse.render_page, net_guard._resolve, twin._resolve = old
    raise SystemExit(bool(failed))
