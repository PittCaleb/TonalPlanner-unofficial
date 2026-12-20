# To do

Ideas and planned work, roughly in the order they came up. Nothing here is started unless it says so.

## TonalWeb

- **Deploy TonalWeb to the hail2pitt Lightsail server**, so it runs as a hosted site.
- **Custom program builder.** Build your own program, with per-movement notes, number of sets, reps, strength modes,
  warm-ups, blocks and so on.
- **Program library and search.**
  - a. Download a shared cache of all of Tonal's programs.
  - b. Find programs that include a chosen set of movements (at least 2).

- **Share a chart or data as an image.** Export a chart or a set of numbers as an image to share.

## Outside TonalWeb

- **Daily server monitor for the Sailthru server.** A separate process, not part of TonalWeb.
  - Record disk used and bandwidth used each day in a new MySQL database.
  - Project bandwidth to the end of the billing cycle from the past 7 days, and alert early if it may go over the
    plan's limit.
  - Send a daily email that also reports the number of sessions on the Front Page Frenzy game and on TonalWeb.

## Getting the word out

- **Advertise TonalWeb in the Facebook group**, once it's deployed and public.
