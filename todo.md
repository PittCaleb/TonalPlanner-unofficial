# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## Before going public

- **Make the TonalWeb repo public.** The audit is done. Afterwards, check that the rulesets (PR required, CI checks
  required) are enforced; GitHub doesn't apply them to a free private repo.

## TonalWeb

- **Deploy TonalWeb to the hail2pitt Lightsail server**, so it runs as a hosted site.
- **Muscle balance page.** A page showing how training is spread across muscle groups.
- **Total weight lifted over time.** A chart of cumulative pounds lifted from the first workout to today. It uses the
  same range buttons (above) and draggable window strip (below) as the Strength Score chart. Milestones:
  - Under 3 million lb: the number of days between each 500k milestone (500k, 1M, 1.5M, …).
  - Over 3 million lb: the number of days between each million.
  - The million in progress: days so far, plus the projected days to the next million. Use the same projection as
    the dashboard's milestone prediction.
- **Custom program builder.** Build your own program, with per-movement notes, number of sets, reps, strength modes,
  warm-ups, blocks and so on.
- **Program library and search.**
  - a. Download a shared cache of all of Tonal's programs.
  - b. Find programs that include a chosen set of movements (at least 2).
- **Weight equivalency grid.** Tonal can tell you whether a weight would set a PR, and it adjusts the equivalent weight
  when you switch strength modes. Show a grid of equivalent weights for one lift across rep counts and strength modes
  (for example Standard, Eccentric, Chains). First, work out whether Tonal's conversion can be found or estimated.
- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.

## Outside TonalWeb

- **Daily server monitor for the Sailthru server.** A separate process, not part of TonalWeb.
  - Record disk used and bandwidth used each day in a new MySQL database.
  - Project bandwidth to the end of the billing cycle from the past 7 days, and alert early if it may go over the
    plan's limit.
  - Send a daily email that also reports the number of sessions on the Front Page Frenzy game and on TonalWeb.

## Getting the word out

- **Advertise TonalWeb in the Facebook group**, once it's deployed and public.
