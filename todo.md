# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## Tonal Planner

### After launch

- **Migrate from SQLite to MySQL**, and possibly let a single deploy use either, based on config.

### Bugs
- **Sets that weren't done show as zero reps or "timed".** When no reps were performed, leave the set's cells empty.
  Example: https://tonalplanner.fit/workouts/2ad98842-292d-4a11-8361-373d79282862, Pullover Crunch sets 2 and 3
  show "025s" with no weight or volume. The workout page (`workout.html`) prints the 0 right against the target
  seconds, and the movement page (`movement.js`) says "timed" for any set with no reps. Watch out for timed sets
  that were done but log no reps (Burpee, just above it: "025s"): keep those and show just "25s", without the 0.
- **Off-machine movements show weight, volume and a 1RM they don't have.** Burpee in the same workout shows 5.0 lbs,
  volume 309 a set and a 1RM of 5.0. Tonal's catalog marks it off the machine; the numbers come from Tonal, not our
  math, and look like a stand-in: 5 lbs, and volume at a fixed rate of about 12.4 lbs a second (247 for 20s, 309
  for 25s, 371 for 30s). Tonal mostly leaves it out of its own workout total (82 of 104 workouts checked), but we
  add it to the movement, block, body-area and Balance volumes. Fix: for movements with `onMachine` false, leave
  weight, volume and 1RM empty and out of our sums, PRs and suggested weights. Check first: a few old off-machine
  sets have other weights (15-20 lbs), and 20 of those 104 totals matched neither way.

### Ideas
- **Custom builder: per-movement notes (or names).** Tested 2026-12-21 with "custom description test" on Caleb's
  account: Tonal keeps text put in a set row's `description` and returns it when the custom is read back. The Tonal
  app shows that text **in place of the movement's name** in the workout's block list, and the header caption shows
  "<text> - <movement name>" (cut short). So it works more like a custom name for that movement in that workout
  than a note: short text, set on every set of the movement. Empty in every Tonal workout and custom seen so far.
  Not yet checked: what the Tonal screen shows during the set itself.
- **Custom moves (not needed for the MVP release).** Support Tonal's custom moves, which are probably what the set
  `description` above is for: a movement shown under your own name. Find out how Tonal stores and shows them
  (in the app and on the machine), then let the builder make, show and edit them, and have Plan mode show the
  custom name with the real movement alongside.
- **Custom builder: more than one saved custom.** Today there's one draft per browser; keeping several needs
  server storage, which is a new decision.
- **Custom builder: highlight setup changes (maybe, only if it becomes a pain point).** Mark where the arm angle or
  attachment changes from one movement to the next in a block, so machine changes stand out.
- **Timed sets: a seconds-to-reps chart.** Tonal stores no rep goal for timed sets on strength movements
  (`durationBasedRepGoal` is 0 on every one seen), and what you actually did isn't what Tonal wanted. Caleb will
  note the weight Tonal suggests for timed sets during live sessions and build his own chart of time to reps per
  movement; later, use it in Plan Workout to show a weight for timed sets.
- **A strength score based on worldwide averages.** A new score, separate from Tonal's Strength Score, that rates
  your lifts against published worldwide statistical averages rather than against Tonal members.
- **Strength analysis by age and gender.** Compare your strength with people of the same age and gender.
- **Show the weight Tonal will suggest next time.** Find out whether Tonal's API gives the weight it plans to suggest
  for a movement before the workout starts, and if so show it in Plan Workout beside 1RM and Last. Example
  (2026-12-25): Tonal suggested 16 lbs, and was right, on a movement where our 1RM weight was 10 and Last was 6. If there's no such call, look at what could explain the jump (recent strength gains on
  related movements, for one).
- **Animate the strength score when it changes.** On landing on the dashboard or the Strength page, count each score
  that changed since the last workout up or down to its new value, one point at a time: green going up, red going
  down. If it went up, play a short run of happy, rising notes in step with the count. Do this for all four numbers
  (overall, upper, lower, core). To work out: browsers can block sound until you've clicked on the page, so the
  notes may not always play on landing; and whether it runs on every visit or once per new workout.
- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.

## Getting the word out

- **Advertise Tonal Planner in the Facebook group**, once it's deployed and public.
