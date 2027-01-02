# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## Tonal Planner

### Ideas
- **Chart time under tension and density over time.** Both are on the workout page since 0.3.5. Tonal's daily metrics
  carry `totalTimeUnderTension` and `density` per day, which could feed a trend chart.
- **Finish Aero support (Tonal 2).** 0.3.3 names the five Aero movements (Pull, Mini Pull, Twist, Chop, Lunge) and
  shows each set's resistance level in Plan Workout. Still missing:
  - **Customs:** Aero movements aren't offered in the custom builder and have no + button, because Tonal's movement
    list leaves them out. "Make a custom copy" does copy them in, but they have to be removed before sending. Let them
    be added, with a resistance level and a time per set, and sent to Tonal. First find out whether Tonal accepts them
    in a custom, and how it stores the level (`prescribedResistanceLevel` on its own workouts). pytonal sends
    the same level (5) on every timed set, so choosing one probably needs a pytonal release first.
  - **Finished workouts:** the level isn't shown on the workout page, the movement page or the CSV exports. Check what
    Tonal records for a finished Aero set, and whether the weight, volume and 1RM we show for one mean anything.
  - **Progress:** Aero uses levels, not pounds, so decide what a best or a trend looks like (level, time, or both), and
    how it should count on the Strength, Volume and Balance pages.
  - **New Aero movements:** check that any Tonal adds later show up by name too.
- **Custom builder: per-movement notes (or names).** Tested 2026-12-21 with "custom description test" on Caleb's
  account: Tonal keeps text put in a set row's `description` and returns it when the custom is read back. The Tonal
  app shows that text **in place of the movement's name** in the workout's block list, and the header caption shows
  "<text> - <movement name>" (cut short). So it works more like a custom name for that movement in that workout
  than a note: short text, set on every set of the movement. Empty in every Tonal workout and custom seen so far.
  Not yet checked: what the Tonal screen shows during the set itself.
