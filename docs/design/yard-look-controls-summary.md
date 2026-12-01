# Yard look controls: approval summary

Full design: `docs/design/yard-look-controls.md`.

**What you get:** a Lawn look card and a Water look card under House materials › Yard. One set per house. Live preview while dragging; one undo step per change. A plan with no settings renders exactly as today.

**Lawn:** type presets (lawn, fine, thick, meadow, tall), random seed, cut (blade height), scale, fuzziness, density, tint + amount, colour variation. Low tier (no blades) gets tint only on its flat lawn; colour variation needs blades.

**Water:** colour, translucency, turbidity, caustics size and intensity, wave intensity and size, flow direction and speed, wind gusts from the weather wind.

**Cost rules:**
- No new textures: water is at 15 of 16 units.
- Water values are packed into two vec4s on the water programs only, and grass gets one vec4. Uniform counts are measured under D3D11.
- No recompile when a slider moves.
- Density never goes above the tier's grass budget, and the card says when the tier is the limit.
- No rebake.

**Not in this build:** per-area looks, new blade geometry or textures, Argyle control.
