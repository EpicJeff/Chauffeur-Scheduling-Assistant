"""Read-only Canvas modules and bounded material text for study aids.

API requests carry a token only within the feed's own HTTPS API. Signed file
downloads use a separate request without that token, including on the same host.
All persistence goes through study_store; a failed item leaves its old row intact.
"""
from contextlib import closing
import datetime as dt
import io
import re
from urllib.parse import quote, unquote, urlparse
import xml.etree.ElementTree as ET
import zipfile

import requests

from services import canvas_courses, storage, study_store, web


REFRESH_EVERY = dt.timedelta(hours=20)
TIMEOUT = 15
MAX_PAGES = 10
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_PDF_PAGES = 40
MAX_TEXT_CHARS = 100_000


def extract_text(content: bytes, mime: str, name: str) -> str | None:
    """Extract the supported document formats, preferring MIME over extension."""
    mime = (mime or '').split(';', 1)[0].strip().lower()
    types = {
        'application/pdf': 'pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'pptx',
        'text/plain': 'text', 'text/markdown': 'text', 'text/x-markdown': 'text',
        'text/csv': 'text', 'application/csv': 'text',
    }
    kind = types.get(mime)
    if kind is None:
        extension = (name or '').rsplit('.', 1)[-1].lower()
        kind = {'pdf': 'pdf', 'docx': 'docx', 'pptx': 'pptx',
                'txt': 'text', 'md': 'text', 'markdown': 'text', 'csv': 'text'}.get(extension)
    try:
        if kind == 'pdf':
            import pypdfium2 as pdfium
            pages = []
            with closing(pdfium.PdfDocument(content)) as document:
                for index in range(min(len(document), MAX_PDF_PAGES)):
                    with closing(document[index]) as page:
                        with closing(page.get_textpage()) as textpage:
                            pages.append(textpage.get_text_range())
            text = '\n\n'.join(pages)
        elif kind in ('docx', 'pptx'):
            namespace = ('http://schemas.openxmlformats.org/wordprocessingml/2006/main'
                         if kind == 'docx' else 'http://schemas.openxmlformats.org/drawingml/2006/main')
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if kind == 'docx':
                    names = ['word/document.xml']
                else:
                    names = sorted((name for name in archive.namelist()
                                    if re.fullmatch(r'ppt/slides/slide\d+\.xml', name)),
                                   key=lambda name: int(re.search(r'slide(\d+)\.xml', name)[1]))
                parts = []
                for entry in names:
                    root = ET.fromstring(archive.read(entry))
                    parts.append('\n'.join(''.join(run.text or '' for run in paragraph.iter(f'{{{namespace}}}t'))
                                           for paragraph in root.iter(f'{{{namespace}}}p')))
                text = '\n\n'.join(parts)
        elif kind == 'text':
            text = content.decode('utf-8', errors='replace')
        else:
            return None
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        return re.sub(r'\n(?:[ \t]*\n){2,}', '\n\n', text).strip()[:MAX_TEXT_CHARS] or None
    except Exception:
        return None


def html_text(html) -> str:
    return web.html_to_text(html or '')[:MAX_TEXT_CHARS]


def current_courses(member_id, today=None) -> list[int]:
    today = today or dt.date.today()
    if isinstance(today, dt.datetime):
        today = today.date()
    cutoff = today - dt.timedelta(days=21)
    courses = set()
    for task in storage.get_kid_tasks(member_id, include_done=True):
        match = re.fullmatch(r'course_(\d+)', task.get('course_key') or '')
        if not match:
            continue
        recent = False
        try:
            due = dt.date.fromisoformat(task.get('due_date') or '')
            recent = cutoff <= due <= today
        except (ValueError, TypeError):
            pass
        if task.get('status') != 'done' or recent:
            courses.add(int(match[1]))
    return sorted(courses)


