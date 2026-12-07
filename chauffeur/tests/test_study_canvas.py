"""Canvas study reading: offline HTTP, real storage and generated text fixtures.

Run from chauffeur/: python -B tests/test_study_canvas.py
"""
from copy import deepcopy
import datetime as dt
import io
from unittest import mock
import zipfile

from harness import check
import requests

from services import storage, study_store as ss, study_canvas as sc


BASE = 'https://school.instructure.com'
FEED = {'id': 'study-feed', 'url': BASE + '/feeds/calendars/test.ics',
        'canvas_token': 'test-only-token', 'member_id': 'study-child', 'target_kind': 'tasks'}
NOW = dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
STAMP = '2026-11-30T10:00:00Z'


def _reset():
    for unit in ss.list_units(FEED['member_id']):
        ss.delete_unit(unit['id'])


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, xml in files.items():
            archive.writestr(name, xml)
    return out.getvalue()


def _pdf():
    # A small valid one-page PDF with an embedded text stream and correct offsets.
    stream = b'BT /F1 12 Tf 20 50 Td (CanvasWord) Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] '
               b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    out = b'%PDF-1.4\n'
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += str(i).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 6\n0000000000 65535 f \n'
    out += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    return out + f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()


def _response(data=None, *, links=None, status=200, content=b'', headers=None):
    response = mock.MagicMock(status_code=status, links=links or {}, content=content,
                              headers=headers or {})
    response.__enter__.return_value = response
    response.iter_content.side_effect = lambda chunk_size: (
        content[i:i + chunk_size] for i in range(0, len(content), chunk_size))
    response.json.return_value = deepcopy(data)
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
    return response


def _item(item_id, kind, **fields):
    return dict(id=item_id, type=kind, title=f'{kind} title', position=item_id,
                updated_at=STAMP, **fields)


def _modules():
    return [dict(id=10, name='Cells', position=2, unlock_at='2026-11-01T00:00:00Z', items=[
        _item(1, 'Page', page_url='cells', content_id=101,
              content_details={'unlock_at': '2026-11-02T00:00:00Z'},
              completion_requirement={'completed': True}),
        _item(2, 'Assignment', content_id=102,
              content_details={'description': '<p>Assignment body</p>', 'due_at': '2026-12-02T00:00:00Z'}),
        _item(3, 'Discussion', content_id=103),
        _item(4, 'Quiz', content_id=104),
        _item(5, 'File', content_id=105, content_details={'size': 10}),
        _item(6, 'File', content_id=106, content_details={'size': sc.MAX_FILE_BYTES + 1}),
        _item(7, 'ExternalUrl'), _item(8, 'ExternalTool'), _item(9, 'SubHeader')]),
        dict(id=20, name='Energy', position=1, items=[])]


def _server(modules, calls, *, foreign_next=False):
    def get(url, **kwargs):
        calls.append((url, kwargs))
        if url == BASE + '/api/v1/courses/42/modules':
            next_url = ('https://other.invalid/api/v1/modules' if foreign_next
                        else BASE + '/api/v1/courses/42/modules?page=2')
            return _response(modules[:1], links={'next': {'url': next_url}})
        if url == BASE + '/api/v1/courses/42/modules?page=2':
            return _response(modules[1:])
        if url.endswith('/pages/cells'):
            return _response({'body': '<p>Cell body</p><script>ignore me</script>'})
        if url.endswith('/discussion_topics/103'):
            return _response({'message': '<p>Discussion body</p>'})
        if url.endswith('/quizzes/104'):
            return _response({'description': '<p>Quiz description</p>'})
        if url.endswith('/files/105'):
            return _response({'size': 10, 'content-type': 'text/plain', 'display_name': 'cells.txt',
                              'url': BASE + '/signed/cells'})
        if url.endswith('/files/106'):
            return _response({'size': sc.MAX_FILE_BYTES + 1, 'content-type': 'text/plain',
                              'display_name': 'large.txt', 'url': BASE + '/signed/large'})
        if url == BASE + '/signed/cells':
            return _response(content=b'File body!')
        raise AssertionError(f'unexpected HTTP GET: {url}')
    return get


def _materials(module_id=10):
    unit = ss.find_canvas_unit(FEED['member_id'], 42, module_id)
    return {row['canvas_item_id']: row for row in ss.list_materials(unit['id'])
            if row['source'] == 'canvas'}


def scenario_text_extraction():
    docx = _zip({'word/document.xml': '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                 '<w:body><w:p><w:r><w:t>First </w:t></w:r><w:r><w:t>paragraph</w:t></w:r></w:p>'
                 '<w:p><w:r><w:t>Second</w:t></w:r></w:p></w:body></w:document>'})
    check(sc.extract_text(docx, '', 'work.docx') == 'First paragraph\nSecond', 'DOCX paragraphs and runs')
    def slide(text):
        return ('<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                f'<a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>')
    pptx = _zip({'ppt/slides/slide10.xml': slide('Ten'), 'ppt/slides/slide2.xml': slide('Two'),
                 'ppt/slides/slide1.xml': slide('One')})
    check(sc.extract_text(pptx, '', 'work.pptx') == 'One\n\nTwo\n\nTen', 'numeric slide order')
    check('CanvasWord' in (sc.extract_text(_pdf(), 'application/pdf', 'wrong.txt') or ''), 'real PDF text and MIME priority')
    for mime, name in [('text/plain', 'x'), ('text/markdown', 'x'), ('text/csv', 'x'),
                       ('application/octet-stream', 'x.md'), ('', 'x.csv')]:
        check(sc.extract_text(b' One\n\n\n\nTwo \xff ', mime, name) == 'One\n\nTwo \ufffd', 'plain decoding and blank lines')
    check(sc.extract_text(b'raw', 'text/plain', 'wrong.pdf') == 'raw', 'plain MIME wins over PDF extension')
    for data, mime, name in [(b'raw', 'image/png', 'x.png'), (b'bad zip', '', 'x.docx'),
                              (b'bad zip', '', 'x.pptx'), (b'bad pdf', '', 'x.pdf'),
                              (b' \n\n', 'text/plain', 'x')]:
        check(sc.extract_text(data, mime, name) is None, 'unknown, corrupt and empty return None')
    check(len(sc.extract_text(b'x' * 100_100, 'text/plain', 'x')) == sc.MAX_TEXT_CHARS, 'extraction cap')
    check(sc.html_text('<p>A &amp; B</p>') == 'A & B', 'HTML helper')
    check(len(sc.html_text('x' * 100_100)) == sc.MAX_TEXT_CHARS, 'HTML cap')


def scenario_read_course_and_change_detection():
    _reset()
    modules, calls = _modules(), []
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, calls)):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result == {'units': 2, 'changed_materials': 9, 'status': 'ok: 2 units'}, 'paged modules read')
    units = ss.list_units(FEED['member_id'])
    check([(u['name'], u['position']) for u in units] == [('Energy', 1), ('Cells', 2)], 'unit names and positions')
    check(all(u['last_read'] == NOW.isoformat() for u in units), 'read timestamp even for new units')
    rows = _materials()
    check([rows[str(i)]['text'] for i in range(1, 6)] ==
          ['Cell body', 'Assignment body', 'Discussion body', 'Quiz description', 'File body!'], 'all readable types')
    check(all(not rows[str(i)]['readable'] and rows[str(i)]['text'] == '' for i in range(6, 10)), 'skipped and title-only types')
    check(rows['1']['meta']['completed'] is True and rows['1']['meta']['content_id'] == 101, 'completion and content id')
    check(rows['1']['meta']['drip'] is True and rows['2']['meta']['due_at'] == '2026-12-02T00:00:00Z', 'drip and due date')
    check(rows['2']['meta']['unlock_at'] == modules[0]['unlock_at'] and
          rows['1']['meta']['module_position'] == 2 and rows['1']['meta']['gone'] is False, 'module signals')
    check(rows['5']['meta']['size'] == 10, 'file size')
    check(calls[0][1]['params'] == {'include[]': ['items', 'content_details'], 'per_page': 50}, 'module include query')
    download = [kw for url, kw in calls if url == BASE + '/signed/cells']
    check(download == [{'headers': {'User-Agent': 'Chauffeur study reader'}, 'auth': sc._no_public_auth,
                        'timeout': sc.TIMEOUT, 'allow_redirects': False,
                        'stream': True}], 'same-host signed download has no token')
    check(not any(url.endswith('/signed/large') for url, _ in calls), 'large file never downloaded')

    calls.clear()
    modules[0]['name'], modules[0]['position'] = 'Renamed unit', 3
    modules[0]['items'][0]['title'] = 'Changed title without timestamp'
    modules[0]['items'][0]['position'] = 12
    modules[0]['items'][0]['completion_requirement']['completed'] = False
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, calls)):
        result = sc.read_course(FEED, 42, now=NOW + dt.timedelta(hours=1))
    check(result['changed_materials'] == 0 and len(calls) == 2, 'unchanged items make only module calls')
    rows = _materials()
    check(rows['1']['title'] == 'Page title' and rows['1']['position'] == 12 and
          rows['1']['meta']['completed'] is False, 'reuse title but update position and signals')
    check(ss.find_canvas_unit(FEED['member_id'], 42, 10)['name'] == 'Renamed unit', 'rename existing unit')

    calls.clear()
    modules[0]['items'][0]['updated_at'] = '2026-12-01T12:00:00Z'
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, calls)):
        result = sc.read_course(FEED, 42, now=NOW)
    check(len(calls) == 3 and calls[-1][0].endswith('/pages/cells'), 'only changed page re-read')
    check(result['changed_materials'] == 0, 'identical re-read text does not count as changed')

    modules[0]['items'] = modules[0]['items'][1:]
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, [])):
        sc.read_course(FEED, 42, now=NOW)
    check(_materials()['1']['meta']['gone'] is True, 'removed row retained and marked gone')
    with mock.patch('services.study_canvas.requests.get', return_value=_response([])):
        sc.read_course(FEED, 42, now=NOW)
    check(len(ss.list_units(FEED['member_id'])) == 2, 'removed modules remain')


