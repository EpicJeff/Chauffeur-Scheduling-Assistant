"""Read-only Canvas modules and bounded material text for study aids.

API requests carry a token only within the feed's own HTTPS API. Signed file
downloads use a separate request without that token, including on the same host.
All persistence goes through study_store; a failed item leaves its old row intact.
"""
from contextlib import closing
import datetime as dt
import hashlib
from html.parser import HTMLParser
import io
import ipaddress
import re
import socket
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlsplit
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
LINK_REFRESH_EVERY = dt.timedelta(days=7)
MAX_ITEM_LINKS = 30
MAX_UNIT_LINKS = 100


def extract_text(content: bytes, mime: str, name: str, *, max_chars=MAX_TEXT_CHARS) -> str | None:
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
        return re.sub(r'\n(?:[ \t]*\n){2,}', '\n\n', text).strip()[:max_chars] or None
    except Exception:
        return None


def html_text(html, *, max_chars=MAX_TEXT_CHARS) -> str:
    return web.html_to_text(html or '')[:max_chars]


def _link_url(href, base):
    if not isinstance(href, str) or not href.strip() or href.strip().startswith('#'):
        return None
    try:
        url = urldefrag(urljoin(base, href.strip()))[0]
        parsed = urlsplit(url)
        return url if parsed.scheme in ('http', 'https') and parsed.hostname else None
    except ValueError:
        return None


def _bounded_links(links, base):
    result, seen = [], set()
    for href, label in links:
        url = _link_url(href, base)
        if url and url not in seen:
            result.append((url, (label or '').strip()[:200]))
            seen.add(url)
            if len(result) >= MAX_ITEM_LINKS:
                break
    return result


def collect_links(html: str, base: str) -> list[tuple[str, str]]:
    """Collect one level of anchor targets, keeping their readable labels."""
    class Anchors(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.links, self.href, self.label = [], None, []

        def finish(self):
            if self.href is not None:
                self.links.append((self.href, web.html_to_text(''.join(self.label))))
            self.href, self.label = None, []

        def handle_starttag(self, tag, attrs):
            if tag == 'a':
                self.finish()
                self.href = dict(attrs).get('href')
            elif self.href is not None:
                self.label.append(self.get_starttag_text())

        def handle_endtag(self, tag):
            if tag == 'a':
                self.finish()
            elif self.href is not None:
                self.label.append(f'</{tag}>')

        def handle_data(self, data):
            if self.href is not None:
                self.label.append(data)

        def handle_entityref(self, name):
            self.handle_data(f'&{name};')

        def handle_charref(self, name):
            self.handle_data(f'&#{name};')

    parser = Anchors()
    parser.feed(html or '')
    parser.finish()
    return _bounded_links(parser.links, base)


def _resolve_addresses(host, port):
    """Separate DNS lookup so offline tests can supply all resolved addresses."""
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def _no_public_auth(request):
    # An explicit auth handler also prevents requests from consulting .netrc.
    return request


def _fetch_public(url, *, max_bytes=None):
    """Fetch without credentials, checking every redirect and bounding the body."""
    if max_bytes is None:
        max_bytes = MAX_FILE_BYTES
    try:
        for hop in range(6):
            parsed = urlsplit(url)
            if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                    or parsed.username is not None or '\\' in url
                    or any(ord(char) < 32 or ord(char) == 127 for char in url)):
                return 'blocked'
            if parsed.hostname.lower().rstrip('.') == 'accounts.google.com':
                return 'sign-in'
            addresses = _resolve_addresses(parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80))
            if not addresses:
                return 'blocked'
            for address in addresses:
                ip = ipaddress.ip_address(address[4][0])
                ip = getattr(ip, 'ipv4_mapped', None) or ip
                if not ip.is_global or ip.is_multicast or ip.is_reserved:
                    return 'blocked'
            with requests.get(url, headers={'User-Agent': 'Chauffeur study reader'},
                              auth=_no_public_auth, timeout=TIMEOUT, stream=True, allow_redirects=False) as response:
                if response.status_code in (401, 403):
                    return 'sign-in'
                if 300 <= response.status_code < 400:
                    location = response.headers.get('Location')
                    if not location or hop == 5:
                        return 'failed'
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                try:
                    length = int(response.headers.get('Content-Length', ''))
                except (TypeError, ValueError):
                    length = None
                if length is not None and length > max_bytes:
                    return 'too large'
                content = bytearray()
                for chunk in response.iter_content(65536):
                    if len(content) + len(chunk) > max_bytes:
                        return 'too large'
                    content.extend(chunk)
                return bytes(content), response.headers.get('Content-Type', ''), url
    except Exception:
        return 'failed'


