"""Best-effort local counts. Only fixed event types and short slugs reach disk."""
import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

TYPES = frozenset({'page_open', 'panel_open', 'app_tab', 'argyle_request', 'editor_save'})
CLIENT_TYPES = frozenset({'app_tab'})
_SLUG = re.compile(r'^[a-z0-9]+(?:[-_][a-z0-9]+)*$')
_MONTH = re.compile(r'^[0-9]{4}-(?:0[1-9]|1[0-2])\.jsonl$')
_CURSOR = re.compile(r'(?:start|[0-9]{4}-(?:0[1-9]|1[0-2]):[0-9]{1,9})')
_TIMESTAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
                        r'(?:\.[0-9]+)?(?:[+-][0-9]{2}:[0-9]{2}|Z)')
_OPTIONS_PATH = Path('/data/options.json')
_lock = threading.RLock()
_enabled = None
_settings_root = None
_settings_generation = 0
_warned = False
_logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='usage-log')


def valid_category(category) -> bool:
    return category is None or (isinstance(category, str) and len(category) <= 32
                                and _SLUG.fullmatch(category) is not None)


def usage_dir() -> Path:
    from services import storage
    override = os.environ.get('CHAUFFEUR_USAGE_DIR')
    if override:
        return Path(override)
    if os.path.exists('/share'):
        return Path('/share/chauffeur_usage')
    return Path(storage.DB_PATH).parent / 'usage'


def records_token() -> str | None:
    """The read endpoint's separate bearer secret; empty/short disables it."""
    token = os.environ.get('CHAUFFEUR_USAGE_TOKEN')
    if not token:
        try:
            options = json.loads(_OPTIONS_PATH.read_text(encoding='utf-8'))
            token = options.get('usage_records_token') if isinstance(options, dict) else None
        except (OSError, ValueError):
            return None
    if isinstance(token, str) and len(token.strip()) >= 32:
        return token.strip()
    return None


def read_records(after: str = 'start', limit: int = 1000) -> dict:
    """Read consumable lines in month order, exposing only the hub's fields."""
    if not isinstance(after, str) or _CURSOR.fullmatch(after) is None:
        raise ValueError('Invalid usage cursor.')
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Invalid usage limit.')
    cursor_month, consumed = ('', 0) if after == 'start' else after.split(':')
    consumed = int(consumed)
    try:
        files = sorted((file for file in usage_dir().iterdir()
                        if _MONTH.fullmatch(file.name) and not file.is_symlink() and file.is_file()),
                       key=lambda file: file.name)
    except FileNotFoundError:
        files = []

    def lines():
        for file in files:
            month = file.stem
            if month < cursor_month:
                continue
            with _lock:
                try:
                    # Retention can remove a file between listing and reading.
                    if file.is_symlink() or not file.is_file():
                        continue
                    data = file.read_bytes()
                except FileNotFoundError:
                    continue
            # Split only at LF: other control characters do not end a log row.
            parts = data.split(b'\n')
            if file == files[-1] or not parts[-1]:
                parts.pop()  # newest partial line, or empty tail after a LF
            for number, raw in enumerate(parts, 1):
                if month == cursor_month and number <= consumed:
                    continue
                yield f'{month}:{number}', raw.decode('utf-8', errors='replace')

    records, next_cursor = [], after
    for position, line in lines():
        # One-line lookahead counts even malformed consumable lines as more.
        if len(records) == limit:
            return {'records': records, 'next': next_cursor, 'more': True}
        next_cursor = position
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (not isinstance(row, dict) or not isinstance(row.get('type'), str)
                or row['type'] not in TYPES or not isinstance(row.get('ts'), str)
                or _TIMESTAMP.fullmatch(row['ts']) is None
                or not valid_category(row.get('category'))):
            continue
        record = {'id': position, 'ts': row['ts'], 'type': row['type']}
        if row.get('category') is not None:
            record['category'] = row['category']
        records.append(record)
    return {'records': records, 'next': next_cursor, 'more': False}


def invalidate_settings() -> None:
    """Called after persisted settings change; the next event refreshes one bool."""
    global _settings_generation
    # No usage lock while a caller may hold storage.db_lock (lock ordering).
    _settings_generation += 1


def log_soon(type: str, category: str | None = None) -> None:
    """Queue a write without holding up a page or using its shared worker pool."""
    try:
        _executor.submit(log, type, category)
    except Exception:
        pass


def log(type: str, category: str | None = None) -> bool:
    global _enabled, _settings_root, _warned
    try:
        if not isinstance(type, str) or type not in TYPES or not valid_category(category):
            return False
        from services import storage
        with _lock:
            settings_root = (storage.DB_PATH, _settings_generation)
            if _enabled is None or _settings_root != settings_root:
                _enabled = bool((storage.get_settings() or {}).get('usage_log_enabled', True))
                _settings_root = settings_root
            if not _enabled:
                return False
            now = datetime.now().astimezone()
            row = {'ts': now.isoformat(timespec='seconds'), 'type': type}
            if category is not None:
                row['category'] = category
            folder = usage_dir()
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (now.strftime('%Y-%m') + '.jsonl')
            new_month = not target.exists()
            with target.open('a', encoding='utf-8') as file:
                file.write(json.dumps(row, separators=(',', ':')) + '\n')
            if new_month:
                try:
                    cutoff = now.year * 12 + now.month - 1 - 13
                    for file in folder.iterdir():
                        if _MONTH.fullmatch(file.name) and file.is_file() and not file.is_symlink():
                            year, month = map(int, file.stem.split('-'))
                            if year * 12 + month - 1 < cutoff:
                                file.unlink()
                except Exception:
                    pass
        return True
    except Exception:
        # No paths, exception text, or caller data in diagnostics, either.
        with _lock:
            if not _warned:
                _warned = True
                try:
                    _logger.warning('Usage log write dropped; further failures will be silent.')
                except Exception:
                    pass
        return False