def scenario_pdf_limits_and_cleanup():
    pages, textpages = [], []
    document = mock.MagicMock()
    document.__len__.return_value = 3
    def page_at(index):
        page, textpage = mock.Mock(), mock.Mock()
        textpage.get_text_range.return_value = f'Page {index}'
        page.get_textpage.return_value = textpage
        pages.append(page)
        textpages.append(textpage)
        return page
    document.__getitem__.side_effect = page_at
    with mock.patch('pypdfium2.PdfDocument', return_value=document), \
         mock.patch.object(sc, 'MAX_PDF_PAGES', 2):
        check(sc.extract_text(b'fixture', 'application/pdf', 'x') == 'Page 0\n\nPage 1', 'PDF page limit')
    check(len(pages) == 2 and document.close.call_count == 1 and
          all(p.close.call_count == 1 for p in pages + textpages), 'all PDF handles closed')
    document.reset_mock()
    page, textpage = mock.Mock(), mock.Mock()
    document.__getitem__.side_effect = None
    document.__getitem__.return_value = page
    page.get_textpage.return_value = textpage
    textpage.get_text_range.side_effect = ValueError('bad text fixture')
    with mock.patch('pypdfium2.PdfDocument', return_value=document):
        check(sc.extract_text(b'fixture', 'application/pdf', 'x') is None, 'PDF failure contained')
    check(document.close.call_count == page.close.call_count == textpage.close.call_count == 1,
          'PDF handles closed on exception')


def scenario_size_changes_and_item_failures():
    _reset()
    modules = _modules()
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, [])):
        sc.read_course(FEED, 42, now=NOW)
    before = _materials()['5']
    modules[0]['items'][4]['content_details']['size'] = 11
    calls = []
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(modules, calls)):
        sc.read_course(FEED, 42, now=NOW)
    check(any(url.endswith('/files/105') for url, _ in calls), 'size change re-reads file')
    # A failed page/file must not overwrite its existing row or abort later items.
    modules[0]['items'][0]['updated_at'] = 'new'
    modules[0]['items'][4]['updated_at'] = 'new'
    server = _server(modules, [])
    def broken(url, **kwargs):
        if url.endswith('/pages/cells') or url.endswith('/files/105'):
            raise requests.Timeout('offline fixture')
        return server(url, **kwargs)
    old_page, old_file = _materials()['1'], _materials()['5']
    with mock.patch('services.study_canvas.requests.get', side_effect=broken):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result['status'] == 'ok: 2 units' and result['changed_materials'] == 0, 'failed items isolated')
    check(_materials()['1'] == old_page and _materials()['5'] == old_file, 'failed reads keep old rows')
    check(before['id'] == old_file['id'], 'same file row after refresh')


def scenario_host_guard_and_paging_bounds():
    _reset()
    with mock.patch('services.study_canvas.requests.get') as get:
        for url in ['https://other.invalid/api/v1/files/1', BASE + '/other',
                    'http://school.instructure.com/api/v1/files/1', BASE + '.evil/api/v1/files/1']:
            try:
                sc._api_get(BASE, FEED['canvas_token'], url)
            except ValueError:
                pass
            else:
                raise AssertionError('unsafe URL accepted')
        check(not get.called, 'unsafe requests never sent')
    calls = []
    with mock.patch('services.study_canvas.requests.get', side_effect=_server(_modules(), calls, foreign_next=True)):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result['units'] == 1 and all(url.startswith(BASE + '/') for url, _ in calls), 'foreign paging stopped')
    looping = _response([], links={'next': {'url': BASE + '/api/v1/courses/42/modules?page=2'}})
    with mock.patch('services.study_canvas.requests.get', return_value=looping) as get:
        sc.read_course(FEED, 42, now=NOW)
    check(get.call_count == sc.MAX_PAGES, 'paging capped')
    with mock.patch('services.study_canvas.requests.get', return_value=_response([])) as get:
        sc._api_get(BASE, FEED['canvas_token'], BASE + '/api/v1/courses/42/modules')
    check(get.call_args.kwargs['allow_redirects'] is False, 'API cannot redirect token to non-API URL')


def scenario_course_errors():
    for code in [401, 403, 500]:
        with mock.patch('services.study_canvas.requests.get', return_value=_response(status=code)):
            result = sc.read_course(FEED, 42, now=NOW)
        expected = ('error: Canvas refused the token — make a new one' if code in (401, 403)
                    else 'error: Canvas answered 500')
        check(result['status'] == expected, 'HTTP status without raising')
    with mock.patch('services.study_canvas.requests.get', side_effect=requests.ConnectionError):
        check(sc.read_course(FEED, 42)['status'] == 'error: could not reach Canvas (ConnectionError)', 'network status')
    check(sc.read_course(dict(FEED, canvas_token=''), 42)['status'] == 'no token', 'no token')
    check(sc.read_course(dict(FEED, url='http://school.invalid'), 42)['status'] ==
          'error: the feed is not an https Canvas address', 'bad feed host')


def scenario_current_courses():
    tasks = [{'course_key': 'course_8', 'status': 'open', 'due_date': '2025-01-01'},
             {'course_key': 'course_3', 'status': 'done', 'due_date': '2026-11-10'},
             {'course_key': 'course_2', 'status': 'done', 'due_date': '2026-11-09'},
             {'course_key': 'course_4', 'status': 'done', 'due_date': '2026-12-02'},
             {'course_key': 'course_8', 'status': 'open'},
             {'course_key': 'not_course_9', 'status': 'open'},
             {'course_key': 'course_bad', 'status': 'open'},
             {'course_key': 'course_5', 'status': 'done', 'due_date': 'bad'}]
    with mock.patch.object(storage, 'get_kid_tasks', return_value=tasks) as get:
        check(sc.current_courses(FEED['member_id'], today=NOW.date()) == [3, 8], 'open and inclusive recent done courses')
    check(get.call_args == mock.call(FEED['member_id'], include_done=True), 'includes completed tasks')


