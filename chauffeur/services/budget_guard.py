"""Context-local admission to the day's planned-mission call allowance."""
from contextlib import contextmanager
from contextvars import ContextVar


class BudgetExhausted(Exception):
    pass


_guard: ContextVar[object | None] = ContextVar('mission_budget_guard', default=None)
_kind = ContextVar('mission_call_kind', default='pro')


@contextmanager
def guard(*, kind=None):
    """Activate accounting, reusing an outer guard when nested."""
    current = _guard.get() or object()
    token = _guard.set(current)
    kind_token = _kind.set(kind) if kind is not None else None
    try:
        yield current
    finally:
        _guard.reset(token)
        if kind_token is not None:
            _kind.reset(kind_token)


def active() -> bool:
    return _guard.get() is not None


def charge(n: int = 1):
    """Reserve each call before work starts; unguarded callers are unchanged."""
    if not active():
        return
    # Missions imports the pool chain, which in turn imports this module.
    from services import missions, storage
    settings = storage.get_settings() or {}
    kind = _kind.get()
    cap = None if kind == 'flash' else int(settings.get('mission_cap_pro_calls', missions.CAPS_DEFAULT['pro_calls']))
    for _ in range(n):
        if not missions._bump_call(kind, cap):
            raise BudgetExhausted("the day's limit")
