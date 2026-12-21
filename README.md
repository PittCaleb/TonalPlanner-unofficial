# TonalWeb-unofficial

> **⚠️ Disclaimer:** This is an unofficial project. It is not affiliated with, endorsed by, or connected to Tonal in any way.

TonalWeb-unofficial is an unofficial web GUI for [Tonal](https://www.tonal.com): a browser-based way to view and work with your own Tonal training data.

It is built on [pytonal-unofficial](https://github.com/PittCaleb/pytonal-unofficial), an unofficial Python client for Tonal's API.

## Status

Early preview. After a pass-through sign-in, you get:

- a dashboard of headline stats and milestones
- your workout history, a page for each workout, and a calendar view
- every movement you've done, with its history and trends
- your Strength Score over time, with Tonal's benchmarks
- your total weight lifted over time, with how long each milestone took and when you'll reach the next
- your muscle balance: where your sets or volume go, opposing pairs like push vs pull, muscles you haven't trained lately, and each muscle's share month by month
- Tonal's coaches and programs, with the workouts in each program
- a custom workout builder that sends straight to your Tonal (see below)

There's also a plain-language privacy page.

## Custom workout builder

Build a custom workout at `/custom`, then press **Send to Tonal** to save it to your Custom Workouts on Tonal. Add
movements with the + next to any movement on TonalWeb or from the builder's list; drag them between blocks. A
custom needs a name before it can be sent. The draft lives only in your browser and stays there after sending.

For each movement you can set:

- **Reps or seconds per set**, the same for every set or different set by set.
- **A warm-up set:** one lighter set (60% of the working weight) before the first working set.
- **One weight mode:**
  - **Smart Flex** adds weight (up to about 25%) where you're strongest in each rep.
  - **Eccentric** makes the lowering half of each rep about 25% heavier.
  - **Chains** builds the weight as you pull the cable out, up to about 25% more.
- **Assistance modes:**
  - **Spotter** (on by default) lowers the weight when you get stuck mid-rep.
  - **Burnout** lowers it when you stall, so you can finish a high-rep or timed set.
  - **Drop set** drops the weight automatically as you near failure, and you keep going.

**Drop set on the last set only.** Tonal's app can only make every set of a movement a drop set. In TonalWeb you can
also tick "Only the last set is a drop set": the earlier sets are regular and the last one drops, the way Tonal's
own coach drop-set workouts are built. For example, Barbell Chinup for 2 sets is one regular set of 8, then a drop set.

Modes Tonal doesn't offer for a movement are greyed out. **What do the modes do?** on the builder page explains each
one.

## How sign-in works

TonalWeb never stores passwords or tokens:

- The email and password are passed straight to Tonal's sign-in, used once, and dropped. It asks for no refresh
  token (`offline_access=False` in pytonal-unofficial).
- The short-lived ID token, Tonal user ID and first name live only in an encrypted, HTTP-only cookie in the user's
  browser. The server keeps no session state.
- Each request rebuilds a client with `TonalClient.from_token()`. When the token expires (about an hour), the user
  signs in again.
- Sign-in attempts are rate-limited per IP, and pages send a strict Content-Security-Policy with no third-party
  assets.

## Running it

Requires Python 3.11+. This installs TonalWeb and, from PyPI,
[pytonal-unofficial](https://pypi.org/project/pytonal-unofficial/):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[test]"
```

Working on pytonal-unofficial at the same time? Install your checkout over the PyPI copy so changes show up
immediately: `.venv/bin/pip install -e ../pytonal-unofficial`.

Set the configuration and start the server:

```bash
export TONAL_CLIENT_ID="..."                  # the public Auth0 client ID Tonal's apps use (not shipped here)
export TONALWEB_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/bin/tonalweb --reload                   # http://127.0.0.1:8000
```

`TONALWEB_DATA_DIR` is where the sign-in log goes (default `~/.local/share/tonalweb`). The log is
`usage.sqlite3`, with one row per sign-in: the UTC time, a salted HMAC of the sign-in email (lowercased) and the
account's workout count. It holds no email, password, name or IP address, and is kept at mode 600. `tonalweb-usage`
prints how many people have signed in; `tonalweb-usage --check someone@example.com` says whether, and when, that
address has. Or open it with any SQLite tool:
`sqlite3 ~/.local/share/tonalweb/usage.sqlite3 "SELECT COUNT(DISTINCT email_hash), COUNT(*) FROM sign_ins"`.
Set `TONALWEB_DATA_DIR=off` to keep no log.

The same folder holds `library.sqlite3`, a permanent copy of Tonal's workout library (every guided workout, program
and coach) shared by all users. It holds nothing about any user. It refreshes at most once a day: the first person to
sign in each day lends their session to a background job that reads Tonal's workout and program lists, maps any new
or republished programs, then slowly fetches each workout's sets (one request a second) until it's done or the
session runs out. A later sign-in that day resumes unfinished work (without reading the lists again) if no job is running. Records are never deleted; ones Tonal stops listing are marked retired. `tonalweb-library` shows
how much is saved. It's a single SQLite file, so to move it to another server, stop TonalWeb and copy the file.
`TONALWEB_DATA_DIR=off` turns it off too.

`TONALWEB_SECRET_KEY` encrypts the session cookie. If it isn't set, a random key is used and everyone is signed out
whenever the server restarts. In production, run it behind HTTPS (for example Caddy). The cookie is marked `Secure`
whenever the request arrives over HTTPS.

## Tests

```bash
.venv/bin/pytest
```

Tonal is mocked in the tests, so no real account is used. CI runs them on every pull request and comments the
coverage on the PR.

## Acknowledgments

Like pytonal-unofficial, this project builds on the reverse-engineering work of [Jeff Otano](https://github.com/JeffOtano), whose current Tonal project is [tonal-mcp](https://github.com/JeffOtano/tonal-mcp).
