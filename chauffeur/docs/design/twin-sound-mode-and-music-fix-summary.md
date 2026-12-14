# Sound mode + music fix: approval summary

Full design: `docs/design/twin-sound-mode-and-music-fix.md`.

**Piece 1: Sound in the mode bar.** You can turn sound on and off from a speaker icon in the mode bar. Volume, Music on/off and the music status sit in Sound's section of the Legend card.
- Modes can now carry their own settings in their Legend section, not just a key. Sound is the first to use it, and later modes can do the same.
- Sound stays out of **All** and **solo**. Those change what you see and never start audio, so a wall panel can't get loud because someone pressed All. Sound is still off per device until someone turns it on.
- The corner control goes away. Everything it did moves to the Sound section.
- No GPU cost.

**Piece 2: room music that keeps playing.** Reading the code turns up five ways the music drops:
1. Music stops as soon as the room is too quiet to hear in the mix, for example in the overview or while orbiting. Coming back means a full restart.
2. A start that takes over 5 s counts as refused, and refused stops the twin's music. That gives a play-a-little, stop, retry loop, which fits the ~15 s cut-out.
3. The check every 10 s re-seeks whenever the twin is more than 2 s off the room. Each seek restarts the stream.
4. A song change runs the whole start again, so it hits fault 2.
5. The audio tap is never re-checked, and the Sendspin player's own audio context can sit suspended. A tab switch resets everything, which is why switching tabs sometimes helps.

**Measure first.** A browser job runs the real viewer against your Music Assistant, with a level meter on the twin's music. It logs every call and state, so the fixes target what it confirms. The "room" is a silent stand-in player. **Nothing plays on a speaker in the house.**

**Expected fixes:**
- Fade out instead of stopping, and stop only after 30 s out of the mix.
- A slow start counts as pending, with up to 15 s allowed.
- Re-seek only when drift is over 5 s.
- A song change swaps the track without stopping first.
- The audio tap is re-checked, and the status says "Buffering..." when the room plays but the twin is silent.

**Pass, measured live:**
- Audio within 5 s of the room starting.
- 10 minutes with no gap over 0.5 s.
- Each of 3 song changes back within 5 s.
- Orbiting to the overview and back doesn't cut it.
- The tab comes back within 5 s.

You get the numbers and a clip.

**Order:** piece 1 first (small, quick). Piece 2's diagnosis starts as soon as piece 1 is in review.
