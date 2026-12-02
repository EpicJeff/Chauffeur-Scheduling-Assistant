# Plan: study cards rebuild

Design: `docs/design/study-cards-rebuild.md` (approved 2026-12-02). One task, Codex;
Gemini reviews.

## Task 1: rebuild cards and study sheet once under the current rules (Codex)

Files: `chauffeur/services/study_aids.py`, `chauffeur/services/study_store.py`,
`chauffeur/main.py` (one endpoint), `chauffeur/static/pwa_study.js` (button),
`chauffeur/tests/test_study_aids.py`, `chauffeur/tests/test_study_routes.py`,
`chauffeur/tests/test_study_store.py` if store changes need it.

- `study_store.update_unit` also accepts `card_rules` and `rebuild_sections`.
  New `delete_section(section_id)`.
- `study_aids.CARD_RULES = 2`; `_REBUILD_HASH = 'rebuild'` (never equals a sha256).
- `start_rebuild(unit_id) -> int` (materials marked): for every material with
  `not hidden and readable and text and digested_hash is not None`: `digested_hash =
  'rebuild'`, `chunk_hash = None`, `chunk_at = 0`, `meta.rebuild = True` (kept_cards
  cleared). Sets unit `card_rules = CARD_RULES` and `rebuild_sections` = current section
  ids (merged with any already listed). No AI call.
- `update_unit`: changed-card instruction becomes "keep each front word for word only
  if it is accurate and tests the subject under these rules; otherwise drop it". When a
  material completes, drop `meta.rebuild`. After the material loop, if the unit has
  `rebuild_sections` and no material still carries `meta.rebuild`, delete each listed
  section not rewritten (`update_section`) in any pass of this rebuild, then clear
  `rebuild_sections`. Track rewritten ids by removing them from `rebuild_sections` as
  they are updated. Result gains `kept` (old cards kept).
- `rebuild_unit(unit_id, *, now=None, settings=None)`: `start_rebuild` then
  `update_unit(foreground=True)`; returns the update result plus `rebuilding: True`
  while any material still carries `meta.rebuild`.
- `run_daily`: before collecting pending units, `start_rebuild` each unit whose
  `card_rules` is missing or below `CARD_RULES` (only when the daily pass actually runs).
- `main.py`: `POST /api/study/units/{unit_id}/rebuild`, same ownership and `_study_call`
  shape as `/update`.
- `pwa_study.js`: **Rebuild cards** button beside **Update now**, same busy/error
  pattern; banner "Rebuilt: N new cards, K kept", with ", more next pass" when
  `rebuilding`, or the waiting line with next try time.
- Bump `chauffeur/config.yaml` to 2.499.1028 at the final commit (EM does it).