def scenario_refresh_feed_and_all():
    feed = dict(FEED, study_read={'1': (NOW - dt.timedelta(hours=2)).isoformat(),
                                 '2': (NOW - dt.timedelta(hours=21)).isoformat()})
    result = {'units': 2, 'changed_materials': 3, 'status': 'ok: 2 units'}
    with mock.patch.object(sc, 'current_courses', return_value=[1, 2, 3]), \
         mock.patch.object(sc, 'read_course', return_value=result) as read, \
         mock.patch.object(storage, 'update_ics_feed') as update:
        got = sc.refresh_feed(feed, now=NOW)
        check(got == {'courses': 2, 'units': 4, 'changed_materials': 6,
                      'statuses': {'2': 'ok: 2 units', '3': 'ok: 2 units'}}, 'aggregate refresh')
        check([call.args[1] for call in read.call_args_list] == [2, 3], '20 hour throttle')
        check(update.call_count == 2 and update.call_args.args[1]['study_read']['3'] == NOW.isoformat(), 'persist each read')
        read.reset_mock()
        sc.refresh_feed(feed, now=NOW, force=True)
        check(read.call_count == 3, 'force reads all')
        read.reset_mock()
        check(sc.refresh_feed(dict(feed, canvas_token=''), now=NOW)['courses'] == 0, 'missing token skipped')
        check(sc.refresh_feed(dict(feed, target_kind='events'), now=NOW)['courses'] == 0, 'non-task feed skipped')
        check(not read.called, 'skipped feeds make no reads')
    with mock.patch.object(storage, 'get_ics_feeds', return_value=[FEED, dict(FEED, canvas_token=''),
                                                                 dict(FEED, target_kind='events')]), \
         mock.patch.object(sc, 'refresh_feed', return_value={'courses': 1, 'units': 2,
                                                           'changed_materials': 3, 'statuses': {}}) as refresh:
        got = sc.refresh_all(now=NOW)
    check(refresh.call_count == 1 and got['courses'] == 1 and got['units'] == 2, 'all filters and totals')
    with mock.patch.object(storage, 'get_ics_feeds', side_effect=RuntimeError('fixture')):
        check(isinstance(sc.refresh_all(now=NOW), dict), 'refresh_all never raises')
    with mock.patch.object(storage, 'get_ics_feeds', return_value=[FEED, dict(FEED, id='second')]), \
         mock.patch.object(sc, 'refresh_feed', side_effect=[RuntimeError('fixture'),
              {'courses': 1, 'units': 1, 'changed_materials': 0, 'statuses': {}}]) as refresh:
        got = sc.refresh_all(now=NOW)
    check(refresh.call_count == 2 and got['units'] == 1, 'feed failure does not block others')


def scenario_sync_hook():
    from services import canvas_courses, ics_sync
    feed_id = storage.add_ics_feed(dict(FEED, id='study-hook-feed'))
    output = {'added': 0, 'updated': 0, 'removed': 0, 'total': 0, 'error': None}
    try:
        for fail_names, fail_study, token in [(False, False, True), (True, False, True),
                                               (False, True, True), (False, False, False)]:
            storage.update_ics_feed(feed_id, {'canvas_token': 'fixture' if token else ''})
            def names(feed):
                if fail_names:
                    raise RuntimeError('name fixture failed')
                storage.update_ics_feed(feed_id, {'canvas_status': 'updated by names'})
            with mock.patch.object(ics_sync, 'fetch_and_parse', return_value={'items': {}}), \
                 mock.patch.object(ics_sync, '_local_tz', return_value=dt.timezone.utc), \
                 mock.patch.object(ics_sync, '_sync_feed_tasks', return_value=output), \
                 mock.patch.object(canvas_courses, 'refresh_class_names', side_effect=names) as name_read, \
                 mock.patch.object(sc, 'refresh_feed', side_effect=RuntimeError('study fixture failed')
                                   if fail_study else None) as study_read, \
                 mock.patch('builtins.print') as printed:
                got = ics_sync.sync_feed(storage.get_ics_feed(feed_id))
            check(got == output, 'study and name failures cannot fail task sync')
            check(name_read.call_count == study_read.call_count == int(token), 'hook inside token branch')
            if token and not fail_names:
                check(study_read.call_args.args[0]['canvas_status'] == 'updated by names', 'study gets freshly stored feed')
            if fail_names or fail_study:
                check(printed.called, 'hook failure printed')
    finally:
        storage.delete_ics_feed(feed_id)


def scenario_api_url_regressions():
    bad_urls = [BASE + suffix for suffix in [
        '/api/v1/;%2e%2e%2f%2e%2e%2fadmin',
        '/api/v1/x;%2f..%2f..%2fadmin',
        '/api/v1/..\\..\\admin', '/api/v1/%5c..%5c..%5cadmin',
        '/api/v1/%252e%252e/admin', '/api/v1/x/./admin',
        '/api/v1/x\r\n/admin', '/api/v1/x /admin', '/api/v1/x%20/admin',
        '/api/v1/x%250a/admin', '/api/v1/x%255c/admin', '/api/v1/x\x7f/admin']]
    bad_urls += ['https://user@school.instructure.com/api/v1/x',
                 'https://user:pass@school.instructure.com/api/v1/x',
                 'https://other.invalid/api/v1/x', 'http://school.instructure.com/api/v1/x']
    bad_pairs = [(BASE, url) for url in bad_urls] + [
        ('http://school.instructure.com', 'http://school.instructure.com/api/v1/x'),
        ('https://user@school.instructure.com', 'https://user@school.instructure.com/api/v1/x'),
        (BASE + '\n', BASE + '/api/v1/x'), (BASE + '\\', BASE + '/api/v1/x')]
    with mock.patch('services.study_canvas.requests.get', return_value=_response([])) as get:
        for base, url in bad_pairs:
            try:
                sc._api_get(base, 'SECRET', url)
            except ValueError:
                pass
            else:
                raise AssertionError(f'unsafe URL accepted: {url!r}')
        check(not get.called, 'all URL bypasses rejected before HTTP')
    check(sc._is_safe_api_url(BASE, BASE + '/api/v1/courses/42/modules?page=2'), 'valid paging URL')
    check(sc._is_safe_api_url(BASE, BASE + '/api/v1/courses/42/pages/cell%20biology') is False,
          'decoded whitespace rejected')
    for next_url in [BASE + '/login', bad_urls[0], bad_urls[2], 'https://other.invalid/api/v1/x']:
        _reset()
        response = _response([dict(id=10, name='Page one', position=1, items=[])],
                             links={'next': {'url': next_url}})
        with mock.patch('services.study_canvas.requests.get', return_value=response) as get:
            result = sc.read_course(FEED, 42, now=NOW)
        check(result['status'] == 'ok: 1 units' and get.call_count == 1, 'unsafe next preserves page one')
        check(ss.list_units(FEED['member_id'])[0]['name'] == 'Page one', 'page one persisted')


def scenario_position_regressions():
    _reset()
    modules = [dict(id=10, name='Mod Null Pos', position=None, items=[]),
               dict(id=20, name='Mod Int Pos', position=2, items=[])]
    with mock.patch('services.study_canvas.requests.get', return_value=_response(modules)):
        check(sc.read_course(FEED, 42, now=NOW)['status'] == 'ok: 2 units', 'review null module position input')
    check([u['position'] for u in ss.list_units(FEED['member_id'])] == [1, 2], 'null module position fallback')
    for bad_position in [None, True, False, '3', 1.5]:
        _reset()
        modules = [dict(id=10, name='Mod 1', position=1, items=[
            dict(id=1, type='SubHeader', title='Null Pos', position=bad_position),
            dict(id=2, type='SubHeader', title='Good Pos', position=2)]),
            dict(id=20, name='Mod Int Pos', position=bad_position, items=[])]
        with mock.patch('services.study_canvas.requests.get', return_value=_response(modules)):
            for _ in range(2):
                check(sc.read_course(FEED, 42, now=NOW)['status'] == 'ok: 2 units', 'repeat read with bad position')
        units, rows = ss.list_units(FEED['member_id']), _materials()
        check([u['position'] for u in units] == [1, 2] and
              all(type(u['position']) is int for u in units), 'module positions are ints')
        check([rows[str(i)]['position'] for i in (1, 2)] == [1, 2] and
              all(type(r['position']) is int for r in rows.values()), 'item positions are ints')
        check(ss.delete_unit(units[0]['id']), 'normalized unit can be deleted')


