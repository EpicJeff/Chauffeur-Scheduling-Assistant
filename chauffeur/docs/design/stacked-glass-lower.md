# Stacked Glass lower, and appliance models that face and size right

Two owner fixes in one build, landed as two pieces.

## Piece 1: Glass lower on stacked uppers

A stacked upper has two tiers: the normal upper cabinet, and a top cabinet from the split line to the ceiling. Today its doors can be **Solid**, **Glass top** or **Glass both**. Real kitchens often glaze the normal upper and keep the top cabinet solid. This adds that case.

- A new choice, **Glass lower**, in the stacked upper's Doors list. The list becomes Solid / Glass lower / Glass top / Glass both.
- With Glass lower, the normal upper tier has glass doors and the top tier has the run's solid door style. On a glass-styled run, the top tier is shaker, as Solid already is.
- Tall elements (oven tower, pantry, wine column) have no upper tier below their topper. They keep the three current choices. The editor hides Glass lower for them, and the server refuses it with a plain message.
- Argyle takes `upper.glass: lower`, and its tool text describes it. Built-in runs get the same choice.
- Record: `upper.glass` gains `lower`, mirrored in the Python and JS validators. Bake: the run record is already in the geometry key, and any `upper.glass` already adds `+stacked-tall-glass-1`, so no new marker is needed.
- Cost: no new draw calls, and the triangle count stays about the same.
- Demo: the stacked kitchen shot gets one Glass lower cabinet.

**What the owner can do once it lands:** set glass upper doors under a solid stacked cabinet, as in the real kitchen.

## Piece 2: appliance models in runs face the room at their real size

**Problem.** A Library model in a run slot (fridge, microwave, range, sink, faucet) comes out turned 90 degrees and too small. Turning or sizing it in the Library doesn't help. The same model on a porch fireplace places correctly.

**Cause.** The two paths place models differently:
- The porch fireplace path orients the model by its mount anchor (or, failing that, the back mount derived from the Library turn), through `mountTransform`.
- The run slot fit (`boxFit` in `buildFireplaceModel`) skips the anchor. It assumes the model's front is +Z, as authored.
- The run fit also scales the model uniformly to the smallest of width, height and depth. A real fridge is deeper than the 24 in slot, so the depth limit shrinks the whole model. Size set in the Library is lost.

**Fix.**
- **Orientation.** The run fit orients the model with the same mount rules as the porch path: the model's mount anchor if it has one, otherwise the Library turn. Its back faces the wall and its front faces the room, on the island's reflected front as well. A model that looks right on a porch looks right in a run.
- **Size.** The model draws at its real size: the Library size when it is set, otherwise the file's own metres.
  - It shrinks only if it is wider or taller than its slot, and keeps its proportions when it does. It never stretches.
  - Depth never shrinks it. A deep model stands proud of the counter front, as the fridge already does.
  - The existing front rules stay: a bare fridge sits flush when shallow, and other fixtures keep the box front.
- **Placement in the slot.** Centred across the slot width. It stands on the slot floor, or on the existing minimum-top rule for microwaves over ranges.
- **Fit note.** When a model is shrunk to fit, the run's fit list says so, with the element name: "Fridge model is 38 in wide; shrunk to the 36 in slot."
- **Bake.** A marker `+run-model-mount-1` re-bakes runs that hold models.
- **Cost.** No new draws or triangles. The placement transform changes, not the meshes.

**Checks.**
- A node test with an invented model turned 90 degrees in the Library, and one with a mount anchor, in a fridge, a range and a microwave slot, on a wall run and an island. Each asserts the front faces the room, the real size, and the shrink case.
- The porch fireplace placement stays unchanged (existing pins).
- Before/after shots on a demo kitchen.

**What the owner can do once it lands:** drop their own fridge, range and microwave models into runs and have them face out at the size set in the Library.

## Pieces

1. Glass lower (small; lands as soon as it is reviewed).
2. Appliance models face and size right.
