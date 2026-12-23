# Bake lighting: always works, and much faster

First work to land from the baked-tier build. It changes today's bake only. The look, the stored bake format and the panel are unchanged.

## What is wrong

**1. The press that does nothing (reproduced).** On a test house: bake, move a building, bake, undo the move, bake. The third press showed Queued, Starting, then "Lighting out of date" again after 17 seconds. So did the fourth.

- The PC already held a finished bake for that exact house, so it had nothing to do and reported success.
- The editor always judges the most recently written bake, which belonged to the other version of the house. It kept saying "out of date", and nothing told you why.
- Undo, or any edit that returns the house to a version already baked, triggers it.

**2. Failures are easy to miss.** A failed PC job leaves its reason only in the current view's controls. If the view rebuilds, the reason is lost.

**3. Possible second cause, from reading the code, not reproduced.** The PC page can report "finished" before it has marked an existing bake as belonging to the newest edit.

**4. "Re-bake all" bakes everything twice** when the house is out of date.

**5. One pass took 19 minutes** on a copy of your house, without your imported models.

## Piece 1: Bake lighting always does something you can see

- The editor uses the finished bake that matches the current house, and falls back to the newest one only when none matches.
- The PC reports finished only once the bake is marked as belonging to the current house.
- Every press ends with a plain result that stays until the next press or edit: baked N lamps, already up to date, cancelled, or failed and why.
- "Re-bake all" bakes each lamp once.

**You can then:** press Bake after any edit or undo and trust the answer. Re-bake all takes about half as long on an out-of-date house.

## Piece 2: a faster bake

| Change | Share of lamp time it targets |
|---|---|
| Save each lamp's raw result as soon as it is done. Compress each shared page in the background, with several encoders at once, instead of recompressing it for every lamp | 44% |
| No idle waiting on the PC runner; baking in the editor tab still yields to you | 19% |
| Build the bake scene once per lamp, not once per page | 5% |
| Fewer reads of stored pages, and no display reload after each lamp | about 9% |
| Stop drawing the runner's hidden Max view during a bake | overlaps the others; to be measured |

- **Interruptions:** a stopped bake loses at most the lamp in progress, as today. Compressing a page takes about 1,120 ms and saving the compressed page about 35 ms (measured, 678 and 674 pages), so saving never needed to wait. The raw save is still to be measured. (Changed after approval, on the owner's question; the approved version could lose up to a minute.)
- **Goal:** 5 minutes for the full house and 30 seconds after moving one lamp. This is a goal, not a promise. I will report the measured time with your models included before it lands.

**You can then:** re-bake the house in minutes.

## Checks

- The reproduction above becomes a test, along with a failed job, a cancelled job, and an edit that does not affect lighting.
- Old and new bakes of the same house are compared page by page. Any visible difference blocks landing.
- Stop a bake halfway, restart it, and confirm the saved lamps are kept.
- Time the full house and a one-lamp move, before and after.

## Not included

Better-looking light, the new baked tier, the baker choice and panel speed stay in the main design, which follows.
