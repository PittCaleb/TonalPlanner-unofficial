"""A permanent copy of Tonal's workout library: every guided workout, program and coach, shared by all users.

These records are Tonal's catalog, the same for everyone, so keeping them stores nothing about any user:
no account, activity, email or token. Records are never thrown away. A refresh replaces a record with
Tonal's newer copy, and one Tonal stops listing is marked retired (with the date), not deleted.

How it's filled, gently, so Tonal isn't asked for much at once:

* The map (`sync_map`): Tonal's list of standalone workouts and its list of programs (one call each),
  the coach list (one call), then each program's own record for its week-by-week workouts, only for
  programs that are new or have been republished. About 350 calls the first time, a handful after.
  A program's record also holds each of its workouts' details, movements included (but not sets).
* Sets (`sets_for`): a workout's blocks, movements, reps and modes come only from that workout's own
  record, one call each, so they're fetched only when someone opens that workout, then kept. (`trickle_sets`
  can fetch them in bulk, slowly, but nothing runs it.)
* `daily_sync` refreshes the map at most once a day, using the session of the first person to sign in that
  day. There's no server job and no stored token.

It's kept in SQLite ($TONALWEB_DATA_DIR/library.sqlite3) or MySQL: see database.py. Tonal's records are saved whole, as
JSON, and read here rather than with SQL's JSON functions, which differ between the two.
"""

import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Callable, ContextManager, Dict, Iterable, Iterator, List, Optional, Union

import requests
from pytonal_unofficial import TonalApiError, TonalAuthError

from .database import (Database, DatabaseUnavailable, Index, Schema, SqliteDatabase, as_database, configured_database,
                       data_file)

logger = logging.getLogger(__name__)

MISSING = {400, 403, 404}
LIBRARY_FILE = "library.sqlite3"
MAX_LOOKUPS = 25   # movements looked up one by one at a time, at most

SCHEMA = Schema(tables=(
    """CREATE TABLE IF NOT EXISTS meta (`key` VARCHAR(64) PRIMARY KEY, value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS workouts (
        id VARCHAR(64) PRIMARY KEY,
        title TEXT,
        program_id VARCHAR(64),               -- set for program sessions
        week INTEGER,
        day INTEGER,
        coach_id VARCHAR(64),
        level TEXT,
        duration INTEGER,                     -- seconds
        type TEXT,                            -- Linear, PT, Custom (Custom by Tonal)
        training_type TEXT,
        published_at VARCHAR(64),
        listed INTEGER NOT NULL DEFAULT 0,    -- 1 if it's in Tonal's standalone workout list
        record MEDIUMTEXT,                    -- Tonal's list record (no sets), JSON
        sets MEDIUMTEXT,                      -- the workout's sets from its own record, JSON; NULL until fetched
        sets_fetched_at VARCHAR(64),
        sets_published_at VARCHAR(64),        -- published_at when the sets were fetched, to spot republished workouts
        first_seen_at VARCHAR(64) NOT NULL,
        seen_at VARCHAR(64) NOT NULL,
        retired_at VARCHAR(64)                -- when Tonal stopped listing it; NULL while current
    )""",
    """CREATE TABLE IF NOT EXISTS workout_movements (
        workout_id VARCHAR(64) NOT NULL,
        movement_id VARCHAR(64) NOT NULL,
        PRIMARY KEY (workout_id, movement_id)
    )""",
    """CREATE TABLE IF NOT EXISTS programs (
        id VARCHAR(64) PRIMARY KEY,
        name TEXT,
        coach_id VARCHAR(64),
        level TEXT,
        weeks INTEGER,
        workouts_per_week INTEGER,
        published_at VARCHAR(64),
        record MEDIUMTEXT,                    -- Tonal's list record, JSON
        sessions_fetched_at VARCHAR(64),      -- when its own record (week-by-week workouts) was last read
        sessions_published_at VARCHAR(64),
        first_seen_at VARCHAR(64) NOT NULL,
        seen_at VARCHAR(64) NOT NULL,
        retired_at VARCHAR(64)
    )""",
    """CREATE TABLE IF NOT EXISTS program_workouts (
        program_id VARCHAR(64) NOT NULL,
        workout_id VARCHAR(64) NOT NULL,
        week INTEGER,
        day INTEGER,
        title TEXT,
        PRIMARY KEY (program_id, workout_id)
    )""",
    """CREATE TABLE IF NOT EXISTS coaches (
        id VARCHAR(64) PRIMARY KEY,
        name TEXT,
        record MEDIUMTEXT,
        first_seen_at VARCHAR(64) NOT NULL,
        seen_at VARCHAR(64) NOT NULL,
        retired_at VARCHAR(64)
    )""",
    # Movements the library uses that Tonal's own list leaves out: archived ones, and ones for another Tonal model.
    """CREATE TABLE IF NOT EXISTS movements (
        id VARCHAR(64) PRIMARY KEY,
        name TEXT,
        record MEDIUMTEXT NOT NULL,           -- the movement's own record, JSON
        fetched_at VARCHAR(64) NOT NULL
    )""",
), indexes=(
    Index("workouts_program", "workouts", "program_id"),
    Index("workout_movements_movement", "workout_movements", "movement_id"),
    Index("program_workouts_workout", "program_workouts", "workout_id"),
))

