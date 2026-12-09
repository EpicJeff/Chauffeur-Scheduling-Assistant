# Plan: Argyle answers with cards (pieces 3 and 4)

Design: `argyle-answers-with-cards.md`. Gemini is out until 13 Dec, so Codex implements every task and Claude reviews. The manager runs the live checks.

## Piece 3: read answers bring their app card

### Task 6: server picks the app card from the read (Codex)
- `chauffeur/services/attached_cards.py`: keep the one-record path exactly as it is. Add `APP_CARD_READS`, a map from each read tool to a function `(args, result, viewer) -> (card_id, params) | None`:
  - `get_calendar_events`: `day` with `{date: start_date}`, plus `through: end_date` when the end is later (`app_cards.validate` enforces the 14-day cap; past the cap, no card). No card when `member_name` names someone other than the viewer.
  - `get_days`: same as above.
  - `get_drive_digest`: `plan_day` `{date: target_date or 'today'}`. No card for another member.
  - `list_chores`: `chores`. A child gets `mine`. A parent gets `check` when any chore has state `done`, otherwise `available`. Any other adult gets `available`.
  - `get_tonights_plate`, `suggest_dinner` with 2 or more dishes: `meal` `{date}` (one dish keeps today's path).
  - `get_shopping_list_items`: `lists` `{list_id}` from the first item's `list`, or `{}` when the list is empty.
  - `list_open_findings`: `needs_you`.
- **Rules:**
  - Every executed result must be a successful call of one mapped tool name. Several calls of the same tool are allowed; the last one is used. Any other tool, or two different mapped tools: no card.
  - Error results, `status != success`, and empty rows (no events or days, no chores, no dishes): no card. The exception is `needs_you`, which only needs a row.
  - Who gets these cards is the existing `_may_show_card` gate. The router condition at `agent_router.py` ~1951 (no card, no ui or device action, not voice, not the panel, nothing changed) is unchanged.
  - Build the card with `app_cards.message_card`; on `ValueError`, log a warning and return `None`.
- **Phone prompt:** add one line to the phone-source instructions (wherever `show_card` guidance lives): for list answers, say it in one sentence and let the card carry the rows.
- **Tests** (`chauffeur/tests/test_attached_card.py`, extending the `run_read` harness): one test per mapped tool through the real router. Also:
  - another member gets no card;
  - two different reads get no card;
  - an error result gets no card;
  - an empty read gets no card;
  - the panel and voice get no card;
  - a kid's chores card is `mine`, a parent with a done chore gets `check`;
  - a model `show_card` still wins;
  - the existing one-record cases are unchanged.

### Task 7: phone fixes (Codex)
- **Empty week card.** `static/pwa_card_mounts.js` `summaryDays` returns `null` when `allowed('myday')` is false or `pwaAgendaRow` is missing. The card then draws a title and no body (seen live for a `day` card with `through`). Find which condition fails on Argyle home. Fix the cause, and never draw an empty shell: fall back to a short "Open My Day" line. Also:
  - the reply card title for a range should read "Your week", not "Your day" (`app_cards` or the phone title, whichever owns it);
  - add a JS source-reading test beside the existing pwa card tests.
- **"Loading projects…"** (`templates/components/projects_page.html`): it stays on screen above a loaded list inside the Argyle card. Make `loading` clear when the list arrives on that path. Add a test.

### Task 8: live ask set (Codex, inside task 6's job)
- `chauffeur/tools/argyle_live_asks.json`:
  - `restaurant-board` expects `research_question` among the skipped tools;
  - `pizza` keeps `built_card` (piece 4);
  - add `needs-you` ("What needs me?", app_card `needs_you`).

Then: bump, capabilities entry (it also fixes the v2.499.1084 nits "replayed `place_id` card" and "piece 2 of 3", which becomes "of 4"), Claude review, `ready`, `land --piece "Argyle answers with app cards"`. The owner updates the add-on, and the manager runs the live check.

## Piece 4: built answer cards

### Task 9: server-built cards (Codex)
In `attached_cards.py`, add `BUILT_READS` for admin viewers only (`_is_admin_member`), with the same single-read rules. Each card is built with `built_cards.message_card` from the read's own result, and only uses fields the tool returned:
- `get_weather`: a facts part (now, high/low, rain chance);
- `get_week_dinners`: a times part, one row per night;
- `search_places`: a list part, at most 5 items, name and distance;
- `get_household_status`: a facts part.

The header title is fixed per tool. Tests use invented results. Then bump, capabilities, review, ready, final `land`.

### Task 10: live checks (manager)
After each piece, run the after check with `--compare` against the earlier run, and post before/after pictures to the build chat.
