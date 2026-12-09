"""Member-owned route destinations, persisted separately from household state."""
import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

from services import storage
from services.phone_actions import normalise_place

_ID = re.compile(r'^[0-9a-f]{16}$')
_MAX_AGE = 30 * 86400


def _directory():
    return Path(storage.DB_PATH).parent / 'cache' / 'argyle_places'


def register(address, member_id):
    address = address.strip()
    if not address or not member_id:
        raise ValueError('A route destination needs a member and an address.')
    if len(address) > 500:
        raise ValueError('A route destination address must be at most 500 characters.')
    place_id = hashlib.sha256(f'{member_id}|{normalise_place(address)}'.encode('utf-8')).hexdigest()[:16]
    directory = _directory()
    directory.mkdir(parents=True, exist_ok=True)
    now = time.time()
    try:
        for pattern, max_age in (('*.json', _MAX_AGE), ('*.tmp', 3600)):
            for path in directory.glob(pattern):
                try:
                    if path.stat().st_mtime < now - max_age:
                        path.unlink()
                except OSError:
                    pass
    except OSError:
        pass
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                         suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({'address': address, 'member_id': member_id, 'created': now}, handle)
        temporary.replace(directory / (place_id + '.json'))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return place_id


def lookup(place_id, member):
    if not isinstance(place_id, str) or not _ID.fullmatch(place_id) or not (member or {}).get('id'):
        return None
    try:
        record = json.loads((_directory() / (place_id + '.json')).read_text(encoding='utf-8'))
        if record.get('created', 0) < time.time() - _MAX_AGE:
            return None
        if record.get('member_id') == member['id'] and isinstance(record.get('address'), str):
            return record['address'] or None
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None
