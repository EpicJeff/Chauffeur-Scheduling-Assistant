# Approval summary: Glass lower, and appliance models in runs

Full design: `docs/design/stacked-glass-lower.md`. Two pieces, each landed as soon as it is reviewed.

## Piece 1: Glass lower

- Stacked uppers get a fourth door choice: Solid / **Glass lower** / Glass top / Glass both.
- **Glass lower** puts glass on the normal upper cabinet and leaves the stacked cabinet above it solid.
- Tall elements (oven tower, pantry, wine column) don't offer it, because they have no upper cabinet under their topper.
- Argyle and built-in runs get the same choice. No new draw calls.

## Piece 2: fridge, range and microwave models face the room at real size

- **Cause.** The run slot fit ignores the model's mount anchor and Library turn, so the model comes out 90 degrees off. It also shrinks the whole model to fit the 24 in depth.
- **Fix: orientation.** Runs orient a model with the same rules as the porch fireplace (mount anchor, otherwise the Library turn). Its front faces the room, on islands too.
- **Fix: size.** A model draws at its real size: the Library size, or the file's own size if none is set.
  - It shrinks only when it is wider or taller than its slot, and it never stretches.
  - A deep model stands proud of the counters instead of shrinking.
  - It is centred in its slot and stands on the slot floor. The microwave-over-range rule stays.
- **Fit note.** When a model has to shrink, the fit list names it: "Fridge model is 38 in wide; shrunk to the 36 in slot."
- No new draw calls or triangles. A bake marker re-bakes the affected runs.
- **Checks.** Tests with an invented model that is turned 90 degrees, and one with a mount anchor, in fridge, range and microwave slots, on a wall run and an island. Porch fireplace placement is unchanged. Before/after shots.