def scenario_malformed_listing_regressions():
    _reset()
    good = dict(id=20, name='Good Unit', position=2, items=[
        dict(id=1, type='SubHeader', title='Good Item', position=1)])
    with mock.patch('services.study_canvas.requests.get', return_value=_response([good])):
        sc.read_course(FEED, 42, now=NOW)
    before_units, before_rows = ss.list_units(FEED['member_id']), _materials(20)
    for payload in [{'errors': ['bad']}, 'bad', None, 42]:
        # Even a valid first page must not be stored if a later page is malformed.
        page = _response([dict(good, name='Should not change')],
                         links={'next': {'url': BASE + '/api/v1/modules?page=2'}})
        with mock.patch('services.study_canvas.requests.get', side_effect=[page, _response(payload)]):
            result = sc.read_course(FEED, 42, now=NOW + dt.timedelta(hours=1))
        check(result == {'units': 0, 'changed_materials': 0, 'status': 'error: unexpected Canvas reply'},
              'non-list modules rejected as malformed')
        check(ss.list_units(FEED['member_id']) == before_units and _materials(20) == before_rows,
              'malformed response never changes storage')
    invalid_json = _response()
    invalid_json.json.side_effect = ValueError('invalid JSON fixture')
    with mock.patch('services.study_canvas.requests.get', return_value=invalid_json):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result['status'] == 'error: unexpected Canvas reply' and
          ss.list_units(FEED['member_id']) == before_units and _materials(20) == before_rows,
          'invalid JSON never changes storage')
    _reset()
    bad_modules = [dict(id=99, name=None, position=1, items=[]), None, 'bad',
                   dict(name='Missing id', items=[]), dict(id=None, name='Null id'),
                   dict(id='', name='Empty id', items=[]),
                   dict(id=98, name='   '), dict(id=97, name=42)]
    bad_items = [None, 'bad', dict(id=50, type='SubHeader', title='Bad details', content_details='bad'),
                 dict(type='SubHeader', title='No ID', position=1),
                 dict(id=None, type='SubHeader', title='Null ID', position=1),
                 dict(id='', type='SubHeader', title='Empty ID', position=1),
                 dict(id=51, type='SubHeader', title='Odd unlock', content_details={'unlock_at': []})]
    first = dict(id=10, name='First', items=bad_items + [dict(good['items'][0], id=2)])
    with mock.patch('services.study_canvas.requests.get', return_value=_response(bad_modules + [first, good])):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result['status'] == 'ok: 2 units' and result['units'] == 2, 'bad modules isolated')
    check('2' in _materials() and '1' in _materials(20), 'bad items do not block following items or modules')
    check(set(_materials()) <= {'2', '51'}, 'missing ids and malformed details never persist bogus rows')
    # A storage failure in one module is also isolated from the next module.
    _reset()
    find = ss.find_canvas_unit
    def find_or_fail(member, course, module):
        if module == 10:
            raise ValueError('bad module fixture')
        return find(member, course, module)
    with mock.patch('services.study_canvas.requests.get', return_value=_response([first, good])), \
         mock.patch.object(ss, 'find_canvas_unit', side_effect=find_or_fail):
        result = sc.read_course(FEED, 42, now=NOW)
    check(result['status'] == 'ok: 1 units' and '1' in _materials(20), 'per-module failure isolated')


def scenario_change_token_and_listing_size_regressions():
    _reset()
    item = _item(1, 'Page', page_url='cells', content_details={'updated_at': STAMP})
    modules = [dict(id=10, name='Unit 1', items=[item])]
    for item_stamp, details_stamp, body in [
            (STAMP, STAMP, 'Old text'), (STAMP, '2026-12-01T15:00:00Z', 'EDITED text'),
            ('2026-12-01T16:00:00Z', '2026-12-01T15:00:00Z', 'Wrapper edited text')]:
        item['updated_at'], item['content_details']['updated_at'] = item_stamp, details_stamp
        with mock.patch('services.study_canvas.requests.get', side_effect=[
                _response(modules), _response({'body': f'<p>{body}</p>'})]) as get:
            result = sc.read_course(FEED, 42, now=NOW)
        check(get.call_count == 2 and result['changed_materials'] == 1 and _materials()['1']['text'] == body,
              'either timestamp triggers reread')
        meta = _materials()['1']['meta']
        check(meta['updated_at'] == f'{item_stamp}|{details_stamp}', 'both timestamps stored in meta')
    for details, item_size, endpoint_size in [({'size': None}, None, 10), ({'size': 10}, None, 12),
                                               ({'size': None}, 10, 12), ({'size': 0}, 10, 12)]:
        _reset()
        item = _item(5, 'File', content_id=105, content_details=details, size=item_size)
        modules = [dict(id=10, name='Unit 1', items=[item])]
        with mock.patch('services.study_canvas.requests.get', side_effect=[_response(modules),
                _response({'size': endpoint_size, 'content-type': 'text/plain', 'display_name': 'a.txt',
                           'url': BASE + '/dl/a'}), _response(content=b'File body!')]):
            sc.read_course(FEED, 42, now=NOW)
        check(_materials()['5']['meta']['size'] == endpoint_size, 'endpoint size retained')
        with mock.patch('services.study_canvas.requests.get', return_value=_response(modules)) as get:
            result = sc.read_course(FEED, 42, now=NOW)
        check(get.call_count == 1 and result['changed_materials'] == 0, 'unchanged file never redownloaded on size mismatch')
        if item_size == 10 and details['size'] is None:
            item['size'] = 11
            with mock.patch('services.study_canvas.requests.get', side_effect=[_response(modules),
                    _response({'size': sc.MAX_FILE_BYTES + 1})]) as get:
                sc.read_course(FEED, 42, now=NOW)
            check(get.call_count == 2, 'item size fallback detects listing changes')


def scenario_omitted_items_regression():
    _reset()
    module = dict(id=10, name='Unit 1', position=1, items=[_item(1, 'SubHeader')])
    with mock.patch('services.study_canvas.requests.get', return_value=_response([module])):
        sc.read_course(FEED, 42, now=NOW)
    before = _materials()
    for items in ['omitted', None, {}, 'bad']:
        module = dict(id=10, name='Renamed unit', position=3, items_count=60, items_url='...')
        if items != 'omitted':
            module['items'] = items
        with mock.patch('services.study_canvas.requests.get', return_value=_response([module])):
            check(sc.read_course(FEED, 42, now=NOW)['status'] == 'ok: 1 units', 'missing items accepted')
        unit = ss.find_canvas_unit(FEED['member_id'], 42, 10)
        check(_materials() == before, 'omitted or non-list items leave materials untouched')
        check(unit['name'] == 'Renamed unit' and unit['position'] == 3, 'unit signals still update')
    with mock.patch('services.study_canvas.requests.get', return_value=_response([dict(module, items=[])])):
        sc.read_course(FEED, 42, now=NOW)
    check(_materials()['1']['meta']['gone'] is True, 'explicit empty list still marks gone')


def scenario_refresh_failure_retry_regression():
    for failure in [requests.ConnectionError('net blip'), requests.Timeout('timeout'),
                    _response(status=500), _response({'errors': ['bad reply']}),
                    _response(status=401), _response(status=403), _response([])]:
        feed = dict(FEED, study_read={})
        def update(feed_id, fields):
            feed.update(deepcopy(fields))
        kwargs = {'side_effect': failure} if isinstance(failure, Exception) else {'return_value': failure}
        with mock.patch.object(sc, 'current_courses', return_value=[42]), \
             mock.patch.object(storage, 'update_ics_feed', side_effect=update) as saved, \
             mock.patch('services.study_canvas.requests.get', **kwargs):
            first = sc.refresh_feed(feed, now=NOW)
            second = sc.refresh_feed(feed, now=NOW + dt.timedelta(hours=1))
        should_stamp = first['statuses']['42'].startswith(('ok:', 'error: Canvas refused the token'))
        check(second['courses'] == (0 if should_stamp else 1), 'hourly retry after transient or malformed reply')
        check(saved.call_count == int(should_stamp) and bool(feed['study_read']) == should_stamp,
              'only success and token refusal stamp course')