def _api_get(base, token, url, params=None):
    """Refuse token-bearing requests outside this HTTPS host's API, redirects too."""
    origin, target = urlparse(base), urlparse(url)
    path = unquote(target.path)
    if (target.scheme != 'https' or target.netloc != origin.netloc
            or target.username is not None or not url.startswith(f'{base}/api/v1/')
            or not path.startswith('/api/v1/') or any(part in ('.', '..') for part in path.split('/'))):
        raise ValueError('Canvas token may only be sent to the feed host API')
    response = requests.get(url, params=params,
                            headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'},
                            timeout=TIMEOUT, allow_redirects=False)
    response.raise_for_status()
    if 300 <= response.status_code < 400:
        raise requests.HTTPError(response=response)
    return response


def _item_text(base, token, course_id, item, details):
    """Return (text, file size), raising before a failed read can replace a row."""
    kind = item['type']
    root = f'{base}/api/v1'
    course = quote(str(course_id), safe='')
    content_id = quote(str(item.get('content_id')), safe='')
    size = details.get('size', item.get('size'))
    if kind == 'Page':
        slug = quote(str(item['page_url']), safe='')
        data = _api_get(base, token, f'{root}/courses/{course}/pages/{slug}').json()
        return html_text(data.get('body')), size
    if kind in ('Assignment', 'Discussion', 'Quiz'):
        if 'description' in details:
            return html_text(details['description']), size
        endpoint = {'Assignment': 'assignments', 'Discussion': 'discussion_topics', 'Quiz': 'quizzes'}[kind]
        data = _api_get(base, token, f'{root}/courses/{course}/{endpoint}/{content_id}').json()
        return html_text(data.get('description') or (data.get('message') if kind == 'Discussion' else '')), size
    if kind == 'File':
        data = _api_get(base, token, f'{root}/files/{content_id}').json()
        size = data.get('size', size)
        if size is not None and size > MAX_FILE_BYTES:
            return '', size
        response = requests.get(data['url'], headers={}, timeout=TIMEOUT, allow_redirects=True)
        response.raise_for_status()
        if len(response.content) > MAX_FILE_BYTES:
            return '', size
        return extract_text(response.content, data.get('content-type'), data.get('display_name')) or '', size
    return '', size


