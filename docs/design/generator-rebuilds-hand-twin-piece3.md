# Piece 3: storey heights and windows measured from photos

**What you can do once it lands:** regenerate a house and get upper storeys at their real height, and outside windows where the photos show them, at the right size, including ones the drawing read missed.

## Why
Today the generator finds the camera from two or three doors it already knows, then measures one thing at a time. That leaves upper storeys guessed when the drawings print no ceiling heights. Windows keep default sizes when the drawings print none.

The trial solved two front photos together: both cameras, every height and every window at once. Only the drawn wall corners were taken as known. I marked the photos by eye before looking at the hand-built house.

| Main house | Now | Trial | Target |
|---|---|---|---|
| Storey heights right | 1 of 3 | 2 of 3 | 3 of 3 |
| Openings | .50 | .54 | .85 |
| Roof | .53 | .57 | .90 |

- The upper eave came out within 0.2 ft of the hand house. The generator is 1 ft low.
- Measured windows were mostly within 1 ft of the hand house in position, and most heads within 0.3 ft.
- It separated two upper windows the drawing read had merged, and found a missing bay window.
- The trial covered the front and left sides only. The right side and rear should add more.

**It will not fix** rooms, interior walls, interior doors or the attic ceiling. Most of the missing openings are interior, so openings will still miss the target.

## How it works
1. **One new photo read.** For each photo of the house, the model marks drawn wall corners, the floor line, the underside of each eave, and the frame of every outside window and door. It names the wall, not the window.
2. **One solve in code.** All photos of a building are solved together. Every result carries an error. Marks that disagree are dropped, and a photo that does not fit is left out.
3. **Windows are matched in code**, one to one along each wall.

## What a photo may change
- **Storey height:** only when the drawings print none, and the measured error is under 0.35 ft.
- **Window or door size and height:** only when the drawings print no size for it.
- **Window position:** a drawn window moves only when the photo differs by more than the combined error, and by at most 3 ft along the same wall.
- **New window:** added when it is clearly marked on a visible drawn wall and no drawn window fits it. It is flagged for you to check.
- **Nothing is deleted.** A drawn window the photos do not show is flagged.
- **Walls never move.** The drawings stay the truth for walls.
- **Your edits always win.** Anything you placed or changed stays.
- With no usable photos, the result is the same as today.

## Cost
About $0.25 more for each building generated, and a few seconds of solving. Nothing changes in how the twin draws.

## Order of work
1. **Test the read first.** My marks were careful, and the automatic read may be worse. I will run it on your photos up to four times, **at most $1.50** (about $34 of the $40 cap is spent). If its results fall well short of the trial, I stop and tell you before building the rest.
2. Codex builds the solve and the rules, tests first, with invented houses.
3. Free replays of the saved rebuilds, one check on your photos within the same $1.50, review, land.

**Estimate:** 5 hours likely, 10 worst.

Approving this also approves the $1.50 of paid reads.
