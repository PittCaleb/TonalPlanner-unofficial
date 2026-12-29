"""Turns raw Tonal workout activities and the movement catalog into movement and workout history.

Each workout activity carries ``beginTime``, ``timezone`` and a ``workoutSetActivity`` list. Each
row of that list is one set, or one side of a set: single-arm and single-leg movements log a row
per side, which ``performed_sets`` merges back into one set (the same way tonal-mcp does).
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "America/New_York"

# Raise this when the history sent to the browser changes: its shape, or how anything in it is worked out. Browsers
# keep the finished numbers and only add new workouts to them, so without it old and new math would be mixed. Each
# browser then reads the whole history once more.
DATA_VERSION = 25

# Each session is sent to the browser as a compact row, in this column order.
SESSION_COLUMNS = ["date", "time", "activityId", "sets", "reps", "volume", "maxWeight", "best1rm", "setList", "pr",
                   "recovery", "seconds"]

# Set modes, in the order their badges are shown: (set field, badge code). Burnout is left out (Caleb's call): the
# flag only says it was switched on, and the weight rarely drops (2 of 102 burnout sets sampled), so a badge on
# every such set is noise. Burnout sets count toward 1RM and PRs like any working set.
SET_MODES = [("warmUp", "W"), ("dropSet", "D"), ("flex", "SF"), ("eccentric", "E"), ("chains", "C")]


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _optional_number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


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


def activity_mark(activity: Dict[str, Any]) -> str:
    """Identifies a workout and what was done in it, so a saved copy can be checked against Tonal's."""
    rows = [row for row in activity.get("workoutSetActivity") or [] if isinstance(row, dict)]
    return ":".join(str(part) for part in (
        activity.get("id"), len(rows), sum(int(_number(row.get("repCount"))) for row in rows),
        round(_number(activity.get("totalVolume")))))


def movement_info(movement: Dict[str, Any]) -> Dict[str, Any]:
    """The catalog fields Tonal Planner shows and filters on, for one movement."""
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
        # Known to be off the machine, so Tonal can't have measured a weight. False when the catalog doesn't say.
        "noWeight": movement.get("onMachine") is False,
        # Always done for time, never reps, like planks and marches. The weight is real if it's on the machine.
        "timed": movement.get("countReps") is False,
        # How its reps are counted.
        "isTwoSided": bool(movement.get("isTwoSided")),
        "isAlternating": bool(movement.get("isAlternating")),
        # Not in Tonal's own list (see CatalogCache.find), so a custom can't use it and it gets no + button.
        "unlisted": bool(movement.get("unlisted")) or not _clean(movement.get("name")),
    }


def builder_movement(movement: Dict[str, Any]) -> Dict[str, Any]:
    """movement_info plus what the custom workout builder needs to know: how the movement is counted."""
    info = movement_info(movement)
    on_machine = movement.get("onMachineInfo")
    off_machine = [_clean(a) for a in movement.get("offMachineAccessories") or [] if _clean(a)]
    if isinstance(on_machine, dict):
        disabled = [mode for mode, flag in MODE_FLAGS.items() if on_machine.get(flag) is True]
    else:
        disabled = list(MODE_FLAGS)  # off the machine: no weight or assistance modes at all
    info.update(
        countReps=movement.get("countReps") is not False,
        bench="Bench" in off_machine,
        offMachine=off_machine,
        disabledModes=disabled,
    )
    return info


# The builder's mode names and the onMachineInfo flag that says Tonal doesn't offer it for a movement.
MODE_FLAGS = {
    "flex": "smartFlexDisabled",
    "eccentric": "eccentricDisabled",
    "chains": "chainsDisabled",
    "spotter": "spotterDisabled",
    "burnout": "burnoutDisabled",
    "dropSet": "dropSetsDisabled",
}