# Adds a workout's movement, or leaves it be if it's there already.
ADD_MOVEMENT = """INSERT INTO workout_movements (workout_id, movement_id) VALUES (?, ?)
                  ON CONFLICT(workout_id, movement_id) DO UPDATE SET movement_id = excluded.movement_id"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# Tonal and its members are American, so a "day" for the daily refresh is a US Eastern day.
EASTERN = ZoneInfo("America/New_York")


def _today() -> str:
    return datetime.now(EASTERN).date().isoformat()


def _text(value: Any) -> Optional[str]:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _int(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class LibraryStore:
    """Tonal's workout library in a database, kept permanently and refreshed at most once a day."""

    def __init__(self, database: Union[str, Path, Database], delay_seconds: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.database = as_database(database)
        self.delay_seconds = delay_seconds
        self._sleep = sleep
        self._sync_lock = threading.Lock()   # one sync at a time
        self._thread: Optional[threading.Thread] = None
        self.version = 0   # goes up after every change, so a copy made from the library can tell it's out of date
        self._version_lock = threading.Lock()
        self._prepared = False
        try:
            self._prepare()
        except DatabaseUnavailable as error:
            logger.warning("The workout library isn't available yet; it's tried again when needed: %s", error)

    def _prepare(self) -> None:
        """Creates the tables, and does any one-time update, the first time the database can be reached."""
        with self.database.connect(SCHEMA) as db:
            # Program records were first saved without their workouts' details (movements, time, level):
            # remap every program once to pick them up.
            if self._meta(db, "program_workout_details") is None:
                db.execute("UPDATE programs SET sessions_fetched_at = NULL")
                self._set_meta(db, "program_workout_details", "1")
        self._prepared = True
        self._changed()

    # ---- Storage ----

    def _connect(self) -> ContextManager[Any]:
        """A connection. It saves its changes at the end, or none of them on an error."""
        if not self._prepared:
            self._prepare()
        return self.database.connect(SCHEMA)

    @contextmanager
    def _change(self) -> Iterator[Any]:
        """A connection for writing: saves the changes at the end (or none, on an error), then raises `version`."""
        with self._connect() as db:
            yield db
        self._changed()

    def _changed(self) -> None:
        with self._version_lock:
            self.version += 1

    def _meta(self, db: Any, key: str) -> Optional[str]:
        row = db.execute("SELECT value FROM meta WHERE `key` = ?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, db: Any, key: str, value: str) -> None:
        db.execute("INSERT INTO meta (`key`, value) VALUES (?, ?)"
                   " ON CONFLICT(`key`) DO UPDATE SET value = excluded.value",
                   (key, value))

    def status(self) -> Dict[str, Any]:
        """Counts, for the CLI and for checking progress."""
        with self._connect() as db:
            one = lambda sql: db.execute(sql).fetchone()["n"]  # noqa: E731
            return {
                "workouts": one("SELECT COUNT(*) AS n FROM workouts WHERE retired_at IS NULL"),
                "standalone": one("SELECT COUNT(*) AS n FROM workouts WHERE listed = 1 AND retired_at IS NULL"),
                "programSessions": one("SELECT COUNT(*) AS n FROM workouts WHERE program_id IS NOT NULL"),
                "withSets": one("SELECT COUNT(*) AS n FROM workouts WHERE sets IS NOT NULL"),
                "programs": one("SELECT COUNT(*) AS n FROM programs WHERE retired_at IS NULL"),
                "programsMapped": one("SELECT COUNT(*) AS n FROM programs WHERE sessions_fetched_at IS NOT NULL"),
                "coaches": one("SELECT COUNT(*) AS n FROM coaches WHERE retired_at IS NULL"),
                "retired": one("SELECT COUNT(*) AS n FROM workouts WHERE retired_at IS NOT NULL"),
                "lastSync": self._meta(db, "last_sync_day"),
            }

    # ---- Calling Tonal ----

    def _get(self, fetch: Callable[[], Any], what: str):
        """(True, record) when Tonal answered, (True, None) for no such record, (False, None) on other failures.

        A sign-in failure is raised, so a sync stops when the borrowed session runs out.
        """
        try:
            return True, fetch()
        except TonalAuthError:
            raise
        except TonalApiError as error:
            if getattr(error, "status", None) in MISSING:
                return True, None
            logger.warning("Tonal %s could not be loaded: %s", what, getattr(error, "status", None))
        except (requests.RequestException, ValueError) as error:
            logger.warning("Tonal %s could not be loaded: %s", what, type(error).__name__)
        return False, None

    # ---- The map: lists of workouts, programs and coaches, and each program's sessions ----

    def sync_map(self, client, lists: bool = True) -> Dict[str, int]:
        """Reads Tonal's lists (unless `lists` is False), then maps programs that are new or republished."""
        counts = {"workouts": 0, "programs": 0, "programsMapped": 0, "coaches": 0}
        now = _now()
        if lists:
            counts.update(self._sync_lists(client, now))
        for program_id in self._programs_to_map():
            self._sleep(self.delay_seconds)
            ok, record = self._get(lambda: client.get_program(program_id), f"program {program_id}")
            if ok:
                self._save_program_sessions(program_id, record or {}, _now())
                counts["programsMapped"] += 1
        if lists:
            self._sync_movements(client)   # last, so it covers the programs' movements too
        return counts

    def _sync_lists(self, client, now: str) -> Dict[str, int]:
        counts = {}

        ok, workouts = self._get(client.get_library_workouts, "workout list")
        if ok and isinstance(workouts, list) and workouts:
            counts["workouts"] = self._save_workout_list(workouts, now)

        ok, coaches = self._get(client.get_coaches, "coach list")
        if ok and isinstance(coaches, list) and coaches:
            counts["coaches"] = self._save_coaches(coaches, now)

        ok, programs = self._get(lambda: _program_list(client), "program list")
        if ok and isinstance(programs, list) and programs:
            counts["programs"] = self._save_program_list(programs, now)
        return counts

    # ---- Movements Tonal's list leaves out ----

    def _sync_movements(self, client) -> None:
        """Looks up the library's movements that aren't in Tonal's list and aren't saved yet."""
        ok, listed = self._get(client.get_movement_catalog, "movement list")
        if not ok or not isinstance(listed, list) or not listed:
            return
        have = {m.get("id") for m in listed if isinstance(m, dict)}
        with self._connect() as db:
            used = {r["movement_id"] for r in db.execute("SELECT DISTINCT movement_id FROM workout_movements")}
        missing = used - have
        for movement_id in sorted(missing - set(self.saved_movements(missing)))[:MAX_LOOKUPS]:
            self._sleep(self.delay_seconds)
            ok, record = self._get(lambda: fetch_movement(client, movement_id), f"movement {movement_id}")
            if ok and record:
                self.save_movement(record)

    def saved_movements(self, movement_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        """The saved records of these movements, keyed by id. Ones that aren't saved are left out."""
        ids = sorted({m for m in movement_ids if m})
        if not ids:
            return {}
        with self._connect() as db:
            rows = db.execute(f"SELECT id, record FROM movements WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        return {r["id"]: json.loads(r["record"]) for r in rows}

    def movement_names(self) -> Dict[str, str]:
        """The names of the movements saved here, keyed by id."""
        with self._connect() as db:
            rows = db.execute("SELECT id, name FROM movements WHERE name IS NOT NULL").fetchall()
        return {r["id"]: r["name"] for r in rows}

    def save_movement(self, record: Dict[str, Any]) -> None:
        """Keeps a movement's record. One a member made is theirs alone, so it isn't saved in the shared library."""
        if record.get("customMovement"):
            return
        with self._change() as db:
            db.execute("""
                INSERT INTO movements (id, name, record, fetched_at) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET name = excluded.name, record = excluded.record,
                    fetched_at = excluded.fetched_at
            """, (record["id"], _text(record.get("name")), json.dumps(record, separators=(",", ":")), _now()))

    def _save_workout_list(self, records: List[Dict[str, Any]], now: str) -> int:
        saved, movements = 0, []
        with self._change() as db:
            for r in records:
                if not isinstance(r, dict) or not r.get("id"):
                    continue
                db.execute("""
                    INSERT INTO workouts (id, title, program_id, coach_id, level, duration, type, training_type,
                                          published_at, listed, record, first_seen_at, seen_at, retired_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, NULL)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title, coach_id = excluded.coach_id, level = excluded.level,
                        duration = excluded.duration, type = excluded.type, training_type = excluded.training_type,
                        published_at = excluded.published_at, listed = 1, record = excluded.record,
                        seen_at = excluded.seen_at, retired_at = NULL
                """, (r["id"], _text(r.get("title")), r.get("programId"), r.get("coachId"), _text(r.get("level")),
                      _int(r.get("duration")), _text(r.get("type")), _text(r.get("primaryTrainingTypeName")),
                      r.get("publishedAt"), json.dumps(r, separators=(",", ":")), now, now))
                movements += [(r["id"], m) for m in r.get("movementIds") or [] if isinstance(m, str)]
                saved += 1
            db.executemany(ADD_MOVEMENT, movements)
            # A full list came back, so anything listed before but not now has been withdrawn.
            db.execute("UPDATE workouts SET retired_at = ? WHERE listed = 1 AND seen_at <> ? AND retired_at IS NULL",
                       (now, now))
        return saved

    def _save_coaches(self, records: List[Dict[str, Any]], now: str) -> int:
        saved = 0
        with self._change() as db:
            for r in records:
                if not isinstance(r, dict) or not r.get("id"):
                    continue
                name = _text(r.get("name")) or _text(" ".join(
                    p for p in (r.get("firstName"), r.get("lastName")) if isinstance(p, str)))
                db.execute("""
                    INSERT INTO coaches (id, name, record, first_seen_at, seen_at) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET name = excluded.name, record = excluded.record,
                        seen_at = excluded.seen_at, retired_at = NULL
                """, (r["id"], name, json.dumps(r, separators=(",", ":")), now, now))
                saved += 1
            db.execute("UPDATE coaches SET retired_at = ? WHERE seen_at <> ? AND retired_at IS NULL", (now, now))
        return saved

    def _save_program_list(self, records: List[Dict[str, Any]], now: str) -> int:
        saved = 0
        with self._change() as db:
            for r in records:
                if not isinstance(r, dict) or not r.get("id"):
                    continue
                db.execute("""
                    INSERT INTO programs (id, name, coach_id, level, weeks, workouts_per_week, published_at, record,
                                          first_seen_at, seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name, coach_id = excluded.coach_id, level = excluded.level,
                        weeks = excluded.weeks, workouts_per_week = excluded.workouts_per_week,
                        published_at = excluded.published_at, record = excluded.record,
                        seen_at = excluded.seen_at, retired_at = NULL
                """, (r["id"], _text(r.get("name")), r.get("coachId"), _text(r.get("level")), _int(r.get("weeks")),
                      _int(r.get("workoutsPerWeek")), r.get("publishedAt"), json.dumps(r, separators=(",", ":")),
                      now, now))
                saved += 1
            db.execute("UPDATE programs SET retired_at = ? WHERE seen_at <> ? AND retired_at IS NULL", (now, now))
        return saved

    def _programs_to_map(self) -> List[str]:
        """Programs never mapped, or republished since they were."""
        with self._connect() as db:
            rows = db.execute("""
                SELECT id FROM programs WHERE retired_at IS NULL AND (sessions_fetched_at IS NULL
                    OR COALESCE(published_at, '') <> COALESCE(sessions_published_at, ''))
                ORDER BY published_at DESC
            """).fetchall()
        return [row["id"] for row in rows]

    def _save_program_sessions(self, program_id: str, record: Dict[str, Any], now: str) -> None:
        with self._change() as db:
            published = db.execute("SELECT published_at FROM programs WHERE id = ?", (program_id,)).fetchone()
            for item in record.get("programWorkouts") or []:
                if not isinstance(item, dict) or not item.get("workoutId"):
                    continue
                wid, week, day = item["workoutId"], _int(item.get("programWeek")), _int(item.get("programDay"))
                title = _text(item.get("workoutTitle"))
                db.execute("""
                    INSERT INTO program_workouts (program_id, workout_id, week, day, title) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(program_id, workout_id) DO UPDATE SET week = excluded.week, day = excluded.day,
                        title = excluded.title
                """, (program_id, wid, week, day, title))
                db.execute("""
                    INSERT INTO workouts (id, title, program_id, week, day, coach_id, first_seen_at, seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET title = COALESCE(workouts.title, excluded.title),
                        program_id = excluded.program_id, week = excluded.week, day = excluded.day,
                        seen_at = excluded.seen_at
                """, (wid, title, program_id, week, day, record.get("coachId"), now, now))
            # The program's record carries each workout's details, movements included (no sets).
            for w in record.get("workouts") or []:
                if not isinstance(w, dict) or not w.get("id"):
                    continue
                db.execute("""
                    UPDATE workouts SET level = COALESCE(?, level), duration = COALESCE(?, duration),
                        type = COALESCE(?, type), training_type = COALESCE(?, training_type), record = ?
                    WHERE id = ? AND program_id = ?
                """, (_text(w.get("level")), _int(w.get("duration")), _text(w.get("type")),
                      _text(w.get("primaryTrainingTypeName")), json.dumps(w, separators=(",", ":")),
                      w["id"], program_id))
                db.executemany(ADD_MOVEMENT, [(w["id"], m) for m in w.get("movementIds") or [] if isinstance(m, str)])
            db.execute("UPDATE programs SET sessions_fetched_at = ?, sessions_published_at = ? WHERE id = ?",
                       (now, published["published_at"] if published else None, program_id))

    # ---- Sets, a workout at a time ----

    def _workouts_needing_sets(self, limit: Optional[int]) -> List[str]:
        sql = """SELECT id FROM workouts WHERE retired_at IS NULL AND (sets IS NULL
                     OR COALESCE(published_at, '') <> COALESCE(sets_published_at, ''))
                 ORDER BY (program_id IS NULL), published_at DESC"""
        with self._connect() as db:
            rows = db.execute(sql + (" LIMIT ?" if limit else ""), ((limit,) if limit else ())).fetchall()
        return [row["id"] for row in rows]

    def fetch_sets(self, client, workout_id: str) -> Optional[List[Dict[str, Any]]]:
        """One workout's sets from Tonal, saved; None if Tonal couldn't give them."""
        ok, record = self._get(lambda: client.get_library_workout(workout_id), f"workout {workout_id}")
        if not ok:
            return None
        if not isinstance(record, dict):
            return []   # Tonal has no such workout; nothing to save
        sets = record.get("sets") if isinstance(record.get("sets"), list) else []
        now = _now()
        with self._change() as db:
            published = record.get("publishedAt")
            db.execute("""
                INSERT INTO workouts (id, title, program_id, week, day, coach_id, level, duration, published_at,
                                      sets, sets_fetched_at, sets_published_at, first_seen_at, seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = COALESCE(excluded.title, workouts.title),
                    program_id = COALESCE(excluded.program_id, workouts.program_id),
                    week = COALESCE(excluded.week, workouts.week), day = COALESCE(excluded.day, workouts.day),
                    coach_id = COALESCE(excluded.coach_id, workouts.coach_id),
                    level = COALESCE(excluded.level, workouts.level),
                    duration = COALESCE(excluded.duration, workouts.duration),
                    published_at = COALESCE(excluded.published_at, workouts.published_at),
                    sets = excluded.sets, sets_fetched_at = excluded.sets_fetched_at,
                    sets_published_at = COALESCE(excluded.published_at, workouts.published_at)
            """, (workout_id, _text(record.get("title")), record.get("programId"), _int(record.get("programWeek")),
                  _int(record.get("programDay")), record.get("coachId"), _text(record.get("level")),
                  _int(record.get("duration")), published, json.dumps(sets, separators=(",", ":")), now, published,
                  now, now))
            used = {s.get("movementId") for s in sets if isinstance(s, dict)}
            db.executemany(ADD_MOVEMENT, [(workout_id, m) for m in sorted(m for m in used if isinstance(m, str))])
        return sets

    def sets_for(self, client, workout_id: str) -> Optional[List[Dict[str, Any]]]:
        """A workout's sets: the saved copy if it's current, else fetched from Tonal now and saved."""
        with self._connect() as db:
            row = db.execute("""SELECT sets FROM workouts WHERE id = ? AND sets IS NOT NULL
                                AND COALESCE(published_at, '') = COALESCE(sets_published_at, '')""",
                             (workout_id,)).fetchone()
        if row:
            return json.loads(row["sets"])
        return self.fetch_sets(client, workout_id)

    def trickle_sets(self, client, limit: Optional[int] = None) -> int:
        """Fetches sets for workouts that lack them, one per delay, until done, `limit` is hit or sign-in runs out."""
        fetched = 0
        for workout_id in self._workouts_needing_sets(limit):
            self._sleep(self.delay_seconds)
            if self.fetch_sets(client, workout_id) is not None:
                fetched += 1
        return fetched

    # ---- Once a day, on the first sign-in ----

    def claim_today(self) -> bool:
        """True for the first caller each day (US Eastern); it then runs that day's sync."""
        today = _today()
        with self._connect() as db:
            # One UPDATE decides it, so of two sign-ins at the same moment only one gets the day, on either database.
            db.execute("INSERT INTO meta (`key`, value) VALUES ('last_sync_day', '')"
                       " ON CONFLICT(`key`) DO UPDATE SET value = meta.value")
            if not db.execute("UPDATE meta SET value = ? WHERE `key` = 'last_sync_day' AND value <> ?",
                              (today, today)).rowcount:
                return False
        self._changed()   # only when the day was claimed: most sign-ins change nothing
        return True

    def has_unfinished_work(self) -> bool:
        return bool(self._programs_to_map())

    def daily_sync(self, make_client: Callable[[], Any]) -> bool:
        """Starts a sync in a background thread on a sign-in. Returns whether one started.

        The day's first sign-in reads Tonal's lists and carries on from there. A later sign-in reads no lists,
        but resumes work left unfinished (say, after a restart or an expired session) if no sync is running.
        """
        lists = self.claim_today()
        if not lists and not self.has_unfinished_work():
            return False
        if not self._sync_lock.acquire(blocking=False):
            return False   # a sync is already running; it carries on

        def run():
            client = make_client()
            try:
                counts = self.sync_map(client, lists=lists)
                logger.info("Workout library map refreshed: %s", counts)
            except TonalAuthError:
                logger.info("Workout library sync stopped: the borrowed session ran out; it resumes tomorrow")
            except Exception:  # noqa: BLE001 - a background thread must never take the app down
                logger.exception("Workout library sync failed")
            finally:
                try:
                    client.close()
                finally:
                    self._sync_lock.release()

        self._thread = threading.Thread(target=run, name="library-sync", daemon=True)
        self._thread.start()
        return True

    # ---- Reading ----

    def workout(self, workout_id: str) -> Optional[Dict[str, Any]]:
        """One workout's names and details (no sets), or None if the library doesn't have it."""
        with self._connect() as db:
            row = db.execute("""
                SELECT w.id, w.title, w.program_id, p.name AS program, w.week, w.day,
                       COALESCE(w.coach_id, p.coach_id) AS coach_id, c.name AS coach,
                       COALESCE(w.level, p.level) AS level, w.duration, w.retired_at,
                       w.training_type, p.record AS program_record
                FROM workouts w
                LEFT JOIN programs p ON p.id = w.program_id
                LEFT JOIN coaches c ON c.id = COALESCE(w.coach_id, p.coach_id)
                WHERE w.id = ?
            """, (workout_id,)).fetchone()
        if not row:
            return None
        return {"id": row["id"], "title": row["title"], "programId": row["program_id"], "program": row["program"],
                "week": row["week"], "day": row["day"], "coachId": row["coach_id"], "coach": row["coach"],
                "level": (row["level"] or "").title() or None, "duration": row["duration"],
                "type": row["training_type"] or _record(row["program_record"]).get("primaryTrainingTypeName"),
                "retired": bool(row["retired_at"])}

    def browse(self) -> List[Dict[str, Any]]:
        """Every current workout, compactly, for the library page.

        `released` is when Tonal put it out: the program's release date for a program session (its sessions
        all arrive together), else the workout's own.
        """
        with self._connect() as db:
            rows = db.execute("""
                SELECT w.id, w.title, w.program_id, p.name AS program, p.published_at AS program_published,
                       w.week, w.day, COALESCE(w.coach_id, p.coach_id) AS coach_id, c.name AS coach,
                       COALESCE(w.level, p.level) AS level, w.duration, w.type,
                       w.training_type, w.published_at,
                       (SELECT GROUP_CONCAT(movement_id) FROM workout_movements m WHERE m.workout_id = w.id) AS movements
                FROM workouts w
                LEFT JOIN programs p ON p.id = w.program_id
                LEFT JOIN coaches c ON c.id = COALESCE(w.coach_id, p.coach_id)
                WHERE w.retired_at IS NULL AND (w.program_id IS NULL OR p.retired_at IS NULL)
            """).fetchall()
            program_types = {r["id"]: _record(r["record"]).get("primaryTrainingTypeName")
                             for r in db.execute("SELECT id, record FROM programs").fetchall()}
        out = []
        for r in rows:
            released = r["program_published"] if r["program_id"] else r["published_at"]
            out.append({
                "id": r["id"], "title": r["title"], "programId": r["program_id"], "program": r["program"],
                "week": r["week"], "day": r["day"], "coachId": r["coach_id"], "coach": r["coach"],
                "level": (r["level"] or "").title() or None, "duration": r["duration"],
                "type": r["training_type"] or program_types.get(r["program_id"]) or None,
                "released": (released or "")[:10] or None,
                "movements": r["movements"].split(",") if r["movements"] else [],
            })
        return out

    def cards(self, workout_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        """Short details for these workouts (coach, length, description, movement ids), keyed by id.

        The description is the workout's own. Program sessions have none (only the program has one, the same
        for every session), so theirs is None.
        """
        wanted = sorted({w for w in workout_ids if w})
        if not wanted:
            return {}
        marks = ",".join("?" * len(wanted))
        with self._connect() as db:
            rows = db.execute(f"""
                SELECT w.id, w.title, w.program_id, p.name AS program, w.week, w.day, c.name AS coach,
                       COALESCE(w.level, p.level) AS level, w.duration,
                       w.training_type, p.record AS program_record, w.record,
                       (SELECT GROUP_CONCAT(movement_id) FROM workout_movements m WHERE m.workout_id = w.id) AS movements
                FROM workouts w
                LEFT JOIN programs p ON p.id = w.program_id
                LEFT JOIN coaches c ON c.id = COALESCE(w.coach_id, p.coach_id)
                WHERE w.id IN ({marks})
            """, wanted).fetchall()
        out = {}
        for r in rows:
            record = _record(r["record"])
            out[r["id"]] = {
                "title": r["title"], "programId": r["program_id"], "program": r["program"], "week": r["week"],
                "day": r["day"], "coach": r["coach"], "level": (r["level"] or "").title() or None,
                "duration": r["duration"],
                "type": r["training_type"] or _record(r["program_record"]).get("primaryTrainingTypeName"),
                "description": record.get("shortDescription") or record.get("description") or None,
                "targetArea": record.get("targetArea"),
                "movementIds": _ordered_movements(record.get("movementIds"), r["movements"]),
            }
        return out

    def movement_counts(self) -> Dict[str, Dict[str, int]]:
        """For each movement, how many current library workouts use it and how many programs those are in.

        Counts the same workouts the library page lists: program sessions one by one, as well as single workouts.
        """
        with self._connect() as db:
            rows = db.execute("""
                SELECT m.movement_id, COUNT(DISTINCT w.id) AS workouts, COUNT(DISTINCT w.program_id) AS programs
                FROM workout_movements m
                JOIN workouts w ON w.id = m.workout_id
                LEFT JOIN programs p ON p.id = w.program_id
                WHERE w.retired_at IS NULL AND (w.program_id IS NULL OR p.retired_at IS NULL)
                GROUP BY m.movement_id
            """).fetchall()
        return {r["movement_id"]: {"workouts": r["workouts"], "programs": r["programs"]} for r in rows}

    def workouts_with_movements(self, movement_ids: Iterable[str]) -> List[Dict[str, Any]]:
        """Current workouts that include every one of these movements, with their program if any."""
        wanted = sorted({m for m in movement_ids if m})
        if not wanted:
            return []
        marks = ",".join("?" * len(wanted))
        with self._connect() as db:
            rows = db.execute(f"""
                SELECT w.id, w.title, w.program_id, p.name AS program, w.week, w.day, w.coach_id, c.name AS coach,
                       w.level, w.duration
                FROM workouts w
                JOIN workout_movements m ON m.workout_id = w.id AND m.movement_id IN ({marks})
                LEFT JOIN programs p ON p.id = w.program_id
                LEFT JOIN coaches c ON c.id = w.coach_id
                WHERE w.retired_at IS NULL
                GROUP BY w.id HAVING COUNT(DISTINCT m.movement_id) = ?
                ORDER BY p.name, w.week, w.day, w.title
            """, (*wanted, len(wanted))).fetchall()
        return [dict(row) for row in rows]


def _record(saved: Optional[str]) -> Dict[str, Any]:
    """One of Tonal's records as saved, or {} if there isn't one."""
    try:
        record = json.loads(saved) if saved else None
    except ValueError:
        record = None
    return record if isinstance(record, dict) else {}


def _ordered_movements(ordered: Any, saved: Optional[str]) -> List[str]:
    """A workout's movement ids in Tonal's order (its record lists them as they come), then any others saved."""
    first = [m for m in ordered if isinstance(m, str)] if isinstance(ordered, list) else []
    rest = [m for m in (saved or "").split(",") if m and m not in first]
    return list(dict.fromkeys(first)) + rest


def fetch_movement(client, movement_id: str) -> Optional[Dict[str, Any]]:
    """One movement's own record, which Tonal gives even for movements its list leaves out. None if it's unusable.

    pytonal has no call for it yet (TODO: add get_movement() there), so ask directly.
    """
    get = getattr(client, "get_movement", None)
    record = get(movement_id) if get else client._request(
        "GET", "/v6/movements/" + quote(movement_id, safe="")).json()
    return record if isinstance(record, dict) and record.get("id") == movement_id else None


def _program_list(client) -> Any:
    """Tonal's list of programs. pytonal has no call for it yet (TODO: add get_programs() there), so ask directly."""
    get = getattr(client, "get_programs", None)
    if get:
        return get()
    response = client._request("GET", "/v6/programs")
    if response.status_code >= 400:
        raise TonalApiError(response.status_code, "GET", "/v6/programs", response.text[:200], response)
    return response.json()


def default_library_db_path() -> Optional[Path]:
    """The library's SQLite file: library.sqlite3 in the data folder. None if TONALWEB_DATA_DIR is off."""
    return data_file(LIBRARY_FILE)


def default_library_database() -> Optional[Database]:
    """Where the settings say to keep the library, or None if it's turned off."""
    return configured_database(LIBRARY_FILE)


def main(argv=None) -> None:
    """`tonalweb-library`: how much of Tonal's library is saved."""
    import argparse
    parser = argparse.ArgumentParser(description="Show how much of Tonal's workout library Tonal Planner has saved.")
    parser.add_argument("--path", help="a SQLite library file (default: the database chosen in the settings)")
    args = parser.parse_args(argv)
    database = SqliteDatabase(args.path) if args.path else default_library_database()
    if not database or not database.exists():
        print("No saved library yet.")
        return
    for key, value in LibraryStore(database).status().items():
        print(f"{key:>16}: {value}")


if __name__ == "__main__":
    main()
