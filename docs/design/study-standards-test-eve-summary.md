# Test-eve check and grade standards: summary for approval

Full design: `study-standards-test-eve.md`. Two pieces, each landing on its own.
Graded tests are not in this approval: they wait on the Canvas check.

**Piece 1: test-eve check.**
- Two School-page settings: start the check **1 to 7 evenings before** a test
  (default 1), and **3 to 15 questions** in a short review (default 5).
- Each parent's evening brief gets a "Tests coming up" block, one line per
  kid test: practice done (best and last score), up to 3 shaky topics, or
  "no practice yet" with cards known.
- **Send short review** on the brief card: a review drawn in code (no AI
  call), shaky topics first, lands on the kid's My Day and in their DM,
  respecting kid quiet hours. Results count as practice.
- The same lines and buttons sit at the top of the kid's School tab; the kid
  can start a short review themselves; Argyle can read the check and send one.

**Piece 2: grade standards.**
- Grade per kid (moves up at the school-year start, editable), state once for
  the household, subject per class (guessed from the name, editable).
- Prompts are told grade, state and subject, so wording and difficulty fit.
- Standards per class: with an API key set, looked up from the Common
  Standards Project (one match used, several offered as a pick). No key, no
  match, or the parent prefers it: **Add standards link** on the class, one
  link per class, read like other material.
- Each unit shows the standards it covers; a parent can remove one.
- A thin unit (under 8 points or 1,500 characters taught) gets extra points
  from its matched standards, tagged "from the standard", retired when real
  material covers them.
- Cost: 1 automatic AI call per unit for matching, inside the daily allowance.
  Reading a link is a tapped action. No forced rebuild of existing cards.