def read_course(feed, course_id, now=None) -> dict:
    """Read visible modules, retaining gone material and isolating item failures."""
    result = {'units': 0, 'changed_materials': 0, 'status': ''}
    try:
        now = now or dt.datetime.now().astimezone()
        token = (feed.get('canvas_token') or '').strip()
        if not token:
            result['status'] = 'no token'
            return result
        base = canvas_courses.canvas_base(feed.get('url'))
        if not base:
            result['status'] = 'error: the feed is not an https Canvas address'
            return result
        member = feed['member_id']
        url = f'{base}/api/v1/courses/{quote(str(course_id), safe="")}/modules'
        params = {'include[]': ['items', 'content_details'], 'per_page': 50}
        modules = []
        for _ in range(MAX_PAGES):
            response = _api_get(base, token, url, params=params)
            modules.extend(response.json())
            next_url = response.links.get('next', {}).get('url')
            if not next_url or urlparse(next_url).netloc != urlparse(base).netloc:
                break
            url, params = next_url, None

        for module in modules:
            unit = study_store.find_canvas_unit(member, course_id, module['id'])
            position = module.get('position', 0)
            if unit is None:
                unit = study_store.create_unit(member, f'course_{course_id}', module['name'],
                                               canvas_course_id=course_id, canvas_module_id=module['id'],
                                               position=position)
            fields = {'last_read': now.isoformat()}
            if unit['name'] != module['name']:
                fields['name'] = module['name']
            if unit['position'] != position:
                fields['position'] = position
            study_store.update_unit(unit['id'], fields)
            result['units'] += 1
            existing = {str(row['canvas_item_id']): row for row in study_store.list_materials(unit['id'])
                        if row.get('source') == 'canvas'}
            items = module.get('items') or []
            unlocks = {(item.get('content_details') or {}).get('unlock_at') or module.get('unlock_at')
                       for item in items}
            drip = len(unlocks - {None}) >= 2
            seen = set()
            for item in items:
                # Include failed items in seen so a temporary read failure never marks them gone.
                item_id = str(item.get('id'))
                seen.add(item_id)
                try:
                    details = item.get('content_details') or {}
                    old = existing.get(item_id)
                    old_meta = (old or {}).get('meta') or {}
                    size = details.get('size', item.get('size', old_meta.get('size')))
                    updated = item.get('updated_at') or details.get('updated_at')
                    reread = old is None or old.get('canvas_updated') != updated or old_meta.get('size') != size
                    if reread:
                        text, size = _item_text(base, token, course_id, item, details)
                        title = item['title'][:200]
                        readable = bool(text)
                    else:
                        text, title, readable = old['text'], old['title'], old['readable']
                    completed = (item.get('completion_requirement') or {}).get('completed')
                    meta = {'content_id': item.get('content_id'),
                            'unlock_at': details.get('unlock_at') or module.get('unlock_at'),
                            'due_at': details.get('due_at'),
                            'completed': completed if isinstance(completed, bool) else None,
                            'size': size, 'module_position': position, 'drip': drip, 'gone': False}
                    _, changed = study_store.upsert_canvas_material(
                        unit['id'], member, item_id, type=item['type'], title=title,
                        position=item['position'], text=text, canvas_updated=updated,
                        readable=readable, meta=meta)
                    result['changed_materials'] += int(changed)
                except Exception:
                    continue
            for item_id, old in existing.items():
                if item_id not in seen:
                    study_store.update_material(old['id'], {'meta': dict(old.get('meta') or {}, gone=True)})
        result['status'] = f"ok: {result['units']} units"
    except requests.HTTPError as exc:
        code = getattr(exc.response, 'status_code', None)
        result['status'] = ('error: Canvas refused the token — make a new one' if code in (401, 403)
                            else f'error: Canvas answered {code}')
    except Exception as exc:
        result['status'] = f'error: could not reach Canvas ({type(exc).__name__})'
    return result


def refresh_feed(feed, now=None, force=False) -> dict:
    result = {'courses': 0, 'units': 0, 'changed_materials': 0, 'statuses': {}}
    if feed.get('target_kind') != 'tasks' or not feed.get('canvas_token'):
        return result
    now = now or dt.datetime.now().astimezone()
    reads = dict(feed.get('study_read') or {})
    for course in current_courses(feed.get('member_id'), today=now.date()):
        key = str(course)
        if not force and reads.get(key):
            try:
                last = dt.datetime.fromisoformat(reads[key])
                if now.astimezone(dt.timezone.utc) - last.astimezone(dt.timezone.utc) < REFRESH_EVERY:
                    continue
            except (ValueError, TypeError):
                pass
        course_result = read_course(feed, course, now=now)
        result['courses'] += 1
        result['units'] += course_result['units']
        result['changed_materials'] += course_result['changed_materials']
        result['statuses'][key] = course_result['status']
        reads[key] = now.isoformat()
        storage.update_ics_feed(feed['id'], {'study_read': dict(reads)})
    return result


def refresh_all(now=None) -> dict:
    result = {'courses': 0, 'units': 0, 'changed_materials': 0, 'statuses': {}}
    try:
        feeds = storage.get_ics_feeds()
        for feed in feeds:
            if not feed.get('canvas_token') or feed.get('target_kind') != 'tasks':
                continue
            try:
                refreshed = refresh_feed(feed, now=now)
                for key in ('courses', 'units', 'changed_materials'):
                    result[key] += refreshed[key]
                result['statuses'][feed['id']] = refreshed['statuses']
            except Exception as exc:
                result['statuses'][feed['id']] = f'error: could not refresh feed ({type(exc).__name__})'
    except Exception:
        pass
    return result
