# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## TonalWeb

- **Deploy TonalWeb to the hail2pitt Lightsail server**, so it runs as a hosted site.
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
- **Consider moving the catalog to MySQL on the server.** Look more deeply at whether the workout library should
  live in the Lightsail server's MySQL instead of SQLite once TonalWeb is deployed (e.g. to query it alongside other
  databases there). If so, the README documents how to point TonalWeb at a database in its config.
- **A strength score based on worldwide averages.** A new score, separate from Tonal's Strength Score, that rates
  your lifts against published worldwide statistical averages rather than against Tonal members.
- **Strength analysis by age and gender.** Compare your strength with people of the same age and gender.
- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.
- **Tip jar (Ko-fi).** A low-key Ko-fi link in the footer or on the about page, worded as helping cover hosting
  fees (not as paying for the app, to keep it low-profile with Tonal). Ko-fi takes no cut of one-off tips, needs no
  account to tip, and keeps Caleb's real name off the page.

## Outside TonalWeb

- **Daily server monitor for the Sailthru server.** A separate process, not part of TonalWeb.
  - Record disk used and bandwidth used each day in a new MySQL database.
  - Project bandwidth to the end of the billing cycle from the past 7 days, and alert early if it may go over the
    plan's limit.
  - Send a daily email that also reports the number of sessions on the Front Page Frenzy game and on TonalWeb.

## Getting the word out

- **Advertise TonalWeb in the Facebook group**, once it's deployed and public.
