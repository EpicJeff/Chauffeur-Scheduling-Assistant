# Bake lighting fails with key-mismatch

## What the owner sees

Bake lighting / Re-bake all lighting in the editor ends with
`key-mismatch: <key>` and the lighting stays out of date. The bake runner
(the Chrome tab that bakes in the background) built a different atlas key from
the one the editor asked it to bake, so it refuses the job.

## What I found

The atlas key hashes the bake geometry. One bake must serve every tier and
every page, so the editor, the runner and every viewer must build the same
bake geometry.

**Confirmed bug: kitchen-run and built-in geometry changes with tier.**
`kitchen_run_geometry.js` sets `high = tier === 'high'`. Only High gets door
reveals and shaker or glass fronts; Max, Medium and Low draw slab doors. The
bake geometry comes from one of two places:

- a copy of the drawn house (default finishes, no editable floor), at the
  page's own tier;
- a neutral rebuild at High (custom finishes, or the editor, which always has
  an editable floor).

So on a house with a kitchen and default finishes, the editor bakes High
geometry while the runner (always Max) and Max viewers copy Max geometry.
Reproduced in Chromium on the demo kitchen: editor `ba41a333…`, runner and viewer
`7fac2221…`; the cabinet batch is 2412 vertices at High and 1260 at Max.
Low and Medium panels get the same miss, so they never load the baked lighting
for such houses. Max also loses the shaker detail it should have.

**Your house: not reproduced yet.** On your Dec 21 export, with stand-in
Library models under your models' ids, the editor (High, Max and default tier),
the viewer and a runner-style mount all compute the same key. Your house has
custom finishes, so every page takes the neutral High rebuild and the tier bug
can't fire. Ruled out: tier, neighbourhood on or off, Library record timing,
the server's cached plan against the round file, and stale runner code (the
files are versioned). The remaining difference is live-only, most likely your
real Library models (anchors, parts, LODs), which the export doesn't carry.

## The fix

1. **Tier-proof bake geometry.** Max keeps High detail (`high` covers High and
   Max) in kitchen runs and built-ins. The copy shortcut is used only when the
   drawn tier builds the same bake geometry as High (High and Max). Low and
   Medium build the neutral rebuild, as custom-finish houses already do.
   Audit every tier branch in house geometry that reaches the bake (door leaves
   too) under the same rule.
2. **A mismatch that names its cause.** The atlas returns a short per-part
   digest list beside the key: the authored plan, generator stamp, room data,
   and one digest per building, level and batch. The runner sends its list
   with the failed job. The editor compares it with its own and says which part
   differs, for example "Bake runner built the Kitchen cabinets on Ground
   differently", and keeps both lists in the job for us. If your failure is
   something else, the next bake attempt tells us exactly where.

## Tests

- Extend `test_twin_bake_tier_key_js.py`: a kitchen run (shaker fronts, an
  appliance) and a built-in must give the same atlas key at Low, Medium, High
  and Max, from both the copy and the neutral path. Fails on main today.
- A live Chromium check on the demo appliance kitchen: editor key equals runner
  key equals viewer key at Low and Max.
- Runner/editor unit tests for the digest list and the cause message.

## Cost

- Max kitchen and built-in fronts get High's reveals and shaker detail: a few
  hundred triangles per run, the same as High today.
- Low and Medium default-finish houses build the neutral house once per bake
  read: similar to the +250 to +719 ms the Low tier fix measured on the desktop.
  The Pi isn't measured yet; I'll measure it on the Low tier panel path.
- No new draws, texture units or shader programs.

## Pieces

One piece. You get working bakes on default-finish kitchens at every tier,
and a mismatch on your house that names its cause.