- **Custom named movements (Tonal's custom moves).** Support Tonal's custom moves, which are probably what the set
  `description` above is for: a movement shown under your own name. Find out how Tonal stores and shows them
  (in the app and on the machine), then let the builder make, show and edit them, and have Plan mode show the
  custom name with the real movement alongside. **First step:** Caleb makes one on his Tonal and does a workout with it,
  then check what comes back: its name, and whether its sets, 1RM and PRs count toward the real movement or separately.
- **Custom builder: more than one saved custom.** Today there's one draft per browser; keeping several needs
  server storage, which is a new decision.
- **Custom builder: highlight setup changes (maybe, only if it becomes a pain point).** Mark where the arm angle or
  attachment changes from one movement to the next in a block, so machine changes stand out.
- **Timed sets: a seconds-to-reps chart.** Tonal stores no rep goal for timed sets on strength movements
  (`durationBasedRepGoal` is 0 on every one seen), and what you actually did isn't what Tonal wanted. Caleb will
  note the weight Tonal suggests for timed sets during live sessions and build his own chart of time to reps per
  movement; later, use it in Plan Workout to show a weight for timed sets.
- **Library: projected volume and set filters.** Show how much each workout in the library should add up to for you,
  and sort and filter by it. For each movement, take your Last lift (your best set from the most recent workout with it),
  turn its 1RM into a weight for each planned set, and add it all up, as Plan Workout does now for one workout.
  - **Sortable columns:** Last volume, volume per minute (total volume mostly puts the longest workouts first), and
    number of working sets.
  - **Filters:** a volume range slider; rep range (only sets of 8 and under, only sets of 12 and over, or a range in
    between); drop sets; weight mode (Smart Flex, Chains, Eccentric); warm-ups; and only workouts whose volume is
    complete.
  - **Partial totals:** a movement you have no history for adds nothing, so mark those workouts and sort them last.
  - **Needs every workout's sets first.** Tonal gives sets, reps and modes only in a workout's own record, one call
    each, so they're saved when someone first opens a workout. Let those build up after the Reddit post; once things
    settle, fetch the rest slowly, once (about 7,250 calls if done today, a bit over 2 hours at one a second). Then
    keep up with new and republished workouts in the daily refresh.
  - **Keep it light:** save a compact form of each workout's sets, and do the math in the browser from the saved history.
- **A strength score based on worldwide averages.** A new score, separate from Tonal's Strength Score, that rates
  your lifts against published worldwide statistical averages rather than against Tonal members.
- **Strength analysis by age and gender.** Compare your strength with people of the same age and gender.
- **User preferences, if we ever keep them.** First one: whether the scores and weight count up on every load, once per
  workout, or never. The once-per-workout logic is already there, switched off (`ONCE_PER_WORKOUT` in `count-up.js`).
- **Movements: sort by how far Last 1RM is below your PR.** The Movements page (`/movements`) shows a percentage next to
  Last 1RM, such as −10%, but the column only sorts by the weight. Let it sort by the percentage too, so the lifts
  furthest from (or closest to) your best come first. Movements at their PR count as 0%, and ones with no last 1RM go last.
- **Movements: filter to ones you haven't done lately.** Show only movements not done in more than 30 days, say, while
  keeping the current sort: sorted by sessions, that's the lifts you do most but have let slide. The When filter does
  the opposite (it counts only sessions inside the window), so this needs its own choice, such as "Not in the last 30
  days", also with 90 days and 12 months. Session counts, volume and 1RMs should stay all-time while it's on.
- **Movements: pick more than one accessory.** The Accessory filter takes one at a time. Let several be picked, such as
  handles and rope, and show movements that use any of them.
- **Movements: filter by on Tonal or off Tonal.** A filter for movements done on the machine or off it, like a pushup.
  The movement data already says which (`onMachine`).
- **Lock the column headers on tall tables.** On tables with many rows and columns, keep the headers in view while you
  scroll down: Movements (`/movements`), Programs (`/programs`), the sessions table on each movement's page, and any
  others like them. The headers are already set to stick (`.data-table thead th` in `site.css`), but it has no effect as
  you scroll the page, probably because each table sits in a box that scrolls sideways. They need to stop below the
  site's own header, and still line up when you scroll sideways on a phone.
- **Programs: which one improved your lifts most.** Requested by u/Dinco_laVache on Reddit (January 1, 2027); reply to
  them there when it's live. The reverse of "What it did for your lifts" on a program's page: compare programs by how
  much your 1RMs went up, both overall and for one movement you pick, such as Bench Press. The first and last 1RM per
  movement are already worked out in `program.js`, one program at a time. To settle: how to combine lifts into one
  overall number (average % change, say), how many sessions or lifts a program needs to count, and what to do about
  programs started after a long break, where getting back to old numbers looks like a big gain.
- **Programs: which one raised your Strength Score most.** Requested by u/Dinco_laVache on Reddit (January 1, 2027);
  reply to them there when it's live. Show the change in Strength Score over each program, and sort by it: overall, and
  perhaps upper, core and lower. The score history (`/api/strength-score`) has a date and workout ID on each entry, so
  it can be matched to a program's sessions. To settle: workouts from outside the program in the same weeks also move
  the score, so either count only the changes from the program's own workouts or say that it's the change over those dates.
- **Calendar: show days of the week as a percentage.** Beside the heat map, each day of the week shows an average such
  as 0.57 workouts a day. Show the share of those days you worked out instead, such as 57% of Mondays. Count days
  trained, not workouts, so two workouts in one day can't push it past 100%. `weekdayStats` in `calendar.js` already
  counts both. Volume and PRs keep their average per day trained.
- **Calendar: an "All years" choice.** Add it to the year picker, and combine every year into one January to December
  grid, each square adding up that date across all years. Make the dates you've never worked out on easy to spot, and
  say how many there are. To settle: a date falls on a different day of the week each year, so the grid can't line up
  by day of the week the way a single year does, and February 29 comes up only in leap years.
- **Calendar: show workouts from outside Tonal.** Requested by u/victorywulf on Reddit (January 1, 2027); reply to them
  there when it's live. Show on the calendar the other workouts Tonal has picked up from your health data, such as
  Peloton rides, marked apart from Tonal ones. pytonal can already ask for them (`get_external_activities`), but the
  site doesn't use it yet. **First step:** check what comes back on an account that has some: the source, type, date
  and length, how far back it goes, and whether Peloton workouts are in it. To settle: whether they count toward days
  trained and streaks, or are only shown.
- **Milestones: celebrate reaching one.** A pop-up with confetti the first time you open the site after your total weight
  lifted passes a milestone: every 500,000 lbs up to 3 million, then every million, as on the Volume page. Say which
  one, when you reached it, and how many days and workouts it took (the Volume page's table already works these out).
  Another of Caleb's projects has one to model it on. To settle: where to remember the ones already shown, so a new
  phone or browser doesn't repeat them, and how recent a milestone must be, so a first sign-in doesn't celebrate old ones.
- **Badges: support them, with their own landing page.** Show the achievement badges you've earned on Tonal, on a page
  of their own: each badge, when you earned it, and perhaps the ones still to get. **First step:** find out whether
  Tonal's API returns badges, and what comes with them (name, picture, date, progress); pytonal has nothing for them
  yet, so this probably needs a pytonal release first.
- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.
- **A Resources section.** A new part of the site, with its own menu, with helpful things for Tonal owners. Open to
  everyone: the menu and its pages show without signing in.
  - **AI assistance**
    - Suggested AI prompts for reviewing videos of your workouts, based on ones Caleb has used.
    - Suggested AI prompts to use with your downloaded workouts (the CSV exports).
  - **Organization**
    - Links to 3D prints for Tonal accessory hangers, vertical and horizontal.
  - **Accessories**
    - Benches, alternative accessories and floor mats. Plain links only, no affiliate links.