def scenario_streamed_download_regression():
    # The metadata omits size; the response length and actual stream must each enforce the cap.
    for headers, chunks, expected_reads, expected_text in [
            ({'Content-Length': str(sc.MAX_FILE_BYTES + 1)}, [b'never read'], 0, ''),
            ({}, [b'x' * 65536] * (sc.MAX_FILE_BYTES // 65536) + [b'x', b'never read'],
             sc.MAX_FILE_BYTES // 65536 + 1, ''),
            ({'Content-Length': '1'}, [b'x' * 65536] * (sc.MAX_FILE_BYTES // 65536) + [b'x', b'never read'],
             sc.MAX_FILE_BYTES // 65536 + 1, ''),
            ({'Content-Length': 'invalid'}, [b'x' * 65536] * (sc.MAX_FILE_BYTES // 65536) + [b'x', b'never read'],
             sc.MAX_FILE_BYTES // 65536 + 1, ''),
            ({'Content-Length': 'invalid'}, [b'hello'], 1, 'hello'),
            ({}, [b'hello'], 1, 'hello')]:
        _reset()
        modules = [dict(id=10, name='Unit 1', items=[_item(5, 'File', content_id=105)])]
        download = _response(headers=headers)
        yielded = []
        def stream(chunk_size):
            check(chunk_size == 65536, 'bounded chunk size')
            for chunk in chunks:
                yielded.append(chunk)
                yield chunk
        download.iter_content.side_effect = stream
        with mock.patch('services.study_canvas.requests.get', side_effect=[_response(modules),
                _response({'content-type': 'text/plain', 'display_name': 'huge.txt', 'url': BASE + '/dl/huge'}),
                download]) as get:
            result = sc.read_course(FEED, 42, now=NOW)
        check(result['status'] == 'ok: 1 units' and _materials()['5']['text'] == expected_text,
              'oversize streams saved unreadable, small streams extracted')
        check(len(yielded) == expected_reads, 'oversized stream stops immediately')
        check(download.__exit__.call_count == 1, 'stream response closed even on early return')
        check(get.call_args.kwargs == {'headers': {'User-Agent': 'Chauffeur study reader'}, 'auth': sc._no_public_auth,
                                       'timeout': sc.TIMEOUT, 'allow_redirects': False,
                                       'stream': True}, 'streamed download has no token')
        if not expected_reads:
            check(not download.iter_content.called, 'large Content-Length rejected before reading')


def scenario_null_description_and_missing_ids_regressions():
    for description in [None, '', ' \t\n ', 42]:
        _reset()
        module = dict(id=10, name='Unit 1', items=[_item(3, 'Discussion', content_id=103,
                       content_details={'description': description})])
        with mock.patch('services.study_canvas.requests.get', side_effect=[_response([module]),
                _response({'message': '<p>Real discussion prompt</p>'})]) as get:
            sc.read_course(FEED, 42, now=NOW)
        check(get.call_count == 2 and get.call_args.args[0].endswith('/discussion_topics/103'),
              'null or empty description fetches discussion endpoint')
        check(_materials()['3']['text'] == 'Real discussion prompt' and _materials()['3']['readable'],
              'discussion message is readable')
    for kind in ['Page', 'Assignment', 'Discussion', 'Quiz', 'File']:
        for missing in [None, '']:
            _reset()
            field = 'page_url' if kind == 'Page' else 'content_id'
            item = _item(1, kind, **{field: missing}, content_details={'description': '<p>Inline text</p>'})
            with mock.patch('services.study_canvas.requests.get', return_value=_response([
                    dict(id=10, name='Unit 1', items=[item])])) as get:
                sc.read_course(FEED, 42, now=NOW)
            row = _materials()['1']
            check(get.call_count == 1 and row['text'] == '' and not row['readable'],
                  f'{kind} with missing id is saved unreadable without item HTTP')
    _reset()
    with mock.patch('services.study_canvas.requests.get', return_value=_response([
            dict(id=10, name='Unit 1', items=[_item(1, 'Page', page_url=42)])])) as get:
        sc.read_course(FEED, 42, now=NOW)
    check(get.call_count == 1 and not _materials()['1']['readable'], 'non-string page URL rejected')


def scenario_empty_unlock_and_extension_regressions():
    _reset()
    modules = [dict(id=10, name='Unit 1', unlock_at='', items=[
        _item(1, 'SubHeader', content_details={'unlock_at': ''}),
        _item(2, 'SubHeader', content_details={'unlock_at': '2026-11-01T00:00:00Z'})])]
    with mock.patch('services.study_canvas.requests.get', return_value=_response(modules)):
        sc.read_course(FEED, 42, now=NOW)
    rows = _materials()
    check(rows['1']['meta']['unlock_at'] is None and all(not r['meta']['drip'] for r in rows.values()),
          'empty unlock is None and does not create drip')
    check(sc.extract_text(b'hello', 'application/octet-stream', 'txt') is None, 'dotless filename is not an extension')
    check(sc.extract_text(b'hello', 'application/octet-stream', 'a.txt') == 'hello', 'real extension still supported')


def scenario_collect_links():
    html = '''<a href="/files/7#page=2"> A <b>&amp; B</b> </a>
        <a href="https://reader.example/read#top">Read</a>
        <a href="/files/7#other">Duplicate</a><a href="#local">Local</a>
        <a href="mailto:x@example.com">Mail</a><a href="javascript:void(0)">JS</a>
        <a href="">Empty</a><a>No href</a><a href="//reader.example/blank"></a>'''
    check(sc.collect_links(html, BASE) == [(BASE + '/files/7', 'A & B'),
          ('https://reader.example/read', 'Read'), ('https://reader.example/blank', '')],
          'resolve, strip fragments, dedupe, filter schemes and preserve labels')
    links = sc.collect_links(''.join(f'<a href="/{i}">{"x" * 250}</a>' for i in range(35)), BASE)
    check(len(links) == 30 and all(len(label) == 200 for _, label in links), 'link and label caps')


def _public_addresses(host, port):
    return [(2, 1, 6, '', ('8.8.8.8', port))]


def scenario_public_fetch_guards():
    with mock.patch.object(sc, '_resolve_addresses') as resolve, \
         mock.patch.object(sc.requests, 'get') as get:
        for address in ['127.0.0.1', '10.1.2.3', '192.168.1.2', '169.254.1.1', '::1',
                        '::ffff:127.0.0.1', '224.0.0.1', '240.0.0.1']:
            resolve.return_value = [(2, 1, 6, '', (address, 443))]
            check(sc._fetch_public('https://reader.example/x') == 'blocked', 'non-global address refused')
        resolve.return_value = _public_addresses('x', 443) + [(2, 1, 6, '', ('10.0.0.1', 443))]
        check(sc._fetch_public('https://reader.example/x') == 'blocked', 'every DNS address checked')
        for url in ['file:///etc/passwd', 'https:///no-host', 'http://user:pass@reader.example/x']:
            check(sc._fetch_public(url) == 'blocked', 'unsafe URL refused')
        check(not get.called, 'blocked before any request')

    def lookup(host, port):
        return [(2, 1, 6, '', ('127.0.0.1' if host == 'private.example' else '8.8.8.8', port))]
    with mock.patch.object(sc, '_resolve_addresses', side_effect=lookup), \
         mock.patch.object(sc.requests, 'get', return_value=_response(
             status=302, headers={'Location': 'http://private.example/x'})) as get:
        check(sc._fetch_public('https://reader.example/x') == 'blocked' and get.call_count == 1,
              'redirect target rechecked before request')
    with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
         mock.patch.object(sc.requests, 'get', return_value=_response(
             status=302, headers={'Location': '/again'})) as get:
        check(sc._fetch_public('https://reader.example/x') == 'failed' and get.call_count == 6,
              'at most five redirects followed')
    for headers, content in [({'Content-Length': '11'}, b''), ({}, b'x' * 11)]:
        with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
             mock.patch.object(sc, 'MAX_FILE_BYTES', 10), \
             mock.patch.object(sc.requests, 'get', return_value=_response(headers=headers, content=content)):
            check(sc._fetch_public('https://reader.example/x') == 'too large', 'header and stream size caps')
    with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
         mock.patch.object(sc.requests, 'get', return_value=_response(
             content=b'Public text', headers={'Content-Type': 'text/plain'})) as get:
        check(sc._fetch_public('https://reader.example/x') ==
              (b'Public text', 'text/plain', 'https://reader.example/x'), 'public fetch result')
        kw = get.call_args.kwargs
        check(kw['allow_redirects'] is False and kw['timeout'] == sc.TIMEOUT and kw['stream'] is True,
              'bounded manual request')
        check(set(kw['headers']) == {'User-Agent'} and not kw.get('cookies'), 'fresh tokenless cookieless request')


def scenario_public_export():
    docs = 'https://docs.google.com/document/d/doc/'
    rows = [
        (docs + 'edit', docs + 'export?format=txt', 'document.txt', True),
        (docs + 'edit?tab=t.sivzp1wnlbpb#heading=h.92o', docs + 'export?format=txt&tab=t.sivzp1wnlbpb', 'document.txt', True),
        (docs + 'edit?tab=t.0', docs + 'export?format=txt&tab=t.0', 'document.txt', True),
        (docs + 'edit?tab=bad value', docs + 'export?format=txt', 'document.txt', True),
        (docs + 'edit?tab=t.', docs + 'export?format=txt', 'document.txt', True),
        (docs + 'edit?tab=t.' + 'x' * 65, docs + 'export?format=txt', 'document.txt', True),
        ('https://docs.google.com/document/u/0/d/doc/edit?tab=t.abc', docs + 'export?format=txt&tab=t.abc', 'document.txt', True),
        ('https://docs.google.com/presentation/d/slides/edit?tab=t.abc', 'https://docs.google.com/presentation/d/slides/export/txt', 'slides.txt', True),
        ('https://docs.google.com/presentation/u/1/d/slides/edit?tab=t.abc', 'https://docs.google.com/presentation/d/slides/export/txt', 'slides.txt', True),
        ('https://docs.google.com/spreadsheets/d/sheet/edit?tab=t.abc', 'https://docs.google.com/spreadsheets/d/sheet/export?format=csv', 'sheet.csv', True),
        ('https://docs.google.com/spreadsheets/u/0/d/sheet/edit?tab=t.abc', 'https://docs.google.com/spreadsheets/d/sheet/export?format=csv', 'sheet.csv', True),
        ('https://drive.google.com/file/d/file/view?tab=t.abc', 'https://drive.google.com/uc?export=download&id=file', 'view', True),
        ('https://drive.google.com/file/u/0/d/file/view?tab=t.abc', 'https://drive.google.com/uc?export=download&id=file', 'view', True),
        ('https://drive.google.com/open?id=file&tab=t.abc', 'https://drive.google.com/uc?export=download&id=file', 'open', True),
        ('https://public.example/my%20standards.txt?tab=t.abc#heading', 'https://public.example/my%20standards.txt?tab=t.abc#heading', 'my standards.txt', False),
    ]
    for url, target, name, export in rows:
        check(sc.public_export(url) == (target, name, export), 'public export: ' + url)


def scenario_export_refused_normalization():
    check(sc.export_refused(b'ok', 'text/plain', 'https://accounts.google.com./login', False), 'trailing-dot sign-in host refused')
    check(sc.export_refused(b'ok', None, 'https://ACCOUNTS.GOOGLE.COM./login', False), 'sign-in host refused without MIME')
    check(not sc.export_refused(b'ok', None, 'https://public.example/file', True), 'missing MIME alone is not refusal')
    check(sc.export_refused(b'<html>Login</html>', None, 'https://docs.google.com/export', True), 'HTML refusal detected without MIME')


def scenario_read_link_mappings():
    mappings = [
        ('https://docs.google.com/document/d/doc/edit', 'https://docs.google.com/document/d/doc/export?format=txt'),
        ('https://docs.google.com/document/d/doc/edit?tab=t.abc#heading=h.92o', 'https://docs.google.com/document/d/doc/export?format=txt&tab=t.abc'),
        ('https://docs.google.com/document/u/0/d/doc/edit', 'https://docs.google.com/document/d/doc/export?format=txt'),
        ('https://docs.google.com/presentation/d/slides/edit', 'https://docs.google.com/presentation/d/slides/export/txt'),
        ('https://docs.google.com/presentation/u/1/d/slides/edit', 'https://docs.google.com/presentation/d/slides/export/txt'),
        ('https://docs.google.com/spreadsheets/d/sheet/edit', 'https://docs.google.com/spreadsheets/d/sheet/export?format=csv'),
        ('https://drive.google.com/file/d/file/view', 'https://drive.google.com/uc?export=download&id=file'),
        ('https://drive.google.com/file/u/0/d/file/view', 'https://drive.google.com/uc?export=download&id=file'),
        ('https://drive.google.com/open?id=file', 'https://drive.google.com/uc?export=download&id=file')]
    for url, target in mappings:
        with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
             mock.patch.object(sc.requests, 'get', return_value=_response(
                 content=b'Subject facts', headers={'Content-Type': 'text/plain'})) as get:
            check(sc.read_link(BASE, 'token', 42, url) == ('Subject facts', 13, None), 'Google text extraction')
            check(get.call_args.args[0] == target and 'Authorization' not in get.call_args.kwargs['headers'],
                  'Google mapping without Canvas token')
    for response in [_response(status=302, headers={'Location': 'https://accounts.google.com/login'}),
                     _response(content=b'<html>Sign in</html>', headers={'Content-Type': 'text/html'}),
                     _response(status=401), _response(status=403)]:
        with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
             mock.patch.object(sc.requests, 'get', return_value=response):
            check(sc.read_link(BASE, 'token', 42, mappings[0][0]) == ('', None, 'sign-in'),
                  'Google sign-in never becomes study text')
    with mock.patch.object(sc.requests, 'get') as get:
        for host in ['youtube.com', 'www.youtube.com', 'youtu.be', 'player.vimeo.com', 'edpuzzle.com', 'loom.com']:
            check(sc.read_link(BASE, 'token', 42, f'https://{host}/watch') == ('', None, 'video'), 'video reason')
        for path in ['/courses/42/external_tools/1', '/courses/42/lti/launch']:
            check(sc.read_link(BASE, 'token', 42, BASE + path) == ('', None, 'tool'), 'LTI reason')
        for path in ['/courses/99/pages/other', '/login', '/courses/42/grades']:
            check(sc.read_link(BASE, 'token', 42, BASE + path) == ('', None, 'unsupported'), 'Canvas path restricted')
        check(not get.called, 'video, tools and unsupported Canvas paths never fetched')
    for path, payload, endpoint in [('/courses/42/pages/cells', {'body': '<p>Facts</p>'}, '/pages/cells'),
                                    ('/courses/42/assignments/5', {'description': '<p>Facts</p>'}, '/assignments/5'),
                                    ('/courses/42/discussion_topics/6', {'message': '<p>Facts</p>'}, '/discussion_topics/6')]:
        with mock.patch.object(sc.requests, 'get', return_value=_response(payload)) as get:
            check(sc.read_link(BASE, 'token', 42, BASE + path)[0] == 'Facts', 'Canvas content via API')
            check(get.call_args.args[0] == BASE + '/api/v1/courses/42' + endpoint and
                  get.call_args.kwargs['headers']['Authorization'] == 'Bearer token', 'Canvas API token')
    with mock.patch.object(sc.requests, 'get', side_effect=requests.Timeout):
        check(sc.read_link(BASE, 'token', 42, BASE + '/files/5') == ('', None, 'failed'), 'remote failure contained')


def scenario_link_feed_host_normalization():
    base = 'https://School.Instructure.com'
    for origin, link_host in [(base, 'school.instructure.com'),
                              (base, 'school.instructure.com:443'),
                              (base + ':443', 'school.instructure.com')]:
        with mock.patch.object(sc.requests, 'get', return_value=_response({
                'size': 5, 'content-type': 'text/plain', 'display_name': 'notes.txt',
                'url': 'https://reader.example/signed'})) as get, \
             mock.patch.object(sc, '_fetch_public', return_value=(
                 b'Facts', 'text/plain', 'https://reader.example/signed')) as public:
            check(sc.read_link(origin, 'token', 42, f'https://{link_host}/courses/42/files/105/download') ==
                  ('Facts', 5, None), 'mixed-case feed host and effective port use Canvas API')
            check(get.call_args.args[0] == origin + '/api/v1/files/105' and
                  get.call_args.kwargs['headers']['Authorization'] == 'Bearer token',
                  'API keeps original base and token')
            check(sc.read_link(origin, 'token', 42, f'https://{link_host}/courses/42/external_tools/1') ==
                  ('', None, 'tool'), 'mixed-case feed host recognizes Canvas tools')
            check(get.call_count == 1 and public.call_count == 1, 'tool link never fetched')
    with mock.patch.object(sc, '_fetch_public', return_value='blocked') as public:
        sc.read_link(base, 'token', 42, 'https://school.instructure.com:444/files/105')
        check(public.called, 'different effective port is not the Canvas origin')


def scenario_link_rows_and_lifecycle():
    _reset()
    modules = [dict(id=10, name='Links', position=2, items=[
        _item(1, 'Page', page_url='cells', content_details={'unlock_at': '2026-11-02T00:00:00Z'}),
        _item(2, 'Discussion', content_id=103),
        _item(3, 'ExternalUrl', external_url='https://reader.example/reading.txt')])]
    page_html = '<p>Plan</p><a href="/courses/42/files/105/download">Handout</a>' \
                '<a href="https://docs.google.com/presentation/d/slides/edit">Slides</a>'
    calls = []
    def server(url, **kw):
        calls.append((url, kw))
        if url.endswith('/modules'):
            return _response(modules)
        if url.endswith('/pages/cells'):
            return _response({'body': page_html})
        if url.endswith('/discussion_topics/103'):
            return _response({'message': '<p>Discuss</p>', 'attachments': [
                {'url': 'https://reader.example/attachment.txt', 'display_name': 'Attachment'}]})
        if url.endswith('/files/105'):
            return _response({'size': 7, 'content-type': 'text/plain', 'display_name': 'a.txt',
                              'url': BASE + '/signed/file'})
        if url == BASE + '/signed/file':
            return _response(content=b'Handout')
        if url.startswith('https://docs.google.com/') or url.startswith('https://reader.example/'):
            return _response(content=b'Linked facts', headers={'Content-Type': 'text/plain'})
        raise AssertionError(f'unexpected URL {url}')
    with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses), \
         mock.patch.object(sc.requests, 'get', side_effect=server):
        result = sc.read_course(FEED, 42, now=NOW)
    rows = _materials()
    links = [r for r in rows.values() if r['type'] == 'Link']
    check(result['changed_materials'] == 7 and len(links) == 4, 'page, discussion attachment and external link rows')
    page_links = [r for r in links if r['meta']['parent'] == '1']
    check({r['text'] for r in page_links} == {'Handout', 'Linked facts'} and
          all(r['position'] == 1 and r['meta']['unlock_at'] == '2026-11-02T00:00:00Z' for r in page_links),
          'child rows inherit position and unlock and contain linked text')
    check(all(r['meta']['read_at'] == NOW.isoformat() and r['meta']['gone'] is False and
              r['meta']['unread_reason'] is None for r in links), 'link metadata')
    check(any('/api/v1/files/105' in url and kw['headers']['Authorization'] ==
              'Bearer ' + FEED['canvas_token'] for url, kw in calls), 'linked Canvas file uses API token')
    check(all('Authorization' not in kw['headers'] for url, kw in calls if 'google.com' in url), 'Google never gets token')

    modules[0]['items'][0]['position'] = 9
    modules[0]['items'][0]['content_details']['unlock_at'] = '2026-11-03T00:00:00Z'
    with mock.patch.object(sc.requests, 'get', side_effect=server), \
         mock.patch.object(sc, 'read_link') as read:
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=6))
        check(not read.called, 'fresh children retained without rereading parent')
    check(all(not _materials()[r['canvas_item_id']]['meta']['gone'] and
              _materials()[r['canvas_item_id']]['position'] == 9 for r in page_links), 'retained links update inherited fields')
    with mock.patch.object(sc.requests, 'get', side_effect=server), \
         mock.patch.object(sc, 'read_link', return_value=('Weekly text', 11, None)) as read:
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=7))
        check(read.call_count == 4, 'seven-day links reread without parent read')
    check(all(_materials()[r['canvas_item_id']]['text'] == 'Weekly text' for r in links), 'weekly text stored')
    page_html = '<p>Plan changed; handout removed</p><a href="https://docs.google.com/presentation/d/slides/edit">Slides</a>'
    modules[0]['items'][0]['updated_at'] = 'changed'
    with mock.patch.object(sc.requests, 'get', side_effect=server), \
         mock.patch.object(sc, 'read_link', return_value=('Updated slides', 14, None)) as read:
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=8))
        check(read.call_count == 1, 'parent reread refreshes its remaining links')
    check(next(r for r in _materials().values() if r['title'] == 'Handout')['meta']['gone'], 'removed link marked gone')


