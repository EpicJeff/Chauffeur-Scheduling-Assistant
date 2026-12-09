"""Small per-person return marker for completed background board searches."""
import time

from services import boards, storage


def home_open(viewer, *, now=None):
    if not viewer or viewer.get('system') or viewer.get('role') not in ('parent', 'adult'):
        return []
    now = time.time() if now is None else now
    key = 'argyle_home:' + viewer['id']
    with storage.db_lock:
        state = storage.get_app_state(key) or {}
        since = state.get('last_opened_at')
        announced = state.get('announced') or {}
        ready = []
        for board in storage.boards_table.all():
            finished = board.get('search_finished_at') or 0
            if (since is None or not since < finished <= now
                    or announced.get(board['id'], 0) >= finished
                    or not boards.can_see(board, viewer)):
                continue
            ready.append((finished, {'project_id': board['project_id'], 'board_id': board['id'],
                                     'title': board.get('title') or 'board'}))
            announced[board['id']] = finished
        # Keep only extant boards; repeated rounds replace their old stamp.
        ids = {b['id'] for b in storage.boards_table.all()}
        storage.set_app_state(key, {'last_opened_at': now,
                                   'announced': {bid: stamp for bid, stamp in announced.items() if bid in ids}})
    return [row for _, row in sorted(ready, key=lambda r: r[0], reverse=True)]
