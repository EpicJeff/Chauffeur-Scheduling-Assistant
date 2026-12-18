# Turned end pantry and upper fillers (approval summary)

Full design: `run-end-pantry-fillers.md`, in this folder. This is one piece, landing after the appliance model fix.

**Turned end pantry**
- The first or last pantry in a kitchen wall run gets a **Faces: Front / End** choice.
- When it is turned:
  - Its door is on the end face, hinged at the wall, and spans the run's depth.
  - The side facing the room is a finished panel in the door material.
  - A stacked topper turns with it.
- The width you set is its size along the wall, so it can fill a narrow gap.
- Pantries now go down to **6 in** wide (was 12), whichever way they face.
- It is refused anywhere except a run end, and on an end that has a corner.
- Cost: the same draws as a front pantry.

**Upper fillers**
- New upper type **Filler**. It is now the default above a filler element.
- It draws a face strip in the upper door material from the bottom of the uppers to their top. Beside a stacked upper, it goes to the ceiling.
- Any open side gets a return to the wall.
- Fluted fillers stay fluted up top. Crown runs across.
- You can still pick None, Cabinet, Glass, Shelf or Stacked above a filler.
- Existing kitchens whose fillers got a narrow cabinet by default switch to the filler strip and rebake. Any filler where you chose a cabinet yourself keeps it.

**Filler width**
- Fillers go from **1 to 96 in** in kitchens, built-ins and baths. Before, the maximum was 6 in.
- The run's fit check still warns if the run overflows its wall.

**Island end cabinets** (added 2026-12-18)
- A Cabinet or Shelves island end no longer makes the island longer.
- It sits behind the front run, inside the island's length, and fills the back zone out to the counter's back edge.
- It still faces out of the end.
- If there is less than 9 in behind the front run, the end draws as a panel and a fit warning says why.

Approved by the owner in chat on 2026-12-18 ("Those look fine"). The island ends section was added at the owner's request.

**Hutch** (added 2026-12-18 at the owner's request)
- Hutch becomes an On/Off option on a Base element under a Cabinet, Glass or Stacked upper.
- The upper draws exactly as normal (stacked tiers and glass options included), and a counter cabinet fills from the counter to the upper bottom, flush with the upper front, in the run's door style.
- Existing hutches load as a cabinet upper with Hutch on (stacked beside a stacked neighbour).

**Checks:**
- High and Low geometry tests, editor and Argyle tests.
- A demo kitchen with a 9 in turned pantry and a 3 in fluted filler under a filler upper, shown to you at High and Low.
