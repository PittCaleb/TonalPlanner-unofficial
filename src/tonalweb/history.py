"""Turns raw Tonal workout activities and the movement catalog into movement history.

The shapes match what pytonal-unofficial's examples/tonal_analyzer.py reads: each workout
activity carries ``beginTime``, ``timezone`` and a ``workoutSetActivity`` list of sets, and
each set names its ``movementId`` with ``repCount``, ``totalVolume``, ``maxWeight`` and
``oneRepMax``.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "America/New_York"

# Bump when the shape sent to the browser changes, so copies cached in a tab are refetched.
DATA_VERSION = 3

# Each session is sent to the browser as a compact row, in this column order.
SESSION_COLUMNS = ["date", "time", "activityId", "sets", "reps", "volume", "maxWeight", "best1rm", "setList"]

# Set modes, in the order their badges are shown: (set field, badge code).
SET_MODES = [("warmUp", "W"), ("dropSet", "D"), ("flex", "SF"), ("eccentric", "E"), ("chains", "C")]


def set_summary(set_activity: Dict[str, Any]) -> list:
    """One set as [reps, weight, mode codes, extra weight]: the weight is the set's heaviest,
    and the extra weight is what eccentric, chains or Smart Flex added on top, if any."""
    modes = [code for field, code in SET_MODES if set_activity.get(field)]
    extra = max(_number(set_activity.get("eccentricWeight")), _number(set_activity.get("chainsWeight")),
                _number(set_activity.get("romWeight")))
    return [
        int(_number(set_activity.get("repCount"))),
        round(_number(set_activity.get("maxWeight")), 1),
        modes,
        round(extra, 1),
    ]


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def local_datetime(activity: Dict[str, Any]) -> Optional[datetime]:
    """The workout's start time in the timezone it was done in."""
    raw = str(activity.get("beginTime") or "").strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(str(activity.get("timezone") or DEFAULT_TZ))
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo(DEFAULT_TZ)
    return moment.astimezone(zone)


def movement_info(movement: Dict[str, Any]) -> Dict[str, Any]:
    """The catalog fields TonalWeb shows and filters on, for one movement."""
    on_machine = movement.get("onMachineInfo") or {}
    muscles = [m for m in (_clean(x) for x in movement.get("muscleGroups") or []) if m]
    training = [t for t in (_clean(x) for x in movement.get("trainingTypes") or []) if t]
    return {
        "id": movement.get("id"),
        "name": _clean(movement.get("name")) or "Unknown movement",
        "bodyRegion": _clean(movement.get("bodyRegionDisplay")) or _clean(movement.get("bodyRegion")),
        "pushPull": _clean(movement.get("pushPull")),
        "armAngle": _clean(on_machine.get("armAngle")),
        "accessory": _clean(on_machine.get("accessory")) or _clean(movement.get("accessory")),
        "family": _clean(movement.get("familyDisplay")) or _clean(movement.get("family")),
        "muscleGroups": muscles,
        "trainingTypes": training,
        "onMachine": bool(movement.get("onMachine")),
    }


def movement_details(movement: Dict[str, Any]) -> Dict[str, Any]:
    """Everything in movement_info plus the longer text, for the movement page."""
    details = movement_info(movement)
    details.update(
        shortName=_clean(movement.get("shortName")),
        descriptionHow=_clean(movement.get("descriptionHow")),
        descriptionWhy=_clean(movement.get("descriptionWhy")),
        skillLevel=movement.get("skillLevel") if isinstance(movement.get("skillLevel"), (int, float)) else None,
        isTwoSided=bool(movement.get("isTwoSided")),
        isAlternating=bool(movement.get("isAlternating")),
        countReps=movement.get("countReps") is not False,
    )
    return details


def build_movement_history(
        activities: Iterable[Dict[str, Any]],
        catalog: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Groups every set of every workout by movement, one row per movement per workout.

    Movements from the catalog that were never done are included with no sessions, so the
    page can also browse the whole movement library.
    """
    catalog_by_id = {m["id"]: m for m in catalog if isinstance(m, dict) and m.get("id")}
    sessions_by_movement: Dict[str, List[list]] = {}
    workout_dates: List[str] = []

    for activity in activities:
        if not isinstance(activity, dict):
            continue
        when = local_datetime(activity)
        date = when.strftime("%Y-%m-%d") if when else ""
        time = when.strftime("%H:%M") if when else ""
        if date:
            workout_dates.append(date)

        per_movement: Dict[str, Dict[str, float]] = {}
        for set_activity in activity.get("workoutSetActivity") or []:
            movement_id = set_activity.get("movementId") if isinstance(set_activity, dict) else None
            if not movement_id:
                continue
            totals = per_movement.setdefault(
                movement_id, {"sets": 0, "reps": 0, "volume": 0.0, "maxWeight": 0.0, "best1rm": 0.0, "setList": []})
            summary = set_summary(set_activity)
            totals["sets"] += 1
            totals["reps"] += summary[0]
            totals["setList"].append(summary)
            totals["volume"] += _number(set_activity.get("totalVolume"))
            totals["maxWeight"] = max(totals["maxWeight"], _number(set_activity.get("maxWeight")))
            totals["best1rm"] = max(totals["best1rm"], _number(set_activity.get("oneRepMax")))

        for movement_id, totals in per_movement.items():
            sessions_by_movement.setdefault(movement_id, []).append([
                date,
                time,
                activity.get("id"),
                totals["sets"],
                totals["reps"],
                round(totals["volume"]),
                round(totals["maxWeight"], 1),
                round(totals["best1rm"], 1),
                totals["setList"],
            ])

    movements = []
    for movement_id in set(catalog_by_id) | set(sessions_by_movement):
        info = movement_info(catalog_by_id.get(movement_id) or {"id": movement_id})
        sessions = sorted(sessions_by_movement.get(movement_id, []), key=lambda row: (row[0], row[1]))
        info["sessions"] = sessions
        movements.append(info)
    movements.sort(key=lambda m: (-len(m["sessions"]), m["name"].lower()))

    workout_dates.sort()
    return {
        "version": DATA_VERSION,
        "sessionColumns": SESSION_COLUMNS,
        "workoutCount": len(workout_dates),
        "firstDate": workout_dates[0] if workout_dates else None,
        "lastDate": workout_dates[-1] if workout_dates else None,
        "movements": movements,
    }
