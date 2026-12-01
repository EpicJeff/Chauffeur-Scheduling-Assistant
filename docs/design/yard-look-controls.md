# Yard look controls (lawn and water)

Twinmotion-style controls for the lawn and the pool water, one set per house.
Owner references: Twinmotion "3D Grass" and "Water" panels.

## Where it lives

- **Data:** `plan.site.look = { lawn: {...}, water: {...} }`. Every field is optional;
  a missing field means today's look, so existing houses render unchanged.
- **Edit path:** one editor op, `set_yard_look` (`{op, part: 'lawn'|'water', values}`),
  handled in `services/twin_model_ops.py` beside the other site ops. It validates
  and clamps each field, writes the house plan, and goes through editor history
  (undo/redo) like any other edit.
- **UI:** House materials › Yard. Under the existing Lawn slot (and the grass type
  choice) a **Lawn look** card; under the Water slot a **Water look** card. Sliders
  show their value; a **Reset** per card clears the fields. Dragging previews live
  (uniforms only); the op is sent on release, so one drag is one history step.
- **Bake:** `site.look` is not in the bake geometry key and nothing here changes
  receiving geometry, so no rebake.

## Lawn look

| Control | Field | Range (default) | How |
|---|---|---|---|
| Type | `type` | `lawn` (today), `fine`, `thick`, `meadow`, `tall` | Preset = starting values for cut, scale, fuzziness, variation. Picking one writes its values; later slider edits stay. |
| Random seed | `seed` | integer (0) | Offsets the clump hash: a different scatter, same density. |
| Cut | `cut` | 0.1–1.0 (0.33 ≈ today's 3.5–4.3 in.) | Blade height. Vertex uniform scale on `grassShape` height. |
| Scale | `scale` | 0.5–2.0 (1.0) | Clump footprint and blade width. Vertex uniform. |
| Fuzziness | `fuzz` | 0–1 (0.5) | Lean and bend spread, tip randomness. Vertex uniform. |
| Density | `density` | 0.25–1.0 (1.0) | Share of clumps kept, through the existing seed threshold. Never raises the tier's clump budget. |
| Tint / amount | `tint`, `tint_amount` | colour, 0–100% (off) | Mixed over the lawn material colour. |
| Colour variation | `variation` | 0–2 (1.0 = today) | Scales the existing patch and per-blade colour spread. |

All lawn fields except Seed and Density are uniforms in the existing grass program.
Seed and Density re-split the grass tiles (CPU, no shader recompile). Low tier has
no blades: only Tint and its amount apply to its flat lawn surface. Colour
variation needs blades; the other lawn fields are disabled with the note
"Blades draw on Medium and above. Tint still applies."

**No blind limits:** Density is a share of the tier's budget. Where the tier's
clump cap already thins the lawn, the card says so.

## Water look

| Control | Field | Range (default) | How |
|---|---|---|---|
| Colour | `color` | colour (water slot colour) | Feeds the existing water tint. |
| Translucency | `clarity` | 0–100% (today) | How far you see into the pool before the colour takes over. |
| Turbidity | `turbidity` | 0–100% (0) | Murk: floor and caustics fade with depth. |
| Caustics size / intensity | `caustics_size`, `caustics` | 0–100% (today) | Scale and gain on the existing caustics. |
| Wave intensity | `waves` | 0–100% (today) | Gain on the nine existing wave trains. |
| Wave size | `wave_size` | 0–100% (today) | Scales wavelength. |
| Flow direction / speed | `flow_dir`, `flow_speed` | 0–360°, 0–100% | Drifts the wave field in one direction. |
| Wind gusts | `gusts` | on/off (off) | Wave intensity follows the weather wind. |

Fountains, jets and the ripple simulation keep working on top of these.

## Performance budget (hard rules)

- **No new samplers** (water is at 15 of 16 with a lightmap).
- **Fragment uniforms:** the heaviest lit program is at 224/224 vectors. Water look
  values go into **two packed vec4s** on the water surface and underwater programs
  only, measured with the uniform census on the owner-house harness (D3D11). If a
  program has no room, pack into existing vectors (for example `waterMotion` to vec4)
  rather than adding.
- **Grass:** one packed vec4 vertex uniform + the existing `grassTint`; triangles
  never above today's per-tier budget.
- **No shader recompile when a slider moves:** values are uniforms, never defines.
- Report: draws, main-pass triangles, program count, fragment vectors and sampler
  count before and after, at the default overview, focus and a pool close-up.

## Out of scope

Per-area looks (one set per house, owner's call). Grass types with new blade
geometry or textures (presets only reshape the current blade). Argyle control of
the look. Weather/seasons logic is unchanged and still layers on top.

## Checks

- Python: op validation, clamping, history step, plan round trip.
- Node: grass uniforms follow `site.look`; Seed/Density re-split tiles; water uniforms
  follow `site.look`; a plan without `look` gives today's values exactly.
- Browser: before/after screenshots (overview, building focus, lawn close-up, pool
  close-up) on demo data, plus the budget numbers above.
