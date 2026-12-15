# Every spotlight lights the twin

Bug fix. Owner report 2026-12-15: only a few spotlights show light in the twin.

## How spots reach the screen today

- **Live pool.** Real three.js SpotLights, capped per tier: Low 1, Medium 2, High 4, Max 6. The nearest spots to the camera target win the slots.
- **Bake.** Every placed spot is baked (kind 1: a visibility channel per entity, the analytic cone evaluated in the lightmap shader). A spot whose bake is fresh leaves the live pool and is drawn from the bake. So with a fresh bake, every spot should light regardless of the cap.

The house has 8 spots, all ground uplights at 0 ft washing a facade about 2 ft away. "A few lit" matches the live-pool cap (4 on High), which points at the baked spot term coming out dark for these lights rather than at the cap.

## Likely causes, in order

1. The bake's 16 visibility samples sit in a 0.15 ft ball around the source; at 0 ft about half are under the ground, and the ground or the wall base can occlude the rest at grazing angles, so visibility comes out near zero.
2. The spots never turn fresh (key or manifest mismatch), so they stay on the live pool and lose the slot race.
3. The shader's spot axis or cone for a ground-referenced aim point is wrong, so the cone misses the wall.

## Fix

1. Reproduce on a private, isolated copy of the house in real Chromium, full bake on High, and measure per spot: fresh or not, live or baked, wall brightness with and without the live pool.
2. Fix the cause in the bake or the shader so a baked spot matches its live look (same cone, same falloff, within a small tolerance), including a fixture sitting on the ground or on a wall. No change to the tier caps.
3. Pin it with a test: a ground uplight aimed at a wall, baked, lights the wall to within tolerance of the same light live.

## Checks

- Before/after pictures on a demo house with ground uplights (never the real house).
- Every tier: Low, Medium, High show all spots lit after a bake.
- Cost: no new draws, texture units or shader variants; bake time per spot reported.

## Pieces

One piece: the fix.
