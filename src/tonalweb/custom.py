"""Turns the builder's draft (from custom-draft.js) into the blocks pytonal's build_workout_sets() takes.

The draft comes from the browser, so everything in it is checked here: the name, the movements (they must be in
Tonal's catalog), sets and targets, and the modes (one weight mode at a time, none Tonal disables for the movement).
"""

from typing import Any, Dict, List

from .history import MODE_FLAGS

MAX_TITLE = 80
MAX_SETS = 10
MAX_MOVEMENTS = 60
WEIGHT_MODES = ("flex", "eccentric", "chains")
ASSIST_MODES = ("spotter", "burnout", "dropSet")
MODE_NAMES = {"flex": "Smart Flex", "eccentric": "Eccentric", "chains": "Chains", "spotter": "Spotter",
              "burnout": "Burnout", "dropSet": "Drop set"}
# The draft's mode names, as pytonal spells them.
PYTONAL_MODES = {"dropSet": "drop_set"}
REPS = (1, 50)
SECONDS = (5, 300)


class DraftError(ValueError):
    """The draft can't be sent; the message is shown to the user as is."""


def clean_title(title: Any) -> str:
    if not isinstance(title, str) or not title.strip():
        raise DraftError("Give your custom a name before sending it to Tonal.")
    title = " ".join(title.split())
    if len(title) > MAX_TITLE:
        raise DraftError(f"The name can be at most {MAX_TITLE} characters.")
    return title


def draft_blocks(draft: Any, catalog: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """pytonal blocks for a draft. Empty blocks are skipped. Raises DraftError for anything Tonal wouldn't take."""
    if not isinstance(draft, dict) or not isinstance(draft.get("blocks"), list):
        raise DraftError("That custom couldn't be read. Reload the page and try again.")
    by_id = {m.get("id"): m for m in catalog if m.get("id")}

    blocks: List[Dict[str, Any]] = []
    count = 0
    for block_number, block in enumerate(draft["blocks"], start=1):
        if not isinstance(block, dict) or not isinstance(block.get("items"), list):
            raise DraftError("That custom couldn't be read. Reload the page and try again.")
        sets = block.get("sets")
        if not isinstance(sets, int) or isinstance(sets, bool) or not 1 <= sets <= MAX_SETS:
            raise DraftError(f"Block {block_number} needs 1 to {MAX_SETS} sets.")
        exercises = [_exercise(item, sets, by_id) for item in block["items"]]
        count += len(exercises)
        if exercises:
            blocks.append({"exercises": exercises})

    if not count:
        raise DraftError("Add at least one movement before sending it to Tonal.")
    if count > MAX_MOVEMENTS:
        raise DraftError(f"A custom can have at most {MAX_MOVEMENTS} movements here.")
    return blocks


def _exercise(item: Any, sets: int, by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(item, dict):
        raise DraftError("That custom couldn't be read. Reload the page and try again.")
    movement = by_id.get(item.get("movementId"))
    name = item.get("name") if isinstance(item.get("name"), str) else "A movement"
    if movement is None:
        raise DraftError(f"{name} isn't in Tonal's movement library any more. Remove it and try again.")
    name = movement.get("name") or name

    # A lift can run for time at the usual weight (item "timed"), as in Tonal's own workouts.
    lift_for_time = movement.get("countReps") is not False and item.get("timed") is True
    timed = movement.get("countReps") is False or lift_for_time
    low, high = SECONDS if timed else REPS
    targets = item.get("targets")
    if (not isinstance(targets, list) or len(targets) != sets
            or not all(isinstance(t, int) and not isinstance(t, bool) and low <= t <= high for t in targets)):
        unit = "seconds" if timed else "reps"
        raise DraftError(f"{name} needs {sets} set{'s' if sets != 1 else ''} of {low} to {high} {unit}.")

    modes = {mode: item.get(mode) is True for mode in WEIGHT_MODES + ASSIST_MODES}
    if sum(modes[m] for m in WEIGHT_MODES) > 1:
        raise DraftError(f"{name} can use one weight mode at a time (Smart Flex, Eccentric or Chains).")
    on_machine = movement.get("onMachineInfo")
    for mode, on in modes.items():
        disabled = not isinstance(on_machine, dict) or on_machine.get(MODE_FLAGS[mode]) is True
        if on and disabled:
            raise DraftError(f"Tonal doesn't offer {MODE_NAMES[mode]} for {name}.")

    exercise: Dict[str, Any] = {"movement_id": movement["id"], "sets": sets,
                                ("duration" if timed else "reps"): list(targets),
                                "warm_up": item.get("warmUp") is True}
    if lift_for_time:
        exercise["timed"] = True
    exercise.update({PYTONAL_MODES.get(mode, mode): True for mode, on in modes.items() if on})
    if modes["dropSet"] and item.get("dropLast") is True and sets > 1:
        # Regular sets, then the drop set on the last one, as in Tonal's coach workouts (which also turn Spotter off
        # for the drop). Tonal's app builder can only make every set a drop set.
        last_only = [False] * (sets - 1) + [True]
        exercise["drop_set"] = last_only
        if modes["spotter"]:
            exercise["spotter"] = [not drop for drop in last_only]
    return exercise