def movement_details(movement: Dict[str, Any]) -> Dict[str, Any]:
    """Everything in movement_info plus the longer text, for the movement page."""
    details = movement_info(movement)
    details.update(
        shortName=_clean(movement.get("shortName")),
        descriptionHow=_clean(movement.get("descriptionHow")),
        descriptionWhy=_clean(movement.get("descriptionWhy")),
        skillLevel=movement.get("skillLevel") if isinstance(movement.get("skillLevel"), (int, float)) else None,
        countReps=movement.get("countReps") is not False,
    )
    return details


# --- Sets ---

RECOVERY = "R"


# Sets left out of a movement's best 1RM (and so its PRs): a warm-up is light on purpose, and a drop set lowers the
# weight partway through while Tonal still scores all its reps at the starting weight, which inflates its 1RM.
# Burnouts count (Caleb's call): only the last reps of a burnout are lighter.
NOT_FOR_1RM = ("W", "D")


def working_1rm(sets: List[Dict[str, Any]]) -> float:
    """Best estimated 1RM from working sets: warm-ups and drop sets say nothing reliable about strength."""
    return max((s["oneRepMax"] for s in sets if not any(m in s["modes"] for m in NOT_FOR_1RM)), default=0.0)


def is_recovery(activity: Dict[str, Any]) -> bool:
    """Whether the workout was done in Tonal's recovery mode (lighter weights by design)."""
    return bool(activity.get("recoveryWeight"))


def mark_recovery(sets: List[Dict[str, Any]], recovery: bool) -> List[Dict[str, Any]]:
    """Recovery mode is set per workout, so every set in it gets the recovery code."""
    if recovery:
        for s in sets:
            if RECOVERY not in s["modes"]:
                s["modes"].append(RECOVERY)
    return sets