def scenario_link_transient_failure_preserves_text():
    for failure in ('503', 'timeout', 'raised'):
        _reset()
        item = _item(1, 'ExternalUrl', external_url='https://reader.example/notes.txt')
        modules = [dict(id=10, name='Links', position=2, items=[item])]
        with mock.patch.object(sc.requests, 'get', return_value=_response(modules)), \
             mock.patch.object(sc, 'read_link', return_value=('Good facts', 10, None)):
            sc.read_course(FEED, 42, now=NOW)
        child = next(r for r in _materials().values() if r['type'] == 'Link')
        ss.update_material(child['id'], {'chunk_hash': 'cached-chunks', 'chunk_at': 123,
                           'meta': dict(child['meta'], kept_cards=2)})
        child = _materials()[child['canvas_item_id']]
        item.update(position=9, completion_requirement={'completed': True}, content_details={
            'unlock_at': '2026-12-08T00:00:00Z', 'due_at': '2026-12-09T00:00:00Z'})
        modules[0]['position'] = 4
        modules[0]['items'].append(_item(2, 'SubHeader', content_details={
            'unlock_at': '2026-12-09T00:00:00Z'}))
        # Seed the extra parent so the failed recheck itself has no text changes.
        unit = ss.find_canvas_unit(FEED['member_id'], 42, 10)
        ss.upsert_canvas_material(unit['id'], FEED['member_id'], '2', type='SubHeader',
                                  title='SubHeader title', position=2, text='', canvas_updated=None, readable=False)
        def server(url, **kw):
            if url.endswith('/modules'):
                return _response(modules)
            if failure == 'timeout':
                raise requests.Timeout('temporary timeout')
            return _response(status=503)
        reader = (mock.patch.object(sc, 'read_link', side_effect=RuntimeError('temporary failure'))
                  if failure == 'raised' else mock.patch.object(sc, 'read_link', wraps=sc.read_link))
        with mock.patch.object(sc.requests, 'get', side_effect=server), reader as read:
            result = sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=7))
            check(read.call_count == 1, 'stale link rechecked')
        saved = _materials()[child['canvas_item_id']]
        check(result['changed_materials'] == 0 and saved['text'] == child['text'] and saved['readable'],
              'transient recheck keeps readable text without reporting changed')
        check(all(saved['meta'].get(key) == child['meta'].get(key)
                  for key in ('size', 'unread_reason', 'read_at', 'kept_cards')) and
              saved['chunk_hash'] == 'cached-chunks' and saved['chunk_at'] == 123,
              'transient recheck retains timestamp, read metadata and digest bookkeeping')
        check(saved['position'] == 9 and all(saved['meta'][key] == value for key, value in {
            'unlock_at': '2026-12-08T00:00:00Z', 'due_at': '2026-12-09T00:00:00Z',
            'completed': True, 'module_position': 4, 'drip': True, 'gone': False}.items()),
            'transient failure still refreshes inherited parent fields')
        with mock.patch.object(sc.requests, 'get', return_value=_response(modules)), \
             mock.patch.object(sc, 'read_link', return_value=('Recovered facts', 15, None)) as read:
            sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=7, minutes=1))
            check(read.call_count == 1, 'failed stale read retried on next course read')
        check(_materials()[child['canvas_item_id']]['text'] == 'Recovered facts', 'retry stores recovered text')
        for reason in ('sign-in', 'too large', 'blocked', 'unsupported', 'video', 'tool'):
            with mock.patch.object(sc, 'read_link', return_value=('', None, reason)):
                saved, changed = sc._save_link(BASE, 'token', 42, unit, FEED['member_id'], '1',
                    item['external_url'], child['title'], 9, saved['meta'], child, True, NOW)
            check(changed and not saved['readable'] and saved['text'] == '' and
                  saved['meta']['unread_reason'] == reason, 'non-transient refusal replaces good text')
            ss.update_material(child['id'], {'text': child['text'], 'readable': True, 'meta': child['meta']})


