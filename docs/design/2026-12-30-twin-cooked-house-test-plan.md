# Cooked house test: plan

Design: `2026-12-30-twin-cooked-house-test.md` (approved by the owner in the chat, 2026-12-30). One piece. Paths are under `chauffeur/`.

## Shape

A cook is one folder: `cook.json` plus binary files, addressed by the hash of its contents. It is made from a finished Baked view on the PC (`state` of `baked/frame.js`, after the light has settled), and holds:

- **Draws:** each colour and depth batch with only the triangles it really draws, its layer mask, render order, world matrix, and the group it belongs to (building, level, roof) so floors and rooms can be cut open. What Baked still draws through Low is listed too, never dropped silently.
- **Materials:** the inputs `bakedMaterial()` needs (kind, rich, glow, base values, textures, frozen weather and season values). The viewer calls the same function, so the shaders are Baked's own.
- **Plants and lawn:** the instances and cards of `baked/plants.js` with their light values.
- **Light:** the key of the finished light it was made from (lamp layers stay where they are and are not copied), the finished daylight for one fixed time, the reflection captures with their places, the glow items, the sky and exposure values, and the lamps' starting levels.
- **Views:** default overview, orbit limits, and the kitchen camera.

## Tasks

| # | Task | Maker | Files |
|---|---|---|---|
| 70 | Freeze fix: browser check, review, land (piece) | Claude | v2.499.1269 |
| 71 | Contract: cooked file format, reader and writer of the container, limits, tests | Claude | `static/twin/cooked/format.js`, `services/twin_cooked_format.py`, `tests/test_twin_cooked_format_js.py`, `tests/test_twin_cooked_format.py` |
| 72 | Cook writer: batches, materials, textures, plants and lawn | Codex, high | `static/twin/cooked/writer.js`, export hooks in `baked/frame.js`, `baked/plants.js`, `baked/frame_material.js` |
| 73 | Cook writer: finished daylight, reflections, glow, sky, lamp levels | Codex, high | `static/twin/cooked/light_writer.js`, export hooks in `baked/daylight.js`, `reflections.js`, `glow.js` |
| 74 | Cooked viewer: draws the cooked house and live lamps, loads no house builder | Codex, high | `static/twin/cooked/viewer.js`, `static/twin/viewer_start.js`, `templates/house_twin.html`, `twin_tiers.js` |
| 75 | Publish cooks: server store, queue job, PC runner, editor status, whole-version swap | Codex, high | `services/twin_cooked.py`, `twin_bake_queue.py`, `twin_publish.py`, `main.py`, `templates/house_twin_bake_runner.html`, `tools/bake_runner/`, `editor/status_chip.js`, `editor/bake_queue.js` |
| 76 | Panel test on Cooked, with one thing switched off at a time | Codex, medium | `panel_test.js`, `services/twin_panel_tests.py`, `cooked/viewer.js` |
| 77 | High, Baked and Cooked side by side by day and at night; review; land (piece) | Claude, Gemini reviews | |

Order as listed. 72, 73 and 74 come before 75, so a wrong picture is found before any server work.

## Rules and tests that matter

- **Same picture:** Cooked against Baked at the same time, cameras and lamps. Pixel difference is measured, and every visible difference is looked at.
- **Nothing dropped silently:** the writer returns counts (triangles, draws, textures, left-out pieces with the reason). A test compares them with the Baked frame.
- **No house builder:** a test follows the module graph of the Cooked start and fails if `twin_generator.js`, `twin_view.js`, `plan_watch.js`, the imports loader or the editor is reached.
- **One whole version:** the server points to a cook only when every file is there and has the right hash. A stopped or failed cook leaves the last one in use. Two cooks kept.
- **Publish as today:** publishing never waits for the cook and never fails because of it. PC off, no finished light, cancel and a newer publish each have a test.
- **Automatic never picks Cooked.** Low and Baked are unchanged.
- **Cost first:** draws, triangles, shader count, texture memory and cook size are reported for each step, before the owner is asked to run the panel.

## Out of scope

Moving sun, weather, doors, robots, taps, climate, view modes, and baking only what changed. All of them have to be there before Cooked becomes the published house on every screen.
