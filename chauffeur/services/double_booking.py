"""Double-bookings: which event is this person going to?

Design: docs/design/double-booked.md. CONTRACT, filled in by plan task 2; the
behaviour is fixed by tests/test_double_booking.py.

A RECORD is plain JSON, published as `double_bookings` on every schedule payload:

    {'key': str,            # stable for the same person + occurrences + date,
                            # unchanged by a choice
     'person_id': str, 'person_name': str,
     'date': 'YYYY-MM-DD',
     'state': 'open' | 'settled',
     'options': [{'event_id', 'title', 'start', 'end', 'location',  # iso times
                  'conflicts_with': [event_id, ...]}],              # by start
     'picked': event_id | None,
     'not_going': [event_id, ...],   # settled: where this person is not going
     'assumed': [event_id, ...]}     # open: where the schedule already leaves
                                     # them out until somebody answers

One record per person per chain of overlaps. In a chain A-B, B-C, picking A
drops only B, because C does not clash with A.

A CHOICE row is one dropped occurrence:
    {'person_id', 'picked_google_id', 'picked_date',
     'dropped_google_id', 'dropped_date', 'decided_by', 'ts'}
Keyed by the occurrence's OWN google id, never the series id, and never written
to an event config (a config on one occurrence replaces the series config).
"""


def find(events, passengers) -> list:
    """Every double-booking in `events`, as open records. Pure."""
    raise NotImplementedError


def settle(events, passengers, choices) -> list:
    """Apply stored choices to `events` in place, then resolve what is left the
    way the schedule always has (matcher.resolve_passenger_double_bookings).
    Returns all records, open and settled.

    A dropped person leaves the event's `calendar_ids` and joins its
    `not_going`. When nobody is left, `calendar_ids` stays as it was (colour
    and name still draw) and `optional_decision` becomes 'skip', which every
    solver path and surface already honours."""
    raise NotImplementedError


def choose(key: str, event_id: str, decided_by: str = None) -> dict:
    """Record the answer for a record in the cached schedule. Answering again
    replaces the earlier answer. {'status': 'success'|'error', 'message', ...}"""
    raise NotImplementedError


def undo(key: str) -> dict:
    """Forget the answer, so the question is open again."""
    raise NotImplementedError


def explains_unassigned(event_id: str, cache: dict) -> bool:
    """True when `event_id` has no driver only because everybody on it is
    double-booked with another event that IS covered (a driver, a ghost route
    or an outside hand). False if anyone else still needs the ride."""
    raise NotImplementedError
