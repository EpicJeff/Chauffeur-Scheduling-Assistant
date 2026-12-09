"""Conservative checks for replies promising unstarted project or board work."""
import re


WORK_TOOLS = frozenset({
    'start_project', 'add_to_project', 'add_project_step', 'set_project_state',
    'set_step_state', 'board_find_more', 'board_keep', 'board_buy', 'board_combine',
})

_CLAIMS = re.compile(
    r"\b(?:on|onto) (?:the|a|your) board\b"
    r"|\b(?:i(?:'ve| have)|we(?:'ve| have)) (?:already )?(?:started|created|launched|added)\b"
    r"|\b(?:i(?:'m| am)|we(?:'re| are)) (?:starting|creating|building)\b.{0,60}\b(?:board|project|options)\b"
    r"|\b(?:i(?:'ll| will)|we(?:'ll| will)) find\b.{0,140}\band (?:add|put)\b"
    r"|\b(?:board|project|options|list of options)\b.{0,40}\b(?:is|are) (?:now )?(?:ready|started|coming|under ?way)\b"
    r"|\b(?:started|created|launched) (?:a |the |your )?(?:new )?(?:board|project)\b"
    r"|\badded\b.{0,60}\bto (?:your|the|a) (?:project|board)\b",
    re.I,
)
_NEGATED = re.compile(r"\b(?:not|no|never|haven't|hasn't|hadn't|isn't|aren't|didn't|won't|cannot|can't)\b", re.I)


def claims_work(text) -> bool:
    """Match affirmative claims; invitations and questions do not assert work."""
    text = str(text or '').replace('\u2019', "'")
    for sentence in re.split(r'(?<=[.!?])\s+|[\r\n]+', text):
        if sentence.rstrip().endswith('?') or _NEGATED.search(sentence):
            continue
        if _CLAIMS.search(sentence):
            return True
    return False


def succeeded(name, result) -> bool:
    """Board searches return started after launching their round, not success."""
    return (isinstance(result, dict) and not result.get('error')
            and (result.get('status') == 'success'
                 or name == 'board_find_more' and result.get('status') == 'started'))


def did_work(executed_results) -> bool:
    """Only successful write-tool results count, never reads or card displays."""
    return any(name.split(':', 1)[0] in WORK_TOOLS
               and succeeded(name.split(':', 1)[0], result)
               for name, result in (executed_results or {}).items())
