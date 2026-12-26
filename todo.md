# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## Tonal Planner

### After launch

- **Migrate from SQLite to MySQL**, and possibly let a single deploy use either, based on config.

- **Remember my history in this browser (after the MySQL move).** Keep the finished history in the browser between
  visits, so signing in again shows it at once and Tonal is asked only for what's new. Wanted most: far fewer Tonal
  calls. Sign-in is still needed every time, and nothing more is kept on our server.

  Decided (2026-12-25): it lives only in that person's own browser, base64-encoded so it isn't readable at a
  glance, stored under the account so several people can share a machine. The privacy page changes with it.

  How it works today: `history-data.js` keeps the JSON from `/api/movement-history` in `sessionStorage`
  (`tw-history:<userId>`), shared between open tabs, gone when the last one closes. Big histories may not fit there.
  Every load reads all activities, summaries, the feed and customs (`load_history` in `app.py`).

  Step 1, save it:
  - IndexedDB, not `localStorage` (about 5 MB, too small). One record per account: format version, saved time, data.
    Show the saved copy at once, then refresh in full behind it.
  - A changed `DATA_VERSION` means a full reload. So does a missing copy: Safari can erase it after about 7 days of
    use without a visit. Keep a "Reload everything" button.
  - Sign-out leaves the saved copy, as the custom draft does; "Forget my history on this device" deletes it. Only
    load the copy that belongs to the signed-in account.

  Step 2, fetch only new workouts:
  - The server works out the history from every workout at once and keeps nothing, so either it returns just the new
    sessions and the browser merges them (bests, totals and "last" have to be redone), or the building moves to the
    browser.
  - Tonal lists workout activities oldest first, so asking from the saved count onward should return only new ones.
    Deleted or late-synced workouts shift that: overlap by a page, compare ids and the total, and reload in full on
    any mismatch.
  - Summaries, the feed and customs are separate lists; work out what each needs.

  To settle first:
  - Name the record by email, as suggested, or by Tonal user ID? The ID is already used for the other keys, and an
    email would be readable by anyone who decodes it. The page could list saved copies by first name instead.
  - Base64 only hides it from a casual look: anyone using that browser profile can decode it, and it makes the data
    about a third bigger. The privacy page must not call it encrypted or protected.
  - The privacy page now promises this will be off unless turned on, tied only to the Tonal account ID, with
    one-click export and delete. Keep that (a "Remember my history on this device" checkbox) or change the promise.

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
