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