def public_export(url) -> tuple[str, str, bool]:
    """Map public Google links to exports, preserving a valid document tab."""
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower().rstrip('.')
    export = False
    name = unquote(parsed.path.rsplit('/', 1)[-1])
    if host == 'docs.google.com':
        doc = re.match(r'^/(document|presentation|spreadsheets)(?:/u/\d+)?/d/([\w-]+)(?:/|$)', parsed.path)
        if doc:
            suffix, name = {'document': ('/export?format=txt', 'document.txt'),
                            'presentation': ('/export/txt', 'slides.txt'),
                            'spreadsheets': ('/export?format=csv', 'sheet.csv')}[doc[1]]
            url = f'https://docs.google.com/{doc[1]}/d/{doc[2]}{suffix}'
            if doc[1] == 'document':
                tab = (parse_qs(parsed.query).get('tab') or [''])[0]
                if re.fullmatch(r't\.[A-Za-z0-9_-]{1,64}', tab):
                    url += '&tab=' + tab
            export = True
    elif host == 'drive.google.com':
        file = re.match(r'^/file(?:/u/\d+)?/d/([\w-]+)(?:/|$)', parsed.path)
        file_id = file[1] if file else None
        if not file_id and parsed.path == '/open':
            file_id = (parse_qs(parsed.query).get('id') or [None])[0]
        if file_id:
            url = 'https://drive.google.com/uc?export=download&id=' + quote(file_id, safe='')
            export = True
    return url, name, export


def export_refused(content, mime, final_url, export) -> bool:
    """Reject Google sign-in and exports returned as HTML instead of a file."""
    is_html = (mime or '').split(';', 1)[0].strip().lower() in ('text/html', 'application/xhtml+xml')
    # Some export refusals omit the HTML content type.
    looks_html = content.lstrip().lower().startswith((b'<!doctype html', b'<html'))
    return (urlsplit(final_url).hostname or '').lower().rstrip('.') == 'accounts.google.com' or (export and (is_html or looks_html))


