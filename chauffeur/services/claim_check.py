"""Conservative checks for replies promising unstarted project or board work."""
import re


WORK_TOOLS = frozenset({
    'start_project', 'add_to_project', 'add_project_step', 'set_project_state',
    'set_step_state', 'board_find_more', 'board_keep', 'board_buy', 'board_combine',
})
PROJECT_TOOLS = WORK_TOOLS | frozenset({
    'get_project', 'list_projects', 'board_view', 'find_in_chauffeur',
})

# Bound every object to its clause, rather than borrowing one from a later sentence.
_CLAUSE = r"[^.!?;,\r\n]"
_OBJECT = r"\b(?:board|project|options|ideas)\b"
_NEW_WORK_CLAIMS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"\b(?:i(?:'ve| have)|we(?:'ve| have)) (?:already )?"
    rf"(?P<verb>started|created|launched|set up)\b{_CLAUSE}{{0,60}}?{_OBJECT}",
    rf"\b(?:i(?:'ll| will)|we(?:'ll| will)|let me|i(?:'m| am) going to)\b"
    rf"{_CLAUSE}{{0,40}}?\b(?P<verb>find|search|pull together|put together|gather)\b"
    rf"{_CLAUSE}{{0,140}}?\b(?:options|ideas)\b",
    rf"\b(?:i(?:'ll| will)|we(?:'ll| will)|let me|i(?:'m| am) going to)\b"
    rf"{_CLAUSE}{{0,40}}?\b(?P<verb>start|create|launch|set up)\b"
    rf"{_CLAUSE}{{0,140}}?{_OBJECT}",
    rf"\b(?:i(?:'m| am)|we(?:'re| are)) "
    rf"(?P<verb>starting|creating|launching|setting up|building|putting together|"
    rf"finding|searching|gathering|pulling together)\b{_CLAUSE}{{0,60}}?{_OBJECT}",
    rf"\b(?P<verb>put|add|added|adding|putting) (?:them|options|ideas|some|a few|it all)\b"
    rf"{_CLAUSE}{{0,60}}?\b(?:on|onto|to) (?:a|the|your) (?:board|project)\b",
    rf"{_OBJECT}{_CLAUSE}{{0,40}}?\b(?P<verb>coming(?: (?:right )?up)?|"
    r"on (?:the|its) way|under ?way)\b",
    # Short confirmations with an explicit target, but no arbitrary added item.
    r"\b(?P<verb>started|created|launched) (?:a |the |your )?(?:new )?(?:board|project)\b",
    r"\b(?P<verb>added) to (?:your|the|a) (?:project|board)\b",
))
_STATE_CLAIMS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"\b(?:options|ideas|board|project|them|they|it all)\b{_CLAUSE}{{0,60}}?"
    r"\b(?P<verb>on|onto|to) (?:a|the|your) (?:board|project)\b",
    rf"{_OBJECT}{_CLAUSE}{{0,40}}?\b(?P<verb>ready(?!\s+to\s+start\b)|started)\b",
))
_NEGATED = re.compile(
    r"\b(?:not|no|never|no longer|\w+n't)\b(?:\s+[\w']+){0,3}\s*$", re.I)


def _claims(text, patterns) -> bool:
    """Match affirmative claims; invitations and questions do not assert work."""
    text = str(text or '').replace('\u2019', "'")
    for sentence in re.split(r'(?<=[.!?])\s+|[\r\n]+', text):
        if sentence.rstrip().endswith('?'):
            continue
        for pattern in patterns:
            for match in pattern.finditer(sentence):
                before_verb = re.split(r'[.!?;,\r\n]', sentence[:match.start('verb')])[-1]
                if not _NEGATED.search(before_verb):
                    return True
    return False


def claims_new_work(text) -> bool:
    """Promises of new options or project work require a successful write."""
    return _claims(text, _NEW_WORK_CLAIMS)


def claims_state(text) -> bool:
    """Descriptions of existing work may be backed by a project or board read."""
    return _claims(text, _STATE_CLAIMS)


def claims_work(text) -> bool:
    """Keep the combined claim check available to existing callers."""
    return claims_new_work(text) or claims_state(text)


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


def touched_projects(executed_results) -> bool:
    """Successful project/board reads and writes can support state claims."""
    return any(name.split(':', 1)[0] in PROJECT_TOOLS
               and succeeded(name.split(':', 1)[0], result)
               for name, result in (executed_results or {}).items())


def needs_retry(text, executed_results) -> bool:
    """Require writes for new work, but accept reads for existing state."""
    return ((claims_new_work(text) and not did_work(executed_results))
            or (claims_state(text) and not touched_projects(executed_results)))
