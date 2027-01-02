# TonalPlanner-unofficial

> **⚠️ Disclaimer:** This is an unofficial project. It is not affiliated with, endorsed by, or connected to Tonal in any way.

TonalPlanner-unofficial is the code behind **Tonal Planner**, an unofficial web app for [Tonal](https://www.tonal.com) owners: a browser-based way to plan workouts and to view and work with your own Tonal training data.

It is built on [pytonal-unofficial](https://github.com/PittCaleb/pytonal-unofficial), an unofficial Python client for Tonal's API.

## Status

Early preview. After a pass-through sign-in, you get:

- a dashboard of headline stats and milestones
- your workout history, a page for each workout, and a calendar view
- CSV exports for a spreadsheet or an AI assistant: your history set by set, or one row per movement
- every movement you've done, with its history and trends
- your Strength Score over time, with Tonal's benchmarks
- your total weight lifted over time, with how long each milestone took, when you'll reach the next, and how big your workouts are
- your muscle balance: where your sets or volume go, opposing pairs like push vs pull, muscles you haven't trained lately, and each muscle's share month by month
- Tonal's coaches and programs, with the workouts in each program
- Tonal's whole workout library with filters, and a Plan view of any workout with your own weights: print it, save it as an image, put it on your Tonal calendar, or edit it into a custom
- your own customs in the library: open, edit and save over them or as new ones, and delete one or many
- a custom workout builder that sends straight to your Tonal (see below)

There's also a plain-language privacy page.

## Custom workout builder

Build a custom workout at `/custom`, then press **Send to Tonal** to save it to your Custom Workouts on Tonal. Add
movements with the + next to any movement on Tonal Planner or from the builder's list; drag them between blocks. A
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

**Drop set on the last set only.** Tonal's app can only make every set of a movement a drop set. In Tonal Planner you can
also tick "Only the last set is a drop set": the earlier sets are regular and the last one drops, the way Tonal's
own coach drop-set workouts are built. For example, Barbell Chinup for 2 sets is one regular set of 8, then a drop set.

Modes Tonal doesn't offer for a movement are greyed out. **What do the modes do?** on the builder page explains each
one.

## How sign-in works

Tonal Planner never stores passwords or tokens:

- The email and password are passed straight to Tonal's sign-in, used once, and dropped. It asks for no refresh
  token (`offline_access=False` in pytonal-unofficial).
- The short-lived ID token lives only in an encrypted, HTTP-only cookie in the user's browser, with their Tonal user
  ID, name and settings. The server keeps no session state.
- Each request rebuilds a client with `TonalClient.from_token()`. When the token expires (a few hours; Tonal sets it), the user
  signs in again.
- Sign-in attempts are rate-limited per IP, and pages send a strict Content-Security-Policy with no third-party
  assets.

## What's kept where

- **In the user's own browser:** their workout history (IndexedDB, base64 but not encrypted), under their Tonal user
  ID. After signing in, the saved copy is shown at once and one small request asks for anything newer. New workouts are
  added to the copy in the browser (`history-merge.js`); the whole history is read again only if an older workout
  changed, 49 or more are new, or the last full read was over a week ago. People can turn this off, or delete the
  copy, on the Settings page.
- **On the server:** a `users` table with one row per person: a salted hash of their email, first and last sign-in,
  how many times they've signed in, and a column per setting (display name, whether to save history in the browser).
  It's in the same database as the sign-in log below. With `TONALWEB_DATA_DIR=off` there's no table, so there are no
  settings and history isn't saved.

When the privacy page changes in a way people should know about, raise `PRIVACY_VERSION` in `src/tonalweb/users.py`:
everyone who has signed in before gets a one-time notice at their next sign-in.

## Running it

Requires Python 3.11+. This installs Tonal Planner and, from PyPI,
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
account's workout count. The file also holds the `users` table. Neither has an email, password or IP address, and the
file is kept at mode 600. `tonalweb-usage`
prints how many people have signed in; `tonalweb-usage --check someone@example.com` says whether, and when, that
address has. Or open it with any SQLite tool:
`sqlite3 ~/.local/share/tonalweb/usage.sqlite3 "SELECT COUNT(DISTINCT email_hash), COUNT(*) FROM sign_ins"`.
Set `TONALWEB_DATA_DIR=off` to keep no log.

Its `config` table holds settings that can be changed while the site runs, with no restart. `tonalweb-config` lists
them. There's one so far: once 20 people's histories are loading, people signing in for the first time wait in a line.
`tonalweb-config new_user_line_at 30` changes that number within 10 seconds, and 0 turns the line off.

Messages from the Feedback page are in the same file's `feedback` table: what the person typed, the page, the time, the
site's version, and an email address only if they gave one. `tonalweb-feedback` lists them, newest first, and
`tonalweb-feedback --delete 12` deletes one.

The same folder holds `library.sqlite3`, a permanent copy of Tonal's workout library (every guided workout, program
and coach) shared by all users. It holds nothing about any user. It refreshes at most once a day: the first person to
sign in each day lends their session to a background job that reads Tonal's workout and program lists and maps any
new or republished programs (one request a second). A later sign-in that day resumes the mapping if it was cut short.
A workout's sets are fetched only when someone opens that workout, then kept. Records are never deleted; ones Tonal stops listing are marked retired. `tonalweb-library` shows
how much is saved. It's a single SQLite file, so to move it to another server, stop Tonal Planner and copy the file.
`TONALWEB_DATA_DIR=off` turns it off too.

`TONALWEB_SECRET_KEY` encrypts the session cookie. If it isn't set, a random key is used and everyone is signed out
whenever the server restarts. In production, run it behind HTTPS (for example Caddy). The cookie is marked `Secure`
whenever the request arrives over HTTPS.

### Using MySQL instead of SQLite

You don't need this: the library and the sign-in log are kept in SQLite files with nothing to set up. To keep them in
MySQL (8.0.19 or newer; MariaDB isn't supported) instead:

1. Install the driver:

   ```bash
   .venv/bin/pip install -e ".[mysql]"
   ```
2. In MySQL, as an administrator, create an empty database and a user for it, with a password of your own. Tonal
   Planner makes its own tables.

   ```sql
   CREATE DATABASE tonalplanner;
   CREATE USER 'tonalplanner'@'%' IDENTIFIED BY 'PASSWORD';
   GRANT ALL PRIVILEGES ON tonalplanner.* TO 'tonalplanner'@'%';
   ```
3. Tell Tonal Planner where it is. A password with only letters and digits is easiest; write anything else as `%XX`
   (`@` is `%40`, `/` is `%2F`).

   ```bash
   export TONALWEB_MYSQL_URL="mysql://tonalplanner:PASSWORD@127.0.0.1:3306/tonalplanner"
   ```
4. Only if you've been using SQLite and want to keep what it saved: stop Tonal Planner and copy it over. This checks
   every row, leaves the SQLite files as they are, and won't copy into tables that already have data.

   ```bash
   .venv/bin/tonalweb-copy-to-mysql
   ```
5. Start with the switch. `--database sqlite` goes back to the files, but the two aren't kept in step: what's saved in
   one isn't in the other.

   ```bash
   .venv/bin/tonalweb --database mysql
   ```

To check it's working, `TONALWEB_DATABASE=mysql .venv/bin/tonalweb-library` prints how much is saved in MySQL (all
zeros until the first sign-in). Setting `TONALWEB_DATABASE=mysql` does the same as the switch; the switch wins if both
are set.

The connection isn't encrypted, so keep MySQL on the same machine or a private network. If MySQL can't be reached,
sign-in and everything read live from Tonal carry on; only the library pages wait for it.

### In Docker, behind a reverse proxy

The `Dockerfile` builds the image that runs tonalplanner.fit (GitHub Actions publishes it to
`ghcr.io/pittcaleb/tonalplanner-unofficial` on every merge to main). Mount a volume at `/data` for the library, the
sign-in log and the name cache; the app runs as uid 10001, so that folder must be writable by it.

```bash
docker run -d -p 127.0.0.1:8000:8000 -v "$PWD/data:/data" \
  -e TONAL_CLIENT_ID="..." -e TONALWEB_SECRET_KEY="..." -e FORWARDED_ALLOW_IPS="*" \
  ghcr.io/pittcaleb/tonalplanner-unofficial:latest
```

Behind a proxy that ends HTTPS (Caddy, nginx), the app only knows the visitor used HTTPS if it trusts the proxy's
`X-Forwarded-Proto` header. Set `FORWARDED_ALLOW_IPS` (read by uvicorn) to the proxy's address, or `*` when nothing
but the proxy can reach the app. Without it, cookies aren't marked `Secure` and every send, schedule and delete
fails the same-origin check with a 403.

### In Docker, with MySQL

This runs Tonal Planner and its own MySQL together, with no database setup. Save it as `compose.yaml` in your copy of
this repository:

```yaml
services:
  mysql:
    image: mysql:8.4
    restart: unless-stopped
    environment:
      MYSQL_DATABASE: tonalplanner
      MYSQL_USER: tonalplanner
      MYSQL_PASSWORD: ${MYSQL_PASSWORD}
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
    volumes: ["mysql:/var/lib/mysql"]
    healthcheck:
      test: ["CMD-SHELL", "MYSQL_PWD=$$MYSQL_PASSWORD mysqladmin ping -h 127.0.0.1 -u tonalplanner --silent"]
      interval: 5s
      retries: 30

  tonalplanner:
    build: .
    restart: unless-stopped
    depends_on:
      mysql: {condition: service_healthy}
    ports: ["127.0.0.1:8000:8000"]
    environment:
      TONAL_CLIENT_ID: ${TONAL_CLIENT_ID}
      TONALWEB_SECRET_KEY: ${TONALWEB_SECRET_KEY}
      TONALWEB_DATABASE: mysql
      TONALWEB_MYSQL_URL: mysql://tonalplanner:${MYSQL_PASSWORD}@mysql:3306/tonalplanner
      # Behind an HTTPS proxy, also set FORWARDED_ALLOW_IPS (see above).
    volumes: ["data:/data"]

volumes:
  mysql:
  data:
```

Put the settings in a file called `.env` next to it (git ignores it), then start both:

```bash
cat > .env <<EOF
TONAL_CLIENT_ID=...
TONALWEB_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
MYSQL_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
EOF
docker compose up -d --build                  # http://127.0.0.1:8000
docker compose exec tonalplanner tonalweb-library
```

To bring SQLite data along, do it before the first sign-in, with the folder that holds the `.sqlite3` files in place of
`/path/to/data`:

```bash
docker compose stop tonalplanner
docker compose run --rm --user 0 -v /path/to/data:/old -e TONALWEB_DATA_DIR=/old tonalplanner tonalweb-copy-to-mysql
docker compose up -d
```

To use a MySQL you already have, leave out the `mysql` service and `depends_on`, and put its address in
`TONALWEB_MYSQL_URL`. Inside a container `127.0.0.1` is the container itself, so use the server's name or address.

## Tests

```bash
.venv/bin/pytest
```

Tonal is mocked in the tests, so no real account is used. CI runs them on every pull request and comments the
coverage on the PR.

The test that adds new workouts to a saved history runs the browser's own code, so it needs Node (it's skipped without).

The database tests run on SQLite, and on MySQL too when there's one to use (CI always does both). Every table in that
database is dropped, so its name must contain `test`:

```bash
docker run -d --name tonalplanner-test-mysql -p 127.0.0.1:3307:3306 --tmpfs /var/lib/mysql \
  -e MYSQL_ROOT_PASSWORD=test-only -e MYSQL_DATABASE=tonalplanner_test mysql:8.4
TONALWEB_TEST_MYSQL_URL="mysql://root:test-only@127.0.0.1:3307/tonalplanner_test" .venv/bin/pytest
```

## Acknowledgments

Like pytonal-unofficial, this project builds on the reverse-engineering work of [Jeff Otano](https://github.com/JeffOtano), whose current Tonal project is [tonal-mcp](https://github.com/JeffOtano/tonal-mcp).
