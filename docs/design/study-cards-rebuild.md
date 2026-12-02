# Study cards rebuild under the current rules

Follow-up to `study-questions-test-the-subject.md` (v2.499.1026). Owner choice 2026-12-02:
rebuild every unit's cards and study sheet once, keep earned progress, hide the rest.

## Why the cards stayed bad

Practice tests carry the rules version in their material hash (`TEST_RULES`), so they
rebuilt once. Cards and study-sheet sections only regenerate when a material's text
changes, so old cards survived. The one-time `hide_plan_cards()` regex catches
lesson-plan wording only, not weak or off-subject cards.

## What changes

1. **Rules version for units.** `CARD_RULES = 2` in `study_aids.py`. Each unit stores
   `card_rules` (missing means 1). A unit below `CARD_RULES` is due a rebuild.
2. **Starting a rebuild costs no AI call.** `start_rebuild(unit_id)` marks every readable,
   non-hidden, already-digested material of the unit as changed (its `digested_hash` set
   to a value that never equals a text hash, chunk cursor reset), records the unit's
   current section ids as `rebuild_sections`, and sets `card_rules = CARD_RULES`. The
   existing changed-material path in `update_unit` then does the work, one AI call per
   input chunk, as material edits already do.
3. **Keep only what tests the subject.** The changed-card instruction becomes: keep an
   existing front word for word only if it is accurate and tests the subject under these
   rules; otherwise drop it. Kept cards keep their id, Known/Learning progress and
   attempts. Cards not kept are hidden when their material finishes, as today. Hidden
   cards and their history stay in the database (the hide API can restore them; there is
   no restore screen, and none is added here).
4. **Study sheet.** Sections the rebuild rewrites are replaced in place. When the last
   rebuilt material of the unit is digested, any section listed in `rebuild_sections`
   that the rebuild did not rewrite is removed, so the sheet holds only new-rules notes.
   Until then the old notes stay visible, so the sheet is never empty mid-rebuild.
5. **Automatic, within the budget.** `run_daily` starts a rebuild for each unit below
   `CARD_RULES` before it collects pending units. Those units then wait in the existing
   queue: soonest test first, inside the daily AI budget (default 6). A large course
   takes a few days.
6. **Rebuild cards button.** The unit page gets a **Rebuild cards** button beside
   **Update now**. It starts a rebuild and runs the first pass at once, outside the daily
   budget, like Update now. A unit with more material than one pass continues on
   Update now or the daily run. The banner says how it went, for example "Rebuilt: 6
   new cards, 4 kept" or "Rebuilding, next try at 3:00 pm". No browser dialogs; the
   button is safe to tap twice (a second tap mid-rebuild only runs the next pass).

## Out of scope

- A screen for restoring hidden cards.
- Changing the practice-test rebuild (already done by `TEST_RULES`).
- Tightening the plan-question regex.

## Cost

No change to page draw cost. One AI call per unit chunk, once per unit, counted against
the daily budget unless tapped. No new tables; one unit field and one material-meta key.

## Tests

- A unit with `card_rules` missing gets a rebuild started by `run_daily`; a unit at
  `CARD_RULES` does not.
- Rebuild with a fake model that returns one old front and two new ones: the old card
  keeps its id and review row, the other old cards are hidden, two cards are added.
- Rebuild across two input chunks: nothing is hidden and no section is removed until the
  last chunk; then untouched old sections are gone.
- The new instruction text reaches the model for changed cards.
- The rebuild endpoint checks ownership, runs in the foreground and does not count
  against the daily cap.
- The button renders on the unit page and shows the result banner.
