# Roofs clip, dormers open: approval summary

Full design: docs/design/roofs-clip-and-dormers-open.md

**What's wrong (found on your house)**
- **Posts:** a post takes its height from one roof sample at its centre. On your front porch gable, the 1 ft posts near the eave drop past the tuck on their outer half and poke through the roof.
- **Roof corner:** the dormer's side wall is cut against its own parent roof only. At the eave line its front-bottom corner hangs below that roof, over the lower front roof.
- **Dormers:** on purpose last time, a dormer is outside-only. The roof and the room's ceiling stay closed under it.

**The rule (yours)**
A roof is solid. Nothing under a roof shows above its underside. Nothing standing on a roof shows below its top. Chimneys, flues, vents and a dormer's own walls are the only things allowed through. This holds however a piece got its height.

**Fix**
1. **One roof clip pass** for posts, beams, screens, walls and trim, built on the same clipper the dormers use today. Posts follow the slope over their whole footprint. Your stored posts and walls never move; only what's drawn changes.
2. **Dormers open into the room.** The parent roof and the room's ceiling get an opening inside the dormer. The dormer's side walls and front show inside with the room's wall finish. Its roof underside becomes the ceiling there. Its windows show from inside. Over an attic, it opens into the attic. No new setting.

**Proof**
- A probe that looks down every roof face on your house and on made-up houses (porches under gable, hip and shed roofs; posts at eave, hip and valley; dormers at the eave, mid-slope and across a hip). It must find nothing poking through.
- A dormer test: every dormer opens its roof and ceiling, and the opening is sealed with no gaps.
- Before/after pictures, checked by me. Pictures in chat use made-up houses only.

**Cost:** no new shaders, textures or draws. Triangles about flat. Rebuild time is measured before and after. One lighting rebake for a house with a dormer.

**Pieces**
1. **Roofs clip what's under them:** posts and the dormer corner come out clean.
2. **Dormers open into rooms:** stand in the room and look up into the dormer.

**Split:** Codex builds both, test-first. Gemini reviews each. I write the shared clipper's interface and the probe first, then check the looks.
