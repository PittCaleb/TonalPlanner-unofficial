"""Names a workout's program and coach from Tonal's public workout, program and coach records.

Tonal's activity feed only names the program and coach for the newest 50 entries. Every workout's
own record, though, carries a coachId and programId, which Tonal's program and coach records turn
into names. Those records are Tonal's catalog, the same for everyone, so holding them in memory
stores nothing about any user; it just means each one is fetched once rather than on every load.
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable

import requests
from pytonal_unofficial import TonalApiError, TonalAuthError, TonalClient

logger = logging.getLogger(__name__)

# Statuses that mean "there's no such record", which are worth remembering; others may pass.
MISSING = {400, 403, 404}


class WorkoutLibrary:
    """Program and coach names for workouts, cached across users and requests."""

    # Six at a time is Tonal's sweet spot: ten took 20s for 400 workouts where six took 7s.
    def __init__(self, ttl_seconds: int = 24 * 3600, workers: int = 6):
        self.ttl_seconds = ttl_seconds
        self.workers = workers
        self._lock = threading.Lock()
        self._workouts: Dict[str, tuple] = {}   # workout id -> (loaded_at, info or None)
        self._programs: Dict[str, tuple] = {}   # program id -> (loaded_at, program or None)
        self._coaches: Dict[str, Dict[str, Any]] = {}
        self._coaches_at = 0.0

    def labels(self, client: TonalClient, workout_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        """{workout id: {"title", "program", "coach", "programId", "coachId", "week", "day"}} for those Tonal could name.

        A record that can't be fetched just leaves that workout without names; only a sign-in
        failure is raised.
        """
        ids = sorted({i for i in workout_ids if i})
        workouts = self._load(client, ids, self._workouts, self._fetch_workout)
        program_ids = sorted({w["programId"] for w in workouts.values() if w and w.get("programId")})
        programs = self._load(client, program_ids, self._programs, self._fetch_program)
        coaches = self.coaches(client)

        out = {}
        for workout_id, info in workouts.items():
            if not info:
                continue
            out[workout_id] = {
                "title": info.get("title"),
                "program": (programs.get(info.get("programId")) or {}).get("name"),
                "coach": (coaches.get(info.get("coachId")) or {}).get("name"),
                "programId": info.get("programId") if programs.get(info.get("programId")) else None,
                "coachId": info.get("coachId") if coaches.get(info.get("coachId")) else None,
                "week": info.get("programWeek"),
                "day": info.get("programDay"),
            }
        return out

    def programs(self, client: TonalClient, program_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        """{program id: program} for those Tonal has: name, level, weeks, sessions and so on."""
        ids = sorted({i for i in program_ids if i})
        return {i: p for i, p in self._load(client, ids, self._programs, self._fetch_program).items() if p}

    def _load(self, client, ids, cache, fetch) -> Dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            fresh = {i: cache[i][1] for i in ids if i in cache and now - cache[i][0] < self.ttl_seconds}
        missing = [i for i in ids if i not in fresh]
        if missing:
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                results = list(pool.map(lambda i: (i, fetch(client, i)), missing))
            with self._lock:
                for i, (ok, value) in results:
                    if ok:
                        cache[i] = (time.monotonic(), value)
                        fresh[i] = value
        return fresh

    @staticmethod
    def _fetch(get, item_id: str):
        """(True, record) when Tonal answered, including (True, None) for no such record; (False, None) otherwise."""
        try:
            record = get(item_id)
        except TonalAuthError:
            raise
        except TonalApiError as error:
            if getattr(error, "status", None) in MISSING:
                return True, None
            logger.warning("Tonal record %s could not be loaded: %s", item_id, getattr(error, "status", None))
            return False, None
        except requests.RequestException as error:
            logger.warning("Tonal record %s could not be loaded: %s", item_id, type(error).__name__)
            return False, None
        return True, record if isinstance(record, dict) else None

    def _fetch_workout(self, client, workout_id):
        ok, record = self._fetch(client.get_library_workout, workout_id)
        if not record:
            return ok, None
        return True, {key: record.get(key) for key in ("title", "programId", "coachId", "programWeek", "programDay")}

    def _fetch_program(self, client, program_id):
        get = getattr(client, "get_program", None)
        if get is None:   # pytonal before get_program
            return False, None
        ok, record = self._fetch(get, program_id)
        name = _text((record or {}).get("name") or (record or {}).get("title"))
        if not name:
            return ok, None
        sessions = []
        for item in record.get("programWorkouts") or []:
            if isinstance(item, dict) and item.get("workoutId"):
                sessions.append({"workoutId": item["workoutId"], "week": item.get("programWeek"),
                                 "day": item.get("programDay"), "title": _text(item.get("workoutTitle"))})
        sessions.sort(key=lambda x: (x["week"] or 0, x["day"] or 0))
        return True, {
            "id": program_id,
            "name": name,
            "description": _text(record.get("description")),
            "level": _text(record.get("level")),
            "weeks": record.get("weeks"),
            "workoutsPerWeek": record.get("workoutsPerWeek"),
            "coachIds": [c for c in record.get("coachIds") or [record.get("coachId")] if c],
            "sessions": sessions,
        }

    def coaches(self, client: TonalClient) -> Dict[str, Dict[str, Any]]:
        """{coach id: coach} for every Tonal coach: name, training style, bio and so on."""
        with self._lock:
            if self._coaches and time.monotonic() - self._coaches_at < self.ttl_seconds:
                return self._coaches
        try:
            records = client.get_coaches()
        except TonalAuthError:
            raise
        except requests.RequestException as error:
            logger.warning("Tonal's coach list could not be loaded: %s", type(error).__name__)
            return self._coaches
        coaches = {}
        for coach in records if isinstance(records, list) else []:
            if not isinstance(coach, dict) or not coach.get("id"):
                continue
            name = _text(coach.get("name")) or _text(" ".join(
                p for p in (coach.get("firstName"), coach.get("lastName")) if isinstance(p, str)))
            if not name:
                continue
            handle = _text(coach.get("instagramHandle"))
            coaches[coach["id"]] = {
                "id": coach["id"],
                "name": name,
                "trainingStyle": _text(coach.get("trainingStyle")),
                "about": _text(coach.get("about")),
                "instagram": handle.lstrip("@") if handle else None,
                "active": coach.get("active") is not False,
                "guest": bool(coach.get("isGuest")),
            }
        with self._lock:
            self._coaches, self._coaches_at = coaches, time.monotonic()
        return coaches


def _text(value: Any) -> Any:
    return value.strip() if isinstance(value, str) and value.strip() else None
