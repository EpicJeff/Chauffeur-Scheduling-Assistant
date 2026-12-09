# Argyle live check, then the navigate card

Argyle builds have been judged on unit tests and demo stills. None ran the real model on the real household, so a change that only shows when the model takes the new path (or a narrow condition holds) can land and change nothing on the phone. This build adds a live check first, then fixes the navigate ask with it.

## Piece 1: the live check

**What you can do once it lands:** run one command on the PC and get, for about 20 real spoken asks, the card each one produced on the live app, drawn at phone width, with pass or fail beside each.

- **Check endpoint (server).** A parent-only `POST /api/argyle/check` runs an ask through the same pipeline as the phone's Argyle DM (same source, actor, context, tools, card resolution), but posts nothing to any thread and writes no history. It returns the reply, the card and any phone action, exactly as the phone would have received them. Check mode fails closed: only an allowlist of read and card tools runs; any other tool is recorded with its arguments and answered "not run in check mode", so nothing in the house changes and the check still shows which tool the model chose.
- **Check view (phone page).** Argyle home with `?check=<id>` draws a returned check reply in the compact card with the deployed renderer, so the picture is what the phone shows.
- **Runner (`tools/argyle_live.py`).** Reads `tools/argyle_live_asks.json` (about 20 asks: navigate to an event, navigate to an address, Thursday, drives Friday, chores, dinner, weather, a restaurant onto a board, and so on). Each ask names its expected card kind, parts and phone action. The runner sends each to the live add-on with a parent sign-in token held in a file outside the repo, captures the compact card at 390x844 with Playwright, scores the structure against the expectation, and writes a pass/fail table plus pictures to a dated folder outside Git.
- **Before/after.** `--compare <earlier run>` puts two runs side by side per ask. Every Argyle build runs it before work starts and after the owner updates the add-on.
- **Privacy.** Real household data never enters Git, hub notes or briefs. Captures stay in the local run folder. I post the before/after pictures to this build's chat (which stays on this PC) only because approving this design says yes to that.
- **Nightly drift.** A later piece, not in this build: the runner is built so the hub can schedule it.

## Piece 2: navigate to any destination

**What you can do once it lands:** "navigate to afterschool academy" (by title, by the event's address, or any plain address) gives the place card (title, when, static map, drive time, Go), not the bare button.

- An address target that matches one upcoming visible event's location (normalised: case, punctuation, spacing, a leading or trailing part like the city) counts as that event, in both `phone_actions.build` and `handle_open_on_phone`.
- A target that is no event gets a place card too: header is the place, body is drive time from home and the static map, button is Go. The map and drive time are keyed by a short server-side place id, so no client address is ever trusted. With Mapbox off, the existing drawn placeholder shows.
- Unit tests for each path, then the live check: ask #1 must flip from button to place card on the live app.

## Order and deploy

Piece 1 lands, you update the add-on (Check for updates, rebuild), I take the **before** run. Piece 2 lands, you update again, I take the **after** run and post both. The build is done only when the navigate asks pass live.

## Cost

Each live run is about 20 model turns on the live model pool, a few cents, no Mapbox calls beyond the asks that draw a map.
