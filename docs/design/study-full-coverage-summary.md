# Study aids cover everything (summary)

Full design: `study-full-coverage.md`.

**Point list = coverage map.** The AI reads all of a unit's material in
30,000-character chunks, so nothing is cut off. It lists every point the
material covers: one fact or idea per point, grouped under topics. Changed
material is outlined again, and a point whose wording matches keeps its id.
Points from material past the taught line wait in Coming up.

**Built against the list.** For each point, the next AI call writes:

- a sheet bullet;
- 1 to 3 flashcards;
- 1 to 2 pool questions, recall plus "why" wherever there is a reason or
  effect.

Code checks that every point has at least a bullet, a card and a question.
Gaps go back for one more try, and a point still missing after two tries is
marked "not covered". The study sheet becomes one section per topic. The cap
of 8 cards per item and 120 per unit is replaced by the point rule.

**Practice tests are draws.** Each tap of **New practice test** draws 15
questions from the pool of taught points, done in code and instant, with no
AI call. If the pool has fewer than 15, the test uses all of them. The draw:

- takes topics in turn, so every topic is hit before any topic repeats;
- prefers questions the student hasn't seen, then ones they got wrong, then
  the oldest seen;
- never repeats the previous set when the pool has more than 15 questions.

Results, retrying missed questions and history all keep working. Old tests
and their attempts stay readable.

**Covers line.** The sheet, the flashcards and each practice test show
"Covers: topic, topic, ..., 1 gap". Tapping it lists the points per topic and
names any gaps. The unit page shows "42 points, all covered".

**AI allowance.** A new unit needs about 2 to 6 calls instead of 1 to 2.
The default automatic allowance goes from 6 to 20 calls a day, and the
30-a-day upper limit is removed, so you can set any number. Soonest test
first, quiet days use none, and a value you have already set is kept.

**Switch-over.** Every unit rebuilds once through the existing rebuild path.
A card kept word for word keeps its review progress.

**Out of scope:** editing points or cards by hand, state standards, and the
wall panel.
