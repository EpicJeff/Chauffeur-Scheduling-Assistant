# Baked on the wall panel: panel test, crash recovery, memory and reflections

Follows `2026-12-23-twin-baked-tier.md`. The owner chose this on 2026-12-28 after Baked failed on the Pi 5 (385 to 4,844 ms a frame, then a white canvas). A cooked house (finished geometry from the bake) is a separate, later build; this work gives it real numbers.

## Known and not known

- Measured on the PC, same house: page memory 1.4 GB on Low and 1.95 GB on Baked after garbage collection, plus 0.27 GB in Baked's tile worker; graphics peak 0.42 and 0.82 GB. Imported models are held several times.
- Reflections: 54 places, 6 faces each, about 14 steps a place, one step a frame, restarted by each lamp change. About 20 s on the PC.
- Not proven: that memory causes the panel's stalls and lost context. The panel test must be able to show this wrong.

## Piece A1: the panel tests itself, and a crash ends on Low

**What the owner can do:** open one address on the panel, wait, and the numbers are saved. No photos. A graphics crash ends in a working Low picture with a true message.

- `?paneltest=1` runs a fixed list of stages and saves after every stage, before and after, so a crash still leaves the last stage's name.
- Stages switch one cost off at a time, so the difference is that cost.
- The app keeps the last 20 runs. The bake runner's credential may read them, so the PC can collect them.
- After a lost context in Baked the viewer goes to Low for the rest of the browser session. It does not try Baked again by itself, because the same load would crash again. Choosing Baked in the quality menu tries again.
- The message names the real reason. "This browser cannot draw baked lighting" stays only for a browser that lacks a needed feature.

## Piece A2: less memory, bounded reflections

**What the owner can do:** use Baked and Low with less memory, and compare a second panel test with the first.

- Source copies of imported models are shared or released once nothing needs them. Editing, taps, late models, rebinding and context restore keep working. Target, same PC measurement: Low at or below 1.0 GB, Baked at or below 1.3 GB. If a target cannot be met, report what holds the rest.
- On a weak graphics chip (the test `pickTier` uses) at most three reflection places are captured after a view or light change: the one holding the camera, then the nearest visible. Other places use the room's flat colour of light, never black. Strong devices keep today's captures.
- `?reflections=panel` forces the panel's limit on a PC, so pictures can be compared.

## Order

A1 lands first and gives the "before" numbers, A2 second. Then the owner's go or no-go uses the approved rule: 33 ms go, 33 to 50 the owner decides, over 50 stop.