def scenario_external_url_change_without_timestamp():
    _reset()
    item = _item(1, 'ExternalUrl', external_url='https://reader.example/old.txt')
    item.pop('updated_at')
    modules = [dict(id=10, name='Links', items=[item])]
    with mock.patch.object(sc.requests, 'get', return_value=_response(modules)), \
         mock.patch.object(sc, 'read_link', return_value=('Old facts', 9, None)):
        sc.read_course(FEED, 42, now=NOW)
    old = next(r for r in _materials().values() if r['type'] == 'Link')
    item['external_url'] = 'https://reader.example/new.txt'
    with mock.patch.object(sc.requests, 'get', return_value=_response(modules)), \
         mock.patch.object(sc, 'read_link', return_value=('New facts', 9, None)) as read:
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=1))
        check(read.call_count == 1 and read.call_args.args[-1] == item['external_url'],
              'URL-only edit reads the new destination immediately')
    rows = _materials()
    check(rows['1']['meta']['external_url'] == item['external_url'], 'external URL stored on parent')
    check(rows[old['canvas_item_id']]['meta']['gone'], 'old destination marked gone')
    check(any(r['type'] == 'Link' and r['text'] == 'New facts' and not r['meta']['gone']
              for r in rows.values()), 'new destination stored as an active link')


