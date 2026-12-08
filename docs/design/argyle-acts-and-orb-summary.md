# Argyle solves what it has no tool for, no zoom, glass orb (summary)

Full design: [argyle-acts-and-orb.md](argyle-acts-and-orb.md). Three pieces, landed in order.

**1. No zoom when typing to Argyle.** iOS zooms inputs under 16px; the ask
field is 15px. Every Argyle text field (and any other PWA input under 16px)
goes to 16px. Pinch zoom stays.

**2. Argyle solves asks it has no tool for.** Why it gives up today:
- The only prompt rule for unfamiliar asks says "report a gap". Nothing says
  "combine what you have"; `compose_card` is offered but never encouraged.
- Chat runs on the light model with ~125 tools pasted in. Light models match
  one tool; they rarely plan a chain.
- No general hands: nothing can open a route, a call or a text.
- No measurement of how often it composes vs gives up.

The fix:
- **a. Measure first.** ~40 asks with no tool where the data exists, on a demo
  household with the real model. Scored solved / composed / gave up / wrong,
  before and after each change.
- **b. Solve-it rule** replaces the give-up rule: find the facts with reads,
  deliver with the nearest general output (answer, composed card, app card,
  phone action). Gap only after that, recording what was tried.
- **c. Escalate give-ups.** A turn that ends in "cannot" reruns once on the
  stronger model with a short plan step. Only give-up turns pay; each one is
  logged with its outcome.
- **d. General hands: `open_on_phone`** (route, call, text, link). The server
  builds every URL; the model never writes one. Each person picks Google Maps
  (default), Apple Maps or Waze in their profile. One tap opens it. Event
  details get a matching Directions button.

**3. Glass fluid orb.** The v3 one-look lavender orb, rebuilt from saved clips
and notes, shown to you before it goes in. Idle, listening, thinking and
speaking states. One draw, no textures. **Cost measured first** on PC and Pi:
over 1 ms a frame or 50 ms compile means that device gets a still.

**Makers:** 1 me, Codex review. 2 eval and rules me; phone actions, setting
and button Codex; Gemini review. 3 Gemini, Codex review, my look check.
