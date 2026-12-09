# Plan: Argyle week card and Argyle talks back

Design: `argyle-week-and-voice.md` (approved 2026-12-09).

## Contract (committed before any job)

- `services/app_cards.py`: `day` takes `through`. A range is stored as two
  YYYY-MM-DD ends (`date`, `through`), at most `MAX_RANGE_DAYS` (14); a
  one-day range drops `through`. Pinned in `tests/test_app_cards.py`
  `test_day_range`.
- `static/pwa_cards.js` `PWA_CARD_PARAMS.day = ['date', 'through']` (pinned
  by `tests/test_card_talk.py`).
- Range rows, served by `GET /api/members/{member_id}/days?start=&end=`:

```
{member_id, name, start, end,
 days: [{date: 'YYYY-MM-DD',
         rows: [{kind: 'drive'|'ride'|'event', start, end, all_day: bool,
                 title, place, meta, event_id, leg_id, time_label}]}]}
```

  One entry per day in `start..end`, empty days included. Rows are sorted
  all-day first, then by start, then by kind (drive, ride, event).
  - `drive`: a leg this member drives (`time_label` is "Leave at 3:40 PM" or
    "Arrive by ...").
  - `ride`: the member's event that someone else drives.
  - `event`: the member's own event with no drive.

  `400` for a bad date, `end < start` or more than 14 days. `403` and
  viewer facet gating follow `/api/members/{id}/day`.

## Pieces and tasks

**Piece 1: week card**

1. (Codex) The server range read: `services/day_range.py`
   `member_days(member_id, start, end, viewer=None)`, the endpoint, its
   `services/auth.py` rule, the agent read tool `get_days`, and the
   `show_card` description for ranges. Tests are written first.
2. (Gemini) The phone range view in `static/pwa_card_mounts.js` (compact
   blocks per day, folded empty days, "+N more", tap a day to open the full
   day card, Show all), the typed phrases in `static/pwa_cards.js`, styles,
   a node test, and a demo shot.
3. (EM) Look at it in the browser, write the capabilities entry, bump the
   version, run the review, then land the piece.

**Piece 2: Argyle talks back**

4. (Codex) Phone voice turns in `services/app_voice.py` and the
   `agent_router` voice prompt:
   - every reply to a spoken ask is spoken;
   - the spoken line comes from the card line, a short reply, or a short
     version the model writes (fallback: the first two sentences);
   - the phone uses the speakable policy plus row checks;
   - private results get a natural line that names no details.
5. (EM) Check it on the voice host, write the capabilities entry, bump the
   version, run the review, then land.

Reviews: a Codex task is reviewed by Gemini; a Gemini task is reviewed by
Codex.
