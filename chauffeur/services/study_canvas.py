"""Read-only Canvas modules and bounded material text for study aids.

API requests carry a token only within the feed's own HTTPS API. Signed file
downloads use a separate request without that token, including on the same host.
All persistence goes through study_store; a failed item leaves its old row intact.
"""
from contextlib import closing
import datetime as dt
import io
import re
from urllib.parse import quote, unquote, urlsplit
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
        extension = name.rsplit('.', 1)[-1].lower() if name and '.' in name else ''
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


def _is_safe_api_url(base, url) -> bool:
    """Check raw and decoded URLs before a parser or proxy can normalize them."""
    try:
        for value in (base, url):
            if not isinstance(value, str) or not value:
                return False
            while True:
                if ('\\' in value or any(char.isspace() or ord(char) < 32
                                         or 127 <= ord(char) <= 159 for char in value)):
                    return False
                parsed = urlsplit(value)
                if parsed.scheme != 'https' or not parsed.netloc or parsed.username is not None:
                    return False
                decoded = unquote(value)
                if decoded == value:
                    break
                value = decoded
        origin, target = urlsplit(base), urlsplit(url)
        if target.netloc != origin.netloc:
            return False
        path = target.path
        while (decoded := unquote(path)) != path:
            path = decoded
        return path.startswith('/api/v1/') and not any(
            part in ('.', '..') for part in re.split(r'[/\\]', path))
    except ValueError:
        return False


def _api_get(base, token, url, params=None):
    """Refuse token-bearing requests outside this HTTPS host's API, redirects too."""
    if not _is_safe_api_url(base, url):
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
    size = details.get('size') if details.get('size') is not None else item.get('size')
    if kind == 'Page':
        if not isinstance(item.get('page_url'), str) or not item['page_url'].strip():
            return '', size
        slug = quote(item['page_url'], safe='')
        data = _api_get(base, token, f'{root}/courses/{course}/pages/{slug}').json()
        return html_text(data.get('body')), size
    if kind in ('Assignment', 'Discussion', 'Quiz', 'File') and item.get('content_id') in (None, ''):
        return '', size
    content_id = quote(str(item.get('content_id')), safe='')
    if kind in ('Assignment', 'Discussion', 'Quiz'):
        if isinstance(details.get('description'), str) and details['description'].strip():
            return html_text(details['description']), size
        endpoint = {'Assignment': 'assignments', 'Discussion': 'discussion_topics', 'Quiz': 'quizzes'}[kind]
        data = _api_get(base, token, f'{root}/courses/{course}/{endpoint}/{content_id}').json()
        return html_text(data.get('description') or (data.get('message') if kind == 'Discussion' else '')), size
    if kind == 'File':
        data = _api_get(base, token, f'{root}/files/{content_id}').json()
        size = data.get('size', size)
        if size is not None and size > MAX_FILE_BYTES:
            return '', size
        with requests.get(data['url'], headers={}, timeout=TIMEOUT,
                          allow_redirects=True, stream=True) as response:
            response.raise_for_status()
            length = response.headers.get('Content-Length')
            try:
                length = int(length) if length is not None else None
            except ValueError:
                length = None
            if length is not None and length > MAX_FILE_BYTES:
                return '', size
            content = bytearray()
            for chunk in response.iter_content(65536):
                if len(content) + len(chunk) > MAX_FILE_BYTES:
                    return '', size
                content.extend(chunk)
            return extract_text(bytes(content), data.get('content-type'), data.get('display_name')) or '', size
    return '', size


def _position(value, fallback):
    return value if isinstance(value, int) and not isinstance(value, bool) else fallback


def _unlock_at(details, module):
    for value in (details.get('unlock_at'), module.get('unlock_at')):
        if isinstance(value, str) and value.strip():
            return value
    return None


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
            try:
                payload = response.json()
            except ValueError:
                result['status'] = 'error: unexpected Canvas reply'
                return result
            if not isinstance(payload, list):
                result['status'] = 'error: unexpected Canvas reply'
                return result
            modules.extend(payload)
            next_url = response.links.get('next', {}).get('url')
            if not _is_safe_api_url(base, next_url):
                break
            url, params = next_url, None

        for module_index, module in enumerate(modules, 1):
            try:
                if (not isinstance(module, dict) or module.get('id') in (None, '')
                        or not isinstance(module.get('name'), str) or not module['name'].strip()):
                    continue
                unit = study_store.find_canvas_unit(member, course_id, module['id'])
                position = _position(module.get('position'), module_index)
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
                items = module.get('items')
                if not isinstance(items, list):
                    continue
                existing = {str(row['canvas_item_id']): row for row in study_store.list_materials(unit['id'])
                            if row.get('source') == 'canvas'}
                unlocks = set()
                for item in items:
                    if isinstance(item, dict):
                        details = item.get('content_details')
                        if details is None or isinstance(details, dict):
                            unlocks.add(_unlock_at(details or {}, module))
                drip = len(unlocks - {None}) >= 2
                seen = set()
                for item_index, item in enumerate(items, 1):
                    try:
                        if not isinstance(item, dict) or item.get('id') in (None, ''):
                            continue
                        # Failed reads remain seen, retaining the old row and its gone signal.
                        item_id = str(item['id'])
                        seen.add(item_id)
                        details = item.get('content_details')
                        if details is None:
                            details = {}
                        if not isinstance(details, dict):
                            continue
                        old = existing.get(item_id)
                        old_meta = (old or {}).get('meta') or {}
                        listing_size = details.get('size')
                        if listing_size is None:
                            listing_size = item.get('size')
                        updated = f"{item.get('updated_at') or ''}|{details.get('updated_at') or ''}"
                        reread = (old is None or old_meta.get('updated_at') != updated
                                  or (listing_size is not None and old_meta.get('listing_size') != listing_size))
                        if reread:
                            text, size = _item_text(base, token, course_id, item, details)
                            title = item['title'][:200]
                            readable = bool(text)
                        else:
                            text, title, readable = old['text'], old['title'], old['readable']
                            size = old_meta.get('size')
                        completed = (item.get('completion_requirement') or {}).get('completed')
                        meta = {'content_id': item.get('content_id'),
                                'unlock_at': _unlock_at(details, module),
                                'due_at': details.get('due_at'),
                                'completed': completed if isinstance(completed, bool) else None,
                                'size': size, 'updated_at': updated,
                                'listing_size': listing_size if listing_size is not None else old_meta.get('listing_size'),
                                'module_position': position, 'drip': drip, 'gone': False}
                        _, changed = study_store.upsert_canvas_material(
                            unit['id'], member, item_id, type=item['type'], title=title,
                            position=_position(item.get('position'), item_index), text=text,
                            canvas_updated=item.get('updated_at') or details.get('updated_at'),
                            readable=readable, meta=meta)
                        result['changed_materials'] += int(changed)
                    except Exception:
                        continue
                for item_id, old in existing.items():
                    if item_id not in seen:
                        study_store.update_material(old['id'], {'meta': dict(old.get('meta') or {}, gone=True)})
            except Exception:
                continue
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
        if course_result['status'].startswith(('ok:', 'error: Canvas refused the token')):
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
