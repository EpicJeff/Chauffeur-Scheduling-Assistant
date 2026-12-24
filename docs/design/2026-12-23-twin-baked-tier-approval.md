# Baked tier: for your approval

Full design: `docs/design/2026-12-23-twin-baked-tier.md`

**What you get:** a new Baked quality tier for the wall panel. It should look close to High and run at 30 frames a second. Time of day and your Home Assistant lamps stay live. High, Medium and Low all stay.

## How it works

- **The PC does the lighting.** It bakes every lamp with its bounce, the sky, bounced sun and contact shadow, each as its own layer.
- **The panel adds the layers into one light texture**, only when a lamp, the sun or the weather changes. Dimming and lamp colour stay live.
- **Sharp sun shadows** are drawn into that texture as the sun moves, never while you orbit.
- **Fine detail and reflections** go only on floors, counters, glass and water. The panel can't afford them everywhere.

**What will still differ from High:** bumps on plain surfaces won't react to lamps, reflections won't show moving things, and sun shadows will be a little softer.

## The rule for go or no-go

Your panel takes 586 ms a frame on Low today. The budget is 33 ms, with 250k triangles and 150 draws. My estimate is about 27 ms, added up from separate tests on your panel, so it could be off by 10 ms or more.

Measured on your panel, with your house:

- **33 ms or better:** go.
- **33 to 50 ms:** you decide, with the pictures.
- **Over 50 ms:** stop.

## Three pieces, each landing when it is ready

1. **Lighter models.** For each model and detail level you choose how it is reduced: Careful (today's), Merge first or Crude. You see the result beside the full model. You also set texture resolution per model, or per placed copy. Nothing changes on a model until you change it. Low gets faster as soon as you use it.
2. **Proof on your house.** You can pick Baked on the panel and compare it with High and Low by day, dusk and night. It is off by default. Your go or no-go follows.
3. **The full tier.** Baked covers everything in the twin, and weak devices pick it automatically.

## Which baker

Before the proof, I test our own baker against Blender Cycles on one room and one outside corner. Your rule decides: Cycles wins if it looks better in the same time or less. If it looks no better and is slower, we keep ours. Anything in between comes to you. If Cycles wins, only a PC with Blender can make a baked house.

## Bake time goal

5 minutes for the whole house and 30 seconds after moving one lamp. Today it is 6 min 37 s and 4 min 23 s, without sky or bounce. The new light adds work, so this goal may not be met. The baker test will show the real figure.

## Still to be proven

- How long a lamp takes to show fully after you switch it. The lamp's own glow changes at once.
- Whether crudely reduced models look right.
- Where about 0.48M of the panel's 1.67M triangles come from.

**Approve** covers the design, the three pieces, the go or no-go rule and the baker test.
