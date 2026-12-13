# Background bakes, Draft and Publish

Three owner asks, one build, landed in three pieces in this order.

## Piece 1: bakes survive an unfocused or hidden editor

**Cause.** The lease heartbeat is a main-thread `setInterval` (20 s) and the client gives up at 40 s. Chrome throttles hidden-tab timers to about once a minute, so the client declares the lease lost even though the server still holds it. The bake's idle wait also leans on `requestIdleCallback`/`requestAnimationFrame`, and the retry path deliberately parks a bake after 60 s hidden.

**Fix.**
- The heartbeat moves to a small dedicated Worker. Worker timers are not intensively throttled.
- The client trusts the server: every page, grid and manifest write already renews the lease. A late heartbeat is no longer fatal on its own. Only a 409 (another desk took it) or a 401 stops the bake.
- Bake steps yield through a Worker-posted message, not rAF/idle callbacks, so GPU steps keep running while the tab is hidden.
- A hidden tab no longer parks a failed bake for a person. Retries keep their backoff.
- An interrupted bake resumes from the last finished light; it does not start over.

**You can:** press Bake, switch windows or tabs, and come back to a finished bake.
**Check:** a live run with the editor tab hidden for 15 minutes finishes, and the lease holds throughout.

## Piece 2: Draft, Preview, Publish

- The editor always works on the **draft**: the latest round, exactly as today.
- The house store gains a **published** pointer to one round. On first start it is set to the current round, so nothing changes visually on upgrade.
- Everything outside the editor reads **published**: the twin viewer, wall panels, the glance, HA room links and Argyle's house reads. Argyle and director *edits* go to the draft.
- **Preview** opens the viewer on the draft, for parents only, with a "Preview" badge. It never changes what anyone else sees.
- **Publish** (editor button):
  - If the draft's lighting is already baked, published moves to the draft at once.
  - If not, Publish bakes first and then swaps in one step, once the bake is complete. Until then the live twin keeps the old house and its lighting.
  - An edit during that bake cancels the pending publish, and the editor says so.
- **Kept safe.** History pruning never drops the published round. Bake pruning always keeps the published house's bake as well as the draft's.
- **Revert** works on the draft. A separate "Back to published" puts the draft back to the published round.

**You can:** keep editing all day while the live twin stays as it was, check your work in Preview, and Publish when ready.

## Piece 3: background bake runner on the PC

The add-on VM has no GPU, so the bake stays on the PC's GPU, but leaves the editor.

- **Server bake queue.** Bake (and Publish) enqueue a job: the round, its key and who asked. A newer job for the draft replaces an older queued one. The editor shows the job's progress and can cancel it.
- **Runner page.** It builds the queued round the way the viewer does and runs the same `baker.js` with piece 1's lease and yields. Then it uploads, and Publish swaps.
- **Runner process.** Headless Chrome (GPU on) on the PC, started at logon by a Scheduled Task. It uses a parent-scoped **runner token** made once on the admin page. The editor tab can close.
- **Fallback.** With no runner connected, the editor says so and offers to bake in this tab (piece 1's path).
- **One-time setup, named up front.** Make the runner token on the admin page and run the install script once on the PC. I will check it end to end on the live app.

**You can:** press Publish, close the browser, and find the live twin updated when the bake is done.

## Cost

- Pieces 1 and 2 add no draws, programs or texture units.
- The runner adds one headless Chrome process on the PC while a job runs. It idles at one small poll every 10 s.
- Bake time is unchanged, about 9 to 14 minutes on the house.