def read_link(base, token, course_id, url) -> tuple[str, int | None, str | None]:
    """Read a linked resource once; remote failures never escape to its parent."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None:
            return '', None, 'blocked'
        host = parsed.hostname.lower().rstrip('.')
        origin = urlsplit(base)
        if (host == (origin.hostname or '').lower().rstrip('.')
                and (parsed.port or (443 if parsed.scheme == 'https' else 80)) ==
                    (origin.port or (443 if origin.scheme == 'https' else 80))):
            if re.search(r'/(external_tools|lti)(/|$)', parsed.path, re.I):
                return '', None, 'tool'
            file = re.fullmatch(r'(?:/courses/\d+)?/files/(\d+)(?:/.*)?', parsed.path)
            if file:
                text, size, reason = _read_file(base, token, file[1])
                return (text, size, None) if text else ('', None, reason)
            item = re.fullmatch(r'/courses/([^/]+)/(pages|assignments|discussion_topics)/([^/]+)/*', parsed.path)
            if item and item[1] == str(course_id):
                kind = {'pages': 'Page', 'assignments': 'Assignment', 'discussion_topics': 'Discussion'}[item[2]]
                target = {'type': kind, 'page_url': unquote(item[3]), 'content_id': unquote(item[3])}
                text, size, _ = _item_text(base, token, course_id, target, {})
                return text, size, None if text else 'unsupported'
            return '', None, 'unsupported'
        if any(host == site or host.endswith('.' + site) for site in
               ('youtube.com', 'youtu.be', 'vimeo.com', 'edpuzzle.com', 'loom.com')):
            return '', None, 'video'
        url, name, export = public_export(url)
        fetched = _fetch_public(url)
        if isinstance(fetched, str):
            return '', None, fetched
        content, mime, final_url = fetched
        if export_refused(content, mime, final_url, export):
            return '', None, 'sign-in'
        is_html = mime.split(';', 1)[0].strip().lower() in ('text/html', 'application/xhtml+xml')
        if is_html:
            text = html_text(content.decode('utf-8', errors='replace'))
        else:
            final_name = unquote(urlsplit(final_url).path.rsplit('/', 1)[-1])
            text = extract_text(content, mime, final_name if '.' in final_name and '.' not in name else name) or ''
        return (text, len(content), None) if text else ('', None, 'unsupported')
    except _FileReadError as exc:
        return '', None, exc.reason
    except Exception:
        return '', None, 'failed'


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


class _FileReadError(requests.RequestException):
    def __init__(self, reason):
        super().__init__(f'Canvas file download {reason}')
        self.reason = reason


def _read_file(base, token, content_id, size=None):
    """Canvas supplies the signed download; the token stays on the metadata API."""
    data = _api_get(base, token, f'{base}/api/v1/files/{quote(str(content_id), safe="")}').json()
    size = data.get('size', size)
    if size is not None and size > MAX_FILE_BYTES:
        return '', size, 'too large'
    fetched = _fetch_public(data['url'])
    if isinstance(fetched, str):
        if fetched == 'too large':
            return '', size, fetched
        # Module File reads must keep their old row on a failed download.
        raise _FileReadError(fetched)
    content, _, _ = fetched
    text = extract_text(content, data.get('content-type'), data.get('display_name')) or ''
    return text, size, None if text else 'unsupported'


def _item_text(base, token, course_id, item, details):
    """Return (text, file size, links), raising before a failed read replaces a row."""
    kind = item['type']
    root = f'{base}/api/v1'
    course = quote(str(course_id), safe='')
    size = details.get('size') if details.get('size') is not None else item.get('size')
    if kind == 'Page':
        if not isinstance(item.get('page_url'), str) or not item['page_url'].strip():
            return '', size, []
        slug = quote(item['page_url'], safe='')
        data = _api_get(base, token, f'{root}/courses/{course}/pages/{slug}').json()
        body = data.get('body') or ''
        return html_text(body), size, collect_links(body, base)
    if kind in ('Assignment', 'Discussion', 'Quiz', 'File') and item.get('content_id') in (None, ''):
        return '', size, []
    content_id = quote(str(item.get('content_id')), safe='')
    if kind in ('Assignment', 'Discussion', 'Quiz'):
        description = details.get('description')
        inline = isinstance(description, str) and bool(description.strip())
        if kind != 'Discussion' and inline:
            return html_text(description), size, collect_links(description, base)
        endpoint = {'Assignment': 'assignments', 'Discussion': 'discussion_topics', 'Quiz': 'quizzes'}[kind]
        try:
            data = _api_get(base, token, f'{root}/courses/{course}/{endpoint}/{content_id}').json()
        except Exception:
            if not inline:
                raise
            # Attachment discovery must not lose a description already in the listing.
            data = {}
        body = (description if inline else
                data.get('description') or (data.get('message') if kind == 'Discussion' else '')) or ''
        links = collect_links(body, base)
        if kind == 'Discussion':
            if data.get('message') and data['message'] != body:
                links += collect_links(data['message'], base)
            attachments = list(data.get('attachments') or []) + list(details.get('attachments') or [])
            links += [(a.get('url'), a.get('display_name')) for a in attachments
                      if isinstance(a, dict)]
        return html_text(body), size, _bounded_links(links, base)
    if kind == 'File':
        text, size, _ = _read_file(base, token, item['content_id'], size)
        return text, size, []
    if kind == 'ExternalUrl':
        return '', size, _bounded_links([(item.get('external_url'), item.get('title'))], base)
    return '', size, []


def _position(value, fallback):
    return value if isinstance(value, int) and not isinstance(value, bool) else fallback


def _unlock_at(details, module):
    for value in (details.get('unlock_at'), module.get('unlock_at')):
        if isinstance(value, str) and value.strip():
            return value
    return None


def _link_needs_read(row, now):
    try:
        last = dt.datetime.fromisoformat(row['meta']['read_at'])
        if last.tzinfo is None:
            last = last.replace(tzinfo=dt.timezone.utc)
        return now.astimezone(dt.timezone.utc) - last.astimezone(dt.timezone.utc) >= LINK_REFRESH_EVERY
    except (KeyError, TypeError, ValueError):
        return True


def _save_link(base, token, course_id, unit, member, item_id, url, label,
               position, parent_meta, old, reread, now):
    old_meta = (old or {}).get('meta') or {}
    if reread or old is None or _link_needs_read(old, now):
        try:
            text, size, reason = read_link(base, token, course_id, url)
        except Exception:
            text, size, reason = '', None, 'failed'
        read_at = now.isoformat()
        if old is not None and old.get('readable') and reason == 'failed':
            # Keep useful text and its old freshness deadline after a transient failure.
            text, size, reason = old['text'], old_meta.get('size'), old_meta.get('unread_reason')
            read_at = old_meta.get('read_at')
    else:
        text, size, reason = old['text'], old_meta.get('size'), old_meta.get('unread_reason')
        read_at = old_meta.get('read_at')
    meta = {key: parent_meta.get(key) for key in
            ('unlock_at', 'due_at', 'completed', 'module_position', 'drip')}
    meta.update(parent=item_id, url=url, read_at=read_at, unread_reason=reason, size=size, gone=False)
    parsed = urlsplit(url)
    title = (label or unquote(parsed.path.rsplit('/', 1)[-1]) or parsed.hostname or '')[:200]
    return study_store.upsert_canvas_material(
        unit['id'], member, f'{item_id}#{hashlib.sha1(url.encode()).hexdigest()[:12]}',
        type='Link', title=title, position=position, text=text,
        canvas_updated=None, readable=bool(text), meta=meta)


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
                children = {}
                for row in existing.values():
                    meta = row.get('meta') or {}
                    if (row.get('type') == 'Link' and not meta.get('gone') and meta.get('parent')
                            and isinstance(meta.get('url'), str)):
                        children.setdefault(str(meta['parent']), []).append(row)
                unlocks = set()
                for item in items:
                    if isinstance(item, dict):
                        details = item.get('content_details')
                        if details is None or isinstance(details, dict):
                            unlocks.add(_unlock_at(details or {}, module))
                drip = len(unlocks - {None}) >= 2
                seen = set()
                link_urls = set()
                def retain_links(rows):
                    for row in rows[:MAX_ITEM_LINKS]:
                        if len(link_urls) >= MAX_UNIT_LINKS:
                            break
                        url = (row.get('meta') or {}).get('url')
                        if url and url not in link_urls:
                            link_urls.add(url)
                            seen.add(str(row['canvas_item_id']))

                for item_index, item in enumerate(items, 1):
                    old_links = []
                    try:
                        if not isinstance(item, dict) or item.get('id') in (None, ''):
                            continue
                        # Failed reads remain seen, retaining the old row and its gone signal.
                        item_id = str(item['id'])
                        seen.add(item_id)
                        old_links = children.get(item_id, [])
                        details = item.get('content_details')
                        if details is None:
                            details = {}
                        if not isinstance(details, dict):
                            retain_links(old_links)
                            continue
                        old = existing.get(item_id)
                        old_meta = (old or {}).get('meta') or {}
                        listing_size = details.get('size')
                        if listing_size is None:
                            listing_size = item.get('size')
                        updated = f"{item.get('updated_at') or ''}|{details.get('updated_at') or ''}"
                        reread = (old is None or old_meta.get('updated_at') != updated
                                  or (listing_size is not None and old_meta.get('listing_size') != listing_size)
                                  or (item.get('type') == 'ExternalUrl'
                                      and old_meta.get('external_url') != item.get('external_url'))
                                  or (item.get('type') in ('Page', 'Assignment', 'Discussion', 'Quiz', 'ExternalUrl')
                                      and not old_meta.get('links_read')) or old_meta.get('gone'))
                        if reread:
                            text, size, links = _item_text(base, token, course_id, item, details)
                            title = item['title'][:200]
                            readable = bool(text)
                        else:
                            text, title, readable = old['text'], old['title'], old['readable']
                            size = old_meta.get('size')
                            links = [(row['meta'].get('url'), row['title']) for row in old_links]
                        completed = (item.get('completion_requirement') or {}).get('completed')
                        meta = {'content_id': item.get('content_id'),
                                'unlock_at': _unlock_at(details, module),
                                'due_at': details.get('due_at'),
                                'completed': completed if isinstance(completed, bool) else None,
                                'size': size, 'updated_at': updated,
                                'listing_size': listing_size if listing_size is not None else old_meta.get('listing_size'),
                                'module_position': position, 'drip': drip, 'gone': False, 'links_read': True}
                        if item.get('type') == 'ExternalUrl':
                            meta['external_url'] = item.get('external_url')
                        item_position = _position(item.get('position'), item_index)
                        _, changed = study_store.upsert_canvas_material(
                            unit['id'], member, item_id, type=item['type'], title=title,
                            position=item_position, text=text,
                            canvas_updated=item.get('updated_at') or details.get('updated_at'),
                            readable=readable, meta=meta)
                        result['changed_materials'] += int(changed)
                        for link_url, label in links[:MAX_ITEM_LINKS]:
                            if len(link_urls) >= MAX_UNIT_LINKS:
                                break
                            if link_url in link_urls:
                                continue
                            link_urls.add(link_url)
                            link_id = f'{item_id}#{hashlib.sha1(link_url.encode()).hexdigest()[:12]}'
                            seen.add(link_id)
                            try:
                                _, changed = _save_link(base, token, course_id, unit, member, item_id,
                                                       link_url, label, item_position, meta,
                                                       existing.get(link_id), reread, now)
                                result['changed_materials'] += int(changed)
                            except Exception:
                                continue
                    except Exception:
                        # A failed parent read cannot prove that a child disappeared.
                        retain_links(old_links)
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
