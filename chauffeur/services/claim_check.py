"""Conservative checks for replies promising unstarted project or board work."""
import re


WORK_TOOLS = frozenset({
    'start_project', 'add_to_project', 'add_project_step', 'set_project_state',
    'set_step_state', 'board_find_more', 'board_keep', 'board_buy', 'board_combine',
})

# Bound every object to its clause, rather than borrowing one from a later sentence.
_CLAUSE = r"[^.!?;,\r\n]"
_OBJECT = r"\b(?:board|project|options|ideas)\b"
_CLAIMS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"\b(?:i(?:'ve| have)|we(?:'ve| have)) (?:already )?"
    rf"(?P<verb>started|created|launched|added|put|set up)\b{_CLAUSE}{{0,60}}?{_OBJECT}",
    rf"\b(?:i(?:'ll| will)|we(?:'ll| will)|let me|i(?:'m| am) going to)\b"
    rf"{_CLAUSE}{{0,40}}?\b(?P<verb>find|search|look|pull together|start|put|add|gather|make)\b"
    rf"{_CLAUSE}{{0,140}}?{_OBJECT}",
    rf"\b(?:i(?:'m| am)|we(?:'re| are)) (?P<verb>starting|creating|building|putting together)\b"
    rf"{_CLAUSE}{{0,60}}?\b(?:board|project|options)\b",
    rf"\b(?:options|ideas|board|project|them|they|it all)\b{_CLAUSE}{{0,60}}?"
    r"\b(?P<verb>on|onto|to) (?:a|the|your) (?:board|project)\b",
    rf"{_OBJECT}{_CLAUSE}{{0,40}}?\b(?P<verb>ready|started|coming(?: (?:right )?up)?|"
    r"on (?:the|its) way|under ?way)\b",
    # Short confirmations with an explicit target, but no arbitrary added item.
    r"\b(?P<verb>started|created|launched) (?:a |the |your )?(?:new )?(?:board|project)\b",
    r"\b(?P<verb>added) to (?:your|the|a) (?:project|board)\b",
))
_NEGATED = re.compile(
    r"\b(?:not|no|never|no longer|\w+n't)\b(?:\s+[\w']+){0,3}\s*$", re.I)


def claims_work(text) -> bool:
    """Match affirmative claims; invitations and questions do not assert work."""
    text = str(text or '').replace('\u2019', "'")
    for sentence in re.split(r'(?<=[.!?])\s+|[\r\n]+', text):
        if sentence.rstrip().endswith('?'):
            continue
        for pattern in _CLAIMS:
            for match in pattern.finditer(sentence):
                before_verb = re.split(r'[.!?;,\r\n]', sentence[:match.start('verb')])[-1]
                if not _NEGATED.search(before_verb):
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
