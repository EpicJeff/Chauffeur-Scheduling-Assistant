"""Short-lived, single-use bootstrap codes for the dedicated PC runner."""
import hashlib
import secrets
import threading
import time

# run.sh starts one uvicorn process, so this store can stay in memory.
_LOCK = threading.Lock()
_CODES = {}


def issue(stored_hash):
    code = secrets.token_urlsafe(24)
    with _LOCK:
        now = time.monotonic()
        for key, (expires, _) in list(_CODES.items()):
            if expires <= now:
                del _CODES[key]
        _CODES[hashlib.sha256(code.encode()).hexdigest()] = (now + 60, stored_hash)
    return code


def resolve(code, *, consume=False):
    """The guard peeks; the page consumes atomically before setting a cookie."""
    key = hashlib.sha256(str(code).encode()).hexdigest()
    with _LOCK:
        entry = _CODES.pop(key, None) if consume else _CODES.get(key)
        if entry and entry[0] > time.monotonic():
            return entry[1]
    return None
