# Cooked house: a first test on the wall panel

**Question it answers:** can the panel draw the Baked look fast enough when it no longer builds the house? Baked has never drawn a measured frame there. This replaces the waiting Baked and Low panel runs.

## What you do

1. In the editor, press **Publish**. There is no separate cook button.
2. On the panel, open the normal viewer and pick **Cooked** under quality. It loads only the cooked house. The panel test runs on it as on Baked and Low.

You can orbit the house and switch its lamps in the picture. In this test that does not switch your real lamps.

## What Publish does

- **The end state:** Publish cooks the house, and the cooked house is the published house on every screen.
- **In this test:** Publish puts the house live as it does today. The PC then bakes the finished light if it is out of date, cooks, and swaps the new cooked house in. The previous one stays up until then. Only a screen set to Cooked shows it, because it does not have moving sun, weather or doors yet.
- **Time:** after a change to the house, the finished light takes about 70 minutes on the PC today. If the light is current, only the cook runs. Progress and Cancel are in the editor, and a newer Publish replaces a running one. Making this fast is already planned, and has to happen before cooked becomes the published house everywhere.
- **First time:** Publish is offered when there is no cooked house yet, even with no edits waiting.
- **PC off or not connected:** publishing works as today, and the editor says the cooked house is older.

If the test is a stop, the cook step and the Cooked choice come out again.

## How it works

- **Cooking saves what Baked already draws.** On the PC, Baked merges the house into finished batches. The cook writes those batches, their textures and their light positions to files. Hidden and unused parts are left out.
- **The same Baked shaders and light.** No look is removed for this test. Cooked uses Baked's own material and light code, so it is real code we keep, not a copy.
- **The normal viewer decides first.** With Cooked picked, it does not load the house generator, the plan, imported models or the editor. With anything else picked, it works as today.
- **Always one whole version.** Cooked shows the last finished cook, never a mix. The viewer says when the published house is newer.
- **Lamps stay live.** The viewer adds up the baked lamp layers itself, as Baked does. Daylight comes finished from the PC for one fixed time, so moving sun is not part of this test.

## One scene: the whole house and lot

The cook saves everything the default overview draws, with the lawn, trees and plants, plus the main floor's rooms and furniture for the views inside. One run on the panel gives the answer.

There is no smaller floor test first. A fast floor would not prove the overview, because plants and lawn were more than half of Low's graphics time outdoors, so the full test would be needed anyway. Baked already merges the whole scene, so one floor would save only the plant and lawn part of the work.

## What is measured

At the panel's full resolution:

- frame time at rest, while orbiting, and inside a room (kitchen)
- graphics time and script time separately
- load time, memory, draws, triangles, number of shaders and the longest freeze
- time from a lamp switch to finished light

Then the same view again with one thing changed, to show what each part costs: half resolution, no plants and lawn, no furniture, no reflections, no textures.

Before you run it, I compare High, Baked and cooked side by side on the PC, by day and at night. Cooked must match Baked.

## The rule

Your rule stays, for the slowest of the three main views:

- **33 ms or better:** go. The finished cooked house becomes its own build.
- **33 to 50 ms:** you decide, with pictures of what each saving would look like.
- **Over 50 ms:** stop. I show which part costs the time.

Low took 471 seconds to load on the panel. There is no pass mark for load time here, but the number is reported.

## What this test leaves out

Moving sun, weather, doors, robots, taps, climate and other modes. The finished cooked house must keep all of them. Its design has to say how, and you approve that separately. Until then Cooked is only ever picked by hand: Automatic never picks it.

## Pieces

One piece: you can cook your whole house with Publish, pick Cooked in the viewer on the panel and get the numbers.

## Risks

- **It may still be too slow.** Low spends most of its time per pixel. Baked's shader should be much cheaper, but that is not measured on the panel.
- **Shaders may still freeze the load.** Baked made 141 of them, a suspect in its ten minute freeze. The cooked house should need fewer; the panel test counts and times them.
- **Texture memory.** The test uses the sizes Baked uses today and reports the total.
