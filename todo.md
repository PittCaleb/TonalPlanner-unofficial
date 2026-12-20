# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## TonalWeb

- **Deploy TonalWeb to the hail2pitt Lightsail server**, so it runs as a hosted site.
- **Custom program builder (first draft in progress).** Still to come after the first draft: per-movement notes,
  saving more than one custom (needs server storage).
- **Custom builder: suggested weights (pinned by Caleb).** Use the Weight to match math to show a suggested weight
  for each movement in the custom builder, for its reps and weight modes.
- **Custom builder: send to Tonal (built, not yet confirmed on the machine).** The Send to Tonal button is in; it
  needs pytonal 0.2.0 (Smart Flex, reps per set, warm-ups as Tonal's own builder saves them). Still to do: send a
  custom that uses every variant and check on the Tonal that it came across correctly.
- **Custom builder: highlight setup changes (maybe, only if it becomes a pain point).** Mark where the arm angle or
  attachment changes from one movement to the next in a block, so machine changes stand out.
- **Program library and search.**
  - a. Download a shared cache of all of Tonal's programs.
  - b. Find programs that include a chosen set of movements (at least 2).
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
