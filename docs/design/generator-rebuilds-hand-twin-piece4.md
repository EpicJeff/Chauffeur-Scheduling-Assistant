# Generator rebuilds the hand-built twin, piece 4: roof pitches from the gable edges

**Problem.** Most of the roof the generator gets wrong has the right place and shape but the wrong pitch. Today the photo step
measures the height of the ridge and works the pitch out from it. A ridge height carries every error of the camera, so the
result is often "too uncertain" and the pitch falls back to a guess by eye.

**The idea.** A gable shows its pitch directly: its two sloped edges. Both lie on one wall plane that the drawings already place,
so most of the camera's error cancels out. No roof height is needed.

**Free trial, on photos already read.** I marked the edges by eye, and the code did the rest. Of seven gables, four matched the
hand twin within half a pitch step, two gave a clear pitch that differs from it, and one was refused because its two sides disagreed.
With the measured pitches the roof score of one saved rebuild goes from .55 to .73 against the hand twin as it is, and to .90 if the
main roof there takes the pitch the photos show. A second saved rebuild starts with a wrong roof layout and only reaches .61.

**What changes**
1. **The read.** For each gable a photo shows, the model also marks the two sloped edges: the peak and both lower ends. It still
   gives no feet and no slope.
2. **The camera.** The roof uses the camera the window step solved for that photo when there is one. It rests on many more marks
   than the roof's own. Without one, today's roof camera is used.
3. **The pitch.** Each sloped edge gives a pitch on its wall plane. The two sides must agree, and photos are combined by their
   error. A clear result is rounded to the nearest whole pitch, or to the half when it falls between two.
4. **When it is refused.** A wall seen too much from the side, two sides that disagree, or one side alone with no second photo or
   ridge height to confirm it. Then today's result stays, with a flag. The trial had one case that looked precise and was
   nonsense, so this check is tested first.
5. **The form.** A gable's sloped edges at one end of a roof prove that end is a gable, not a hip. Edges that run unbroken over two
   blocks count as evidence for one roof over both, under the rules that exist today.
6. **The ridge height** stays as a check. If it clearly disagrees with the measured pitch, the roof is flagged.

**What wins.** Hand edits first, then a pitch printed on the drawings, then the gable edges, then the ridge height, then today's
estimate.

**What it will not do.** Roofs with no gable in any photo stay estimated. A photo whose camera cannot be solved adds nothing; in
the trial that left one side wing unmeasured. A wrong roof layout from the drawings is only fixed where point 5 applies.

**What to expect.** Main house roof about .7 against the hand twin as it stands, about .85 to .90 where the photos and the hand twin
agree on the main pitch. The bar is .90. The model's marks may be rougher than mine, so the first paid read decides: if its
pitches are off by more than one step, I stop and report before building the rest.

**Cost.** The roof read stays one paid read per house with photos, about $0.25. Testing: at most $1.00, inside the approved $40.
Nothing at runtime: no viewer change, no extra draws or triangles.

**Tests.** Invented houses and cameras: known pitches from 3 to 14, uneven sides, a wall seen edge-on, a hidden end, one side only,
wrong marks, photos that disagree, printed pitches, hand edits, a gable end over a guessed hip, and saved reads without the new marks
(same result as today). Then free replays of the saved rounds, and the scorecard.

**Piece.** One landing. After it, a newly generated house has the pitches its photos show on every gable they show clearly.
