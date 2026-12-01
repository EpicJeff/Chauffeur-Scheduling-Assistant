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


def _response(data=None, *, links=None, status=200, content=b''):
    response = mock.Mock(status_code=status, links=links or {}, content=content)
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
    check(download == [{'headers': {}, 'timeout': sc.TIMEOUT, 'allow_redirects': True}], 'same-host signed download has no token')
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


SCENARIOS = [scenario_text_extraction, scenario_read_course_and_change_detection,
             scenario_pdf_limits_and_cleanup,
             scenario_size_changes_and_item_failures, scenario_host_guard_and_paging_bounds,
             scenario_course_errors, scenario_current_courses, scenario_refresh_feed_and_all,
             scenario_sync_hook]


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            fn()
            print(f'PASS  {fn.__name__}')
        except Exception:
            failed += 1
            print(f'FAIL  {fn.__name__}')
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
