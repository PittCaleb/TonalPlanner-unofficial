"""Up next: the next workouts on a user's Tonal calendar, for the dashboard.

Tonal's calendar (``get_calendar``) gives one entry per day with tiles. Planned workouts are the enrolled
program's sessions and anything scheduled; Tonal also fills open days with suggestions (those days carry a
``recommendationType``), which don't count as planned here. Tonal's "Daily Lift", built for the user each day, is
kept for today only: Tonal rebuilds it under the same workout ID every day, so a later day's tile shows today's.
"""

from typing import Any, Dict, List

DAILY_LIFT = "DAILY_LIFT_WORKOUT"


def planned_workouts(calendar: Any, today: str, limit: int = 4) -> List[Dict[str, Any]]:
    """The next `limit` planned, not yet done workouts from today on, in date order."""
    days = calendar.get("dailySchedules") if isinstance(calendar, dict) else None
    out: List[Dict[str, Any]] = []
    for day in sorted((d for d in days or [] if isinstance(d, dict)), key=lambda d: str(d.get("date") or "")):
        date = str(day.get("date") or "")
        if date < today:
            continue
        for tile in day.get("tiles") or []:
            if not isinstance(tile, dict) or not tile.get("workoutId") or tile.get("completed"):
                continue
            daily_lift = tile.get("type") == DAILY_LIFT
            if daily_lift and date != today:
                continue
            if not daily_lift and (day.get("recommendationType") or str(tile.get("type") or "").endswith("_SUMMARY")):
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
                "dailyLift": daily_lift,
            })
            if len(out) >= limit:
                return out
    return out


def _seconds(value: Any):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
