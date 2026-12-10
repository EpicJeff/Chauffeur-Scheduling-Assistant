"""Small per-person return marker for completed background board searches."""
import time

from services import boards, storage

LAST_WAITING_AT = 0.0


def signal_waiting():
    global LAST_WAITING_AT
    LAST_WAITING_AT = time.time()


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
        all_boards = storage.boards_table.all()
        for board in all_boards:
            finished = board.get('search_finished_at') or 0
            if board.get('copied_from') and finished < (board.get('created_at') or 0):
                continue  # a copy carries its source's search; only its own rounds announce
            # The announced check guards against clock skew between opens.
            if (since is None or not since < finished <= now
                    or announced.get(board['id'], 0) >= finished
                    or not boards.can_see(board, viewer)):
                continue
            ready.append((finished, {'project_id': board['project_id'], 'board_id': board['id'],
                                     'title': board.get('title') or 'board'}))
            announced[board['id']] = finished
        # Keep only extant boards; repeated rounds replace their old stamp.
        ids = {b['id'] for b in all_boards}
        storage.set_app_state(key, {'last_opened_at': now,
                                   'announced': {bid: stamp for bid, stamp in announced.items() if bid in ids}})
    return [row for _, row in sorted(ready, key=lambda r: r[0], reverse=True)]