def performed_sets(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merges per-side rows into one set each, in the order the sets were done.

    Rows belong to the same set when they share block, set group and repetition. A merged set
    takes the higher reps and weights of its sides and adds their volume.
    """
    merged: Dict[Tuple, Dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        block, repetition = row.get("blockNumber"), row.get("repetition")
        key = (row.get("movementId"), block, row.get("setGroup") or 0, repetition) \
            if block is not None and repetition is not None else ("row", index)
        volume = _number(row.get("totalVolume")) or _number(row.get("volume"))
        # The time really spent, or the time it was set for if Tonal didn't record that. Tonal bases a timed row's
        # volume on the time spent, so a row without any wasn't done.
        seconds = int(_number(row.get("duration")) or _number(row.get("prescribedDuration"))) if volume > 0 else 0
        modes = [code for field, code in SET_MODES if row.get(field)]
        extra = max(_number(row.get("eccentricWeight")), _number(row.get("chainsWeight")),
                    _number(row.get("romWeight")))
        current = merged.get(key)
        if current is None:
            merged[key] = {
                "movementId": row.get("movementId"),
                "block": block,
                "reps": int(_number(row.get("repCount"))),
                "targetReps": _optional_number(row.get("prescribedReps")),
                "targetSeconds": _optional_number(row.get("prescribedDuration")),
                "maxWeight": _number(row.get("maxWeight")),
                "avgWeight": _number(row.get("avgWeight")),
                "oneRepMax": _number(row.get("oneRepMax")),
                "baseWeight": _number(row.get("baseWeight")),
                "volume": volume,
                "seconds": seconds,       # both sides together
                "sideSeconds": seconds,   # the longer side
                "modes": modes,
                "extra": extra,
                "sides": 1,
                "sidesDone": int(_number(row.get("repCount")) > 0),
            }
            continue
        current["reps"] = max(current["reps"], int(_number(row.get("repCount"))))
        current["maxWeight"] = max(current["maxWeight"], _number(row.get("maxWeight")))
        current["avgWeight"] = max(current["avgWeight"], _number(row.get("avgWeight")))
        current["oneRepMax"] = max(current["oneRepMax"], _number(row.get("oneRepMax")))
        current["baseWeight"] = max(current["baseWeight"], _number(row.get("baseWeight")))
        current["volume"] += volume
        current["seconds"] += seconds
        current["sideSeconds"] = max(current["sideSeconds"], seconds)
        current["modes"] = [code for _, code in SET_MODES if code in current["modes"] or code in modes]
        current["extra"] = max(current["extra"], extra)
        current["sides"] += 1
        current["sidesDone"] += int(_number(row.get("repCount")) > 0)
    return list(merged.values())


# Tonal reports weight per cable. With handles that's how its screen shows it too (each hand's weight), and rope
# movements hang from one cable, but the bar hangs from both and the screen shows their total. Checked against 569
# real bar sets: volume is always 2 x weight x reps, and about half the weights are half pounds (odd totals cut in
# two), which never happens with handles or the rope. No catalog field says this directly; the accessory does.
BOTH_CABLES_ACCESSORIES = ("StraightBar",)
PER_CABLE_FIELDS = ("maxWeight", "avgWeight", "oneRepMax", "baseWeight", "extra")


def as_shown_on_tonal(sets: List[Dict[str, Any]], accessory: Optional[str]) -> List[Dict[str, Any]]:
    """Doubles the weights and 1RMs of bar sets, so they're the whole bar's. Tonal's volume already counts both
    cables, so it's left alone."""
    if accessory in BOTH_CABLES_ACCESSORIES:
        for s in sets:
            for field in PER_CABLE_FIELDS:
                s[field] *= 2
    return sets


MEASURED_FIELDS = PER_CABLE_FIELDS + ("volume",)


def set_done(performed: Dict[str, Any], no_weight: bool = False) -> bool:
    """Whether any of the set was done. Tonal keeps a row for skipped sets, with no reps, weight or volume. Off the
    machine a weight proves nothing (it's a stand-in), but the volume does: Tonal bases it on the time spent."""
    fields = ("reps", "volume") if no_weight else ("reps", "volume", "baseWeight", "maxWeight")
    return any(performed[field] > 0 for field in fields)


def without_made_up_weight(sets: List[Dict[str, Any]], no_weight: bool) -> List[Dict[str, Any]]:
    """Clears weights, 1RMs and volume for off-machine movements like burpees. Tonal fills them in with a stand-in
    (usually 5 lbs, and about 12.4 lbs of volume a second) and mostly leaves them out of its own workout totals."""
    if no_weight:
        for s in sets:
            for field in MEASURED_FIELDS:
                s[field] = 0.0
    return sets


def without_timed_estimates(sets: List[Dict[str, Any]], timed: bool) -> List[Dict[str, Any]]:
    """Clears 1RMs and volume for timed movements like Suitcase March, and keeps the weight, which is real. With no
    reps to go by, Tonal's 1RM is just the weight that was on (all 225 sets checked), and it leaves their volume out
    of its own workout totals (all 77 workouts checked). Lifts counted in reps that were done for time aren't these."""
    if timed:
        for s in sets:
            s["oneRepMax"] = s["volume"] = 0.0
    return sets


# When Tonal misses the switch to the other side, it logs both sides' reps as one long side (10 + 10 becomes 20) and
# works out a 1RM from all of them. A set over this many reps with nothing on the other side is taken for one of those.
# Shorter one-sided sets are kept, since they could be real; long sets with reps on both sides are real and still count.
MISSED_SWITCH_REPS = 15
MISSED_SWITCH = "ERR"  # the badge code for these sets


def without_missed_switch_1rm(sets: List[Dict[str, Any]], info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Marks sets where Tonal seems to have counted both sides as one, and clears their 1RM. Tonal's own figure
    is kept aside for the workout page: Tonal still goes by it, so it's the number to beat there."""
    one_side_at_a_time = info["isTwoSided"] and not info["isAlternating"]
    for s in sets:
        if one_side_at_a_time and s["sidesDone"] == 1 and s["reps"] > MISSED_SWITCH_REPS:
            s["modes"].append(MISSED_SWITCH)
            s["tonalOneRepMax"] = s["oneRepMax"]
            s["oneRepMax"] = 0.0
    return sets


def real_sets(rows: Iterable[Dict[str, Any]], info: Dict[str, Any], recovery: bool) -> List[Dict[str, Any]]:
    """A movement's sets in one workout with the numbers to show for them; info is its movement_info."""
    sets = performed_sets(rows)
    for s in sets:
        s["done"] = set_done(s, info["noWeight"])  # before the weights are cleared: a timed set may have nothing else to show for it
    sets = without_made_up_weight(as_shown_on_tonal(sets, info["accessory"]), info["noWeight"])
    sets = without_timed_estimates(sets, info["timed"])
    sets = without_missed_switch_1rm(sets, info)
    return mark_recovery(sets, recovery)


def dialed_weight(performed: Dict[str, Any]) -> float:
    """The weight dialed in for a set, as Tonal shows it: not counting what Eccentric, Chains or Smart Flex put on
    top. Rows without a base weight fall back to the heaviest weight less that extra."""
    return performed["baseWeight"] or max(0.0, performed["maxWeight"] - performed["extra"])


def heaviest(sets: List[Dict[str, Any]]) -> float:
    """A movement's heaviest weight in a workout: the most dialed in for any set."""
    return round(max((dialed_weight(s) for s in sets), default=0.0), 1)


def held_seconds(sets: List[Dict[str, Any]], timed: bool) -> int:
    """How long a timed movement was done for in a workout, both sides together. It can differ a little from the
    times the sets were set for. 0 for movements counted in reps."""
    return sum(s["seconds"] for s in sets) if timed else 0


def set_summary(performed: Dict[str, Any]) -> list:
    """One performed set as [reps, weight, mode codes, extra weight, 1RM, base weight]: the weight is
    the set's heaviest, the extra weight is what eccentric, chains or Smart Flex added on top, the 1RM
    is Tonal's estimate for the set, and the base weight is the weight that was dialed in.

    Sets with no reps carry one more value: None if the set wasn't done, or the seconds it was really done for: the
    longer side's if there are two, or the time it was set for if Tonal didn't record that (0 if unknown)."""
    summary = [performed["reps"], round(performed["maxWeight"], 1), performed["modes"], round(performed["extra"], 1),
               round(performed["oneRepMax"], 1), round(performed["baseWeight"], 1)]
    if not performed["reps"]:
        done = performed.get("done", set_done(performed))
        summary.append(int(performed["sideSeconds"] or performed["targetSeconds"] or 0) if done else None)
    return summary


def _rows_by_movement(activity: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in activity.get("workoutSetActivity") or []:
        if isinstance(row, dict) and row.get("movementId"):
            grouped.setdefault(row["movementId"], []).append(row)
    return grouped


PROGRAM_CODE = re.compile(r"^W[O0]?\d+\s*\(\s*W(\d+)\s*D(\d+)\s*\)$", re.IGNORECASE)


def readable_title(title: Optional[str]) -> Optional[str]:
    """Turns Tonal's program codes like "WO6 (W2D3)" into "Week 2 - Day 3"; other titles pass through."""
    match = PROGRAM_CODE.match(title or "")
    return f"Week {int(match.group(1))} - Day {int(match.group(2))}" if match else title


def workout_labels(
        workout_id: Optional[str],
        summary: Optional[Dict[str, Any]] = None,
        preview: Optional[Dict[str, Any]] = None,
        custom_ids: Optional[set] = None,
        library: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Name, program, coach and source of a workout.

    These come from its summary, its activity-feed preview (newest 50 only) and its library record
    (program and coach names looked up from the workout's own record), preferring the library's
    names so one coach doesn't appear under two spellings.

    The source is "Custom" for one of your own workouts, "Free lift" for free lift, "Daily Lift" for Tonal's
    Daily Lift, "Program" when it
    was part of a program, "Guided" for any other coached workout, and "Other" when nothing says.
    """
    summary = summary or {}
    preview = preview or {}
    library = library or {}
    workout_type = _clean(summary.get("workoutType")) or _clean(preview.get("workoutType"))
    program = _clean(library.get("program")) or _clean(preview.get("programName"))
    coach = _clean(library.get("coach")) or _clean(preview.get("coachName"))
    guided = bool(summary.get("isGuidedWorkout") or preview.get("isGuidedWorkout"))
    kind = (workout_type or "").lower()
    if (custom_ids and workout_id in custom_ids) or "custom" in kind:
        source = "Custom"
    elif "free" in kind:
        source = "Free lift"
    elif "daily" in kind:
        source = "Daily Lift"
    elif program:
        source = "Program"
    elif guided or coach:
        source = "Guided"
    else:
        source = "Other"
    return {
        "name": readable_title(_clean(summary.get("name")) or _clean(preview.get("workoutTitle"))
                               or _clean(library.get("title"))),
        "type": workout_type,
        "targetArea": _clean(summary.get("targetArea")) or _clean(preview.get("targetArea")),
        "level": _clean(summary.get("level")) or _clean(preview.get("level")),
        "program": program,
        "coach": coach,
        "programId": library.get("programId"),
        "coachId": library.get("coachId"),
        "week": library.get("week"),
        "day": library.get("day"),
        "source": source,
        "guided": guided,
        "inProgram": bool(summary.get("isInProgram")) or bool(program),
    }


# --- Whole history ---

def build_movement_history(
        activities: Iterable[Dict[str, Any]],
        catalog: Iterable[Dict[str, Any]],
        summaries: Optional[Iterable[Dict[str, Any]]] = None,
        feed: Optional[Iterable[Dict[str, Any]]] = None,
        custom_workout_ids: Optional[Iterable[str]] = None,
        library: Optional[Dict[str, Dict[str, Any]]] = None,
        only_new: bool = False,
) -> Dict[str, Any]:
    """Groups every set of every workout by movement, and lists every workout.

    Movements from the catalog that were never done are included with no sessions, so the page
    can also browse the whole movement library. A session is a 1RM PR when it beat every earlier
    session of that movement; a movement's first session is never a PR.

    Each movement's `best` is its best 1RM so far, unrounded, for judging later workouts against. With only_new the
    activities are just the newest ones, to be added to a history the browser already has (history-merge.js): PRs can't
    be told without the rest, so none are marked, and `bests` has each session's unrounded 1RM for working them out.
    """
    catalog_by_id = {m["id"]: m for m in catalog if isinstance(m, dict) and m.get("id")}
    summaries_by_id = {s["id"]: s for s in summaries or [] if isinstance(s, dict) and s.get("id")}
    previews_by_id = {
        entry["activityId"]: entry["workoutPreview"] for entry in feed or []
        if isinstance(entry, dict) and entry.get("activityId") and isinstance(entry.get("workoutPreview"), dict)
    }
    custom_ids = {i for i in custom_workout_ids or [] if i}

    dated = []
    for activity in activities:
        if isinstance(activity, dict):
            when = local_datetime(activity)
            dated.append((when.strftime("%Y-%m-%d") if when else "", when.strftime("%H:%M") if when else "",
                          activity))
    dated.sort(key=lambda item: (item[0], item[1]))

    sessions_by_movement: Dict[str, List[list]] = {}
    best_so_far: Dict[str, float] = {}
    bests: Dict[str, List[float]] = {}
    workouts = []

    for date, time, activity in dated:
        workout_sets = workout_reps = 0
        workout_volume = 0.0
        prs = []
        movement_ids = []
        recovery = is_recovery(activity)
        for movement_id, rows in _rows_by_movement(activity).items():
            about = movement_info(catalog_by_id.get(movement_id) or {})
            sets = real_sets(rows, about, recovery)
            reps = sum(s["reps"] for s in sets)
            volume = sum(s["volume"] for s in sets)
            best = working_1rm(sets)
            previous = best_so_far.get(movement_id)
            is_pr = previous is not None and best > previous and not only_new
            bests.setdefault(movement_id, []).append(best)
            if best > 0:
                best_so_far[movement_id] = max(previous or 0.0, best)
            if is_pr:
                prs.append(movement_id)
            movement_ids.append(movement_id)
            workout_sets += len(sets)
            workout_reps += reps
            workout_volume += volume
            sessions_by_movement.setdefault(movement_id, []).append([
                date, time, activity.get("id"), len(sets), reps, round(volume),
                heaviest(sets), round(best, 1),
                [set_summary(s) for s in sets], is_pr, recovery, held_seconds(sets, about["timed"]),
            ])

        workout = {
            "id": activity.get("id"),
            "date": date,
            "time": time,
            "duration": _optional_number(activity.get("totalDuration")),
            "timeUnderTension": _optional_number(activity.get("activeDuration")),
            "volume": round(_number(activity.get("totalVolume")) or workout_volume),
            "sets": workout_sets,
            "reps": workout_reps,
            "movements": movement_ids,
            "prs": prs,
            "recovery": recovery,
        }
        workout["workoutId"] = activity.get("workoutId")
        workout.update(workout_labels(activity.get("workoutId"), summaries_by_id.get(activity.get("id")),
                                      previews_by_id.get(activity.get("id")), custom_ids,
                                      (library or {}).get(activity.get("workoutId"))))
        workouts.append(workout)

    movements = []
    for movement_id in set(catalog_by_id) | set(sessions_by_movement):
        info = movement_info(catalog_by_id.get(movement_id) or {"id": movement_id})
        info["sessions"] = sessions_by_movement.get(movement_id, [])
        if only_new:
            info["bests"] = bests.get(movement_id, [])
        else:
            info["best"] = best_so_far.get(movement_id)
        movements.append(info)
    movements.sort(key=lambda m: (-len(m["sessions"]), m["name"].lower(), m["id"]))

    dates = [w["date"] for w in workouts if w["date"]]
    return {
        "version": DATA_VERSION,
        "sessionColumns": SESSION_COLUMNS,
        "workoutCount": len(workouts),
        "firstDate": dates[0] if dates else None,
        "lastDate": dates[-1] if dates else None,
        "movements": movements,
        "workouts": list(reversed(workouts)),
    }


# --- One workout ---

def workout_detail(activity: Dict[str, Any], catalog: Iterable[Dict[str, Any]],
                   summary: Optional[Dict[str, Any]] = None,
                   library: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One workout laid out by block, then movement, then set, with totals and a body-area split."""
    catalog_by_id = {m["id"]: m for m in catalog if isinstance(m, dict) and m.get("id")}
    when = local_datetime(activity)

    blocks: List[Dict[str, Any]] = []
    block_index: Dict[Any, Dict[str, Any]] = {}
    region_volume: Dict[str, float] = {}
    muscle_sets: Dict[str, int] = {}
    total_sets = total_reps = 0
    total_volume = 0.0

    recovery = is_recovery(activity)
    for movement_id, rows in _rows_by_movement(activity).items():
        info = movement_info(catalog_by_id.get(movement_id) or {"id": movement_id})
        sets = real_sets(rows, info, recovery)
        for number, s in enumerate(sets, 1):
            s["number"] = number
        working = [s for s in sets if "W" not in s["modes"] and s["done"]]
        volume = sum(s["volume"] for s in sets)
        entry = dict(info)
        entry.update(
            sets=sets,
            volume=round(volume),
            reps=sum(s["reps"] for s in sets),
            maxWeight=heaviest(sets),
            seconds=held_seconds(sets, info["timed"]),
            best1rm=round(working_1rm(sets), 1),
            sideBySide=any(s["sides"] > 1 for s in sets),
        )
        block_number = sets[0]["block"] if sets else None
        block = block_index.get(block_number)
        if block is None:
            block = {"number": block_number, "movements": [], "volume": 0}
            block_index[block_number] = block
            blocks.append(block)
        block["movements"].append(entry)
        block["volume"] += entry["volume"]

        total_sets += len(sets)
        total_reps += entry["reps"]
        total_volume += volume
        region = info["bodyRegion"] or "Other"
        region_volume[region] = region_volume.get(region, 0.0) + volume
        for muscle in info["muscleGroups"]:
            muscle_sets[muscle] = muscle_sets.get(muscle, 0) + len(working)

    blocks.sort(key=lambda b: (b["number"] is None, b["number"] or 0))
    for position, block in enumerate(blocks, 1):
        block["label"] = f"Block {block['number']}" if block["number"] is not None else f"Block {position}"

    volume_total = round(_number(activity.get("totalVolume")) or total_volume)
    split_total = sum(region_volume.values()) or 1.0
    detail = {
        "id": activity.get("id"),
        "workoutId": activity.get("workoutId"),
        "date": when.strftime("%Y-%m-%d") if when else None,
        "time": when.strftime("%H:%M") if when else None,
        "weekday": when.strftime("%A") if when else None,
        "displayDate": f"{when:%A}, {when:%B} {when.day}, {when.year}" if when else None,
        "displayTime": f"{when.hour % 12 or 12}:{when:%M} {'AM' if when.hour < 12 else 'PM'}" if when else None,
        "duration": _optional_number(activity.get("totalDuration")),
        # Tonal's app calls this time under tension; it's the same number as `timeUnderTension` in its own summary.
        "timeUnderTension": _optional_number(activity.get("activeDuration")),
        "density": workout_density(volume_total, _optional_number(activity.get("totalDuration"))),
        "percentCompleted": _optional_number(activity.get("percentCompleted")),
        "calories": calories_burned(activity),
        "recovery": recovery,
        "hasMissedSwitch": any(MISSED_SWITCH in s["modes"] for b in blocks for m in b["movements"] for s in m["sets"]),
        "volume": volume_total,
        "sets": total_sets,
        "reps": total_reps,
        "movementCount": sum(len(b["movements"]) for b in blocks),
        "blocks": blocks,
        "regions": [
            {"name": name, "volume": round(v), "percent": round(v * 100 / split_total)}
            for name, v in sorted(region_volume.items(), key=lambda item: -item[1])
        ],
        "muscles": sorted(muscle_sets.items(), key=lambda item: (-item[1], item[0])),
    }
    detail.update(workout_labels(activity.get("workoutId"), summary, library=library))
    return detail


def calories_burned(activity: Dict[str, Any]) -> Optional[int]:
    """Tonal's calorie estimate for one workout, from its detail record; None if it has none.

    Tonal sends a list, one entry per estimate ("algorithm"); its own comes first if there are several.
    """
    entries = [c for c in activity.get("calories") or [] if isinstance(c, dict)]
    entries.sort(key=lambda c: c.get("algorithm") != "Tonal")
    for entry in entries:
        value = _optional_number(entry.get("caloriesBurned"))
        if value is not None and value > 0:
            return round(value)
    return None


def workout_density(volume: float, seconds: Optional[float]) -> Optional[int]:
    """Pounds lifted per minute of the whole workout, rest included, as Tonal's app works it out."""
    if not volume or not seconds or seconds <= 0:
        return None
    return round(volume / (seconds / 60))


def format_clock(seconds: Optional[float]) -> Optional[str]:
    """Seconds as "15:26" or "1:18:54"."""
    if seconds is None or seconds <= 0:
        return None
    minutes, rest = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def format_duration(seconds: Optional[float]) -> Optional[str]:
    """Seconds as "1h 05m" or "42m"."""
    if seconds is None or seconds <= 0:
        return None
    minutes = int(round(seconds / 60))
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"
