"""Up next: the next workouts on a user's Tonal calendar, for the dashboard.

Tonal's calendar (``get_calendar``) gives one entry per day with tiles. Planned workouts are the enrolled
program's sessions and anything scheduled; Tonal also fills open days with suggestions (those days carry a
``recommendationType``) and offers a "Daily Lift" built for the user, and neither counts as planned here.
"""

from typing import Any, Dict, List

SKIPPED_TYPES = {"DAILY_LIFT_WORKOUT"}


def planned_workouts(calendar: Any, today: str, limit: int = 4) -> List[Dict[str, Any]]:
    """The next `limit` planned, not yet done workouts from today on, in date order."""
    days = calendar.get("dailySchedules") if isinstance(calendar, dict) else None
    out: List[Dict[str, Any]] = []
    for day in sorted((d for d in days or [] if isinstance(d, dict)), key=lambda d: str(d.get("date") or "")):
        date = str(day.get("date") or "")
        if date < today or day.get("recommendationType"):
            continue
        for tile in day.get("tiles") or []:
            if not isinstance(tile, dict) or not tile.get("workoutId") or tile.get("completed"):
                continue
            if tile.get("type") in SKIPPED_TYPES or str(tile.get("type") or "").endswith("_SUMMARY"):
                continue
            program = tile.get("programWorkoutsData") if isinstance(tile.get("programWorkoutsData"), dict) else {}
            out.append({
                "date": date,
                "workoutId": tile["workoutId"],
                "title": tile.get("title"),
                "duration": _seconds(tile.get("duration")),
                "targetArea": tile.get("targetArea"),
                "program": program.get("programName"),
                "programId": program.get("programId"),
                "custom": str(tile.get("type") or "").startswith("CUSTOM"),
            })
            if len(out) >= limit:
                return out
    return out


def _seconds(value: Any):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
