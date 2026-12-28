# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## Tonal Planner

### After launch

- **Fetch only new workouts.** History is now saved in the browser, and one small request checks for new workouts, but
  a new one still reads the whole history again.
  - The server works out the history from every workout at once and keeps nothing, so either it returns just the new
    sessions and the browser merges them (bests, totals and "last" have to be redone), or the building moves to the
    browser.
  - Tonal lists workout activities oldest first, so asking from the saved count onward returns only new ones. The check
    (`/api/history-check`) already spots deleted or late-synced workouts; reload in full on those.
  - Summaries, the feed and customs are separate lists; work out what each needs.

### Ideas
- **Report each workout's time under tension and density.** Tonal's app shows both on a finished workout's overview.
  - Density is volume per minute of the whole workout: 19,545 lbs over 1:58:09 is Tonal's 165 lbs/min. We already have
    both numbers, so it needs no extra Tonal call.
  - Time under tension: the workout page already shows `activeDuration` as "active" in small print. Check that it
    matches the app's number (20:35 on that same workout); if so, label it properly. If not, Tonal's formatted workout
    summary has a `timeUnderTension`.
  - Tonal's daily metrics also carry `totalTimeUnderTension` and `density` per day, which could feed a trend chart.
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
- **User preferences, if we ever keep them.** First one: whether the scores and weight count up on every load, once per
  workout, or never. The once-per-workout logic is already there, switched off (`ONCE_PER_WORKOUT` in `count-up.js`).
- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.

## Getting the word out

- **Advertise Tonal Planner in the Facebook group**, once it's deployed and public.