def scenario_malformed_link_metadata_refresh():
    _reset()
    item = _item(1, 'Page', page_url='notes')
    modules = [dict(id=10, name='Links', items=[item])]
    with mock.patch.object(sc.requests, 'get', side_effect=[_response(modules), _response({
            'body': '<p>Plan</p><a href="https://reader.example/notes.txt">Notes</a>'})]), \
         mock.patch.object(sc, 'read_link', return_value=('Good facts', 10, None)):
        sc.read_course(FEED, 42, now=NOW)
    unit = ss.find_canvas_unit(FEED['member_id'], 42, 10)
    for index, bad_url in enumerate((None, ['invalid'])):
        meta = {'parent': '1', 'gone': False}
        if bad_url is not None:
            meta['url'] = bad_url
        ss.upsert_canvas_material(unit['id'], FEED['member_id'], f'1#bad-{index}',
            type='Link', title='Malformed link', position=1, text='', canvas_updated=None, readable=False, meta=meta)
    item.update(position=8, completion_requirement={'completed': True})
    with mock.patch.object(sc.requests, 'get', return_value=_response(modules)) as get, \
         mock.patch.object(sc, 'read_link') as read:
        result = sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=1))
        check(get.call_count == 1 and not read.called, 'unchanged parent and valid fresh link reused')
    rows = _materials()
    check(result['status'] == 'ok: 1 units' and rows['1']['position'] == 8 and
          rows['1']['meta']['completed'] is True, 'malformed link cannot abort parent refresh')
    check(all(r['position'] == 8 and r['meta']['completed'] is True for r in rows.values()
              if r['type'] == 'Link' and not r['meta']['gone']), 'valid child metadata still refreshed')


def scenario_link_caps_and_failure_isolation():
    _reset()
    modules = [dict(id=10, name='Many links', items=[_item(i, 'Page', page_url=f'page-{i}') for i in range(1, 6)])]
    def server(url, **kw):
        if url.endswith('/modules'):
            return _response(modules)
        page = url.rsplit('-', 1)[-1]
        return _response({'body': '<p>Parent text</p>' + ''.join(
            f'<a href="https://reader.example/{page}/{j}">Link {j}</a>' for j in range(35))})
    def read(base, token, course, url):
        if url.endswith('/1/0'):
            raise RuntimeError('unexpected link reader failure')
        return 'Facts', 5, None
    with mock.patch.object(sc.requests, 'get', side_effect=server), mock.patch.object(sc, 'read_link', side_effect=read) as get:
        result = sc.read_course(FEED, 42, now=NOW)
    rows = _materials()
    check(result['status'] == 'ok: 1 units' and len(rows) == 105 and get.call_count == 100, '100 per unit, 30 per parent')
    check(all(rows[str(i)]['readable'] for i in range(1, 6)), 'link failure cannot fail parent or following items')
    unread = [r for r in rows.values() if r['type'] == 'Link' and not r['readable']]
    check(len(unread) == 1 and unread[0]['meta']['unread_reason'] == 'failed', 'raised link read stored unreadable')


def scenario_link_content_and_refresh_regressions():
    # Downloads use MIME or the final filename; linked pages never recurse.
    with mock.patch.object(sc, '_fetch_public', return_value=(
            b'<p>Subject &amp; facts</p><script>ignore</script>', 'text/html', 'https://reader.example/page')):
        check(sc.read_link(BASE, 'token', 42, 'https://reader.example/page')[0] == 'Subject & facts', 'public HTML text')
    with mock.patch.object(sc, '_fetch_public', return_value=(b'Notes', 'application/octet-stream', 'https://reader.example/notes.txt')):
        check(sc.read_link(BASE, 'token', 42, 'https://reader.example/download')[0] == 'Notes', 'redirect filename extraction')
    with mock.patch.object(sc, '_fetch_public', return_value=(_pdf(), 'application/pdf', 'https://drive.google.com/uc?id=demo')):
        check('CanvasWord' in sc.read_link(BASE, 'token', 42, 'https://drive.google.com/file/d/demo/view')[0], 'Drive PDF MIME extraction')
    with mock.patch.object(sc.requests, 'get', return_value=_response({'body':
            '<p>Linked page</p><a href="https://reader.example/next">Next</a>'})) as get:
        check(sc.read_link(BASE, 'token', 42, BASE + '/courses/42/pages/linked')[0].startswith('Linked page'), 'linked Canvas page read')
        check(get.call_count == 1, 'linked Canvas page does not follow its own links')
    for reason in ['blocked', 'sign-in', 'failed', 'too large']:
        with mock.patch.object(sc.requests, 'get', return_value=_response({'url': 'https://reader.example/file'})), \
             mock.patch.object(sc, '_fetch_public', return_value=reason):
            check(sc.read_link(BASE, 'token', 42, BASE + '/files/9') == ('', None, reason), 'signed file reason retained')
    with mock.patch.object(sc.requests, 'get', side_effect=requests.Timeout):
        text, _, links = sc._item_text(BASE, 'token', 42, _item(1, 'Discussion', content_id=103),
            {'description': '<p>Inline</p><a href="/files/1">File</a>'})
        check(text.startswith('Inline') and links == [(BASE + '/files/1', 'File')], 'attachment lookup failure preserves inline description')

    _reset()
    modules = [dict(id=10, name='Existing unit', items=[_item(1, 'Page', page_url='old')])]
    with mock.patch.object(sc.requests, 'get', side_effect=[_response(modules),
            _response({'body': '<a href="https://reader.example/notes.txt">Notes</a>'})]), \
         mock.patch.object(sc, 'read_link', return_value=('Facts', 5, None)):
        sc.read_course(FEED, 42, now=NOW)
    rows = _materials()
    child = next(r for r in rows.values() if r['type'] == 'Link')
    modules[0]['items'][0]['updated_at'] = 'changed'
    with mock.patch.object(sc.requests, 'get', side_effect=[_response(modules), requests.Timeout]):
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=1))
    check(_materials()[child['canvas_item_id']] == child, 'failed parent does not mark its children gone')
    # A pre-feature parent is read once even if Canvas timestamps have not changed.
    meta = dict(rows['1']['meta'])
    meta.pop('links_read')
    ss.update_material(rows['1']['id'], {'meta': meta})
    modules[0]['items'][0]['updated_at'] = STAMP
    with mock.patch.object(sc.requests, 'get', side_effect=[_response(modules), _response({'body': '<p>Existing notes</p>'})]) as get:
        sc.read_course(FEED, 42, now=NOW + dt.timedelta(days=2))
        check(get.call_count == 2, 'existing unchanged material upgraded once for link discovery')
    check(_materials()[child['canvas_item_id']]['meta']['gone'], 'upgrade reread applies removed link detection')


SCENARIOS = [scenario_collect_links, scenario_public_fetch_guards, scenario_public_export,
             scenario_export_refused_normalization, scenario_read_link_mappings,
             scenario_link_feed_host_normalization, scenario_link_transient_failure_preserves_text,
             scenario_external_url_change_without_timestamp, scenario_malformed_link_metadata_refresh,
             scenario_link_rows_and_lifecycle, scenario_link_caps_and_failure_isolation,
             scenario_link_content_and_refresh_regressions,
             scenario_text_extraction, scenario_read_course_and_change_detection,
             scenario_pdf_limits_and_cleanup,
             scenario_size_changes_and_item_failures, scenario_host_guard_and_paging_bounds,
             scenario_course_errors, scenario_current_courses, scenario_refresh_feed_and_all,
             scenario_sync_hook, scenario_api_url_regressions, scenario_position_regressions,
             scenario_malformed_listing_regressions, scenario_change_token_and_listing_size_regressions,
             scenario_omitted_items_regression, scenario_refresh_failure_retry_regression,
             scenario_streamed_download_regression, scenario_null_description_and_missing_ids_regressions,
             scenario_empty_unlock_and_extension_regressions]


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            with mock.patch.object(sc, '_resolve_addresses', side_effect=_public_addresses):
                fn()
            print(f'PASS  {fn.__name__}')
        except Exception:
            failed += 1
            print(f'FAIL  {fn.__name__}')
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
