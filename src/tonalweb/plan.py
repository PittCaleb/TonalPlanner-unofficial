"""Turns a Tonal workout's set rows into blocks of movements with their sets, for the Plan Workout readout.

Tonal stores a workout as one row per movement per round. In each block, round 1 holds the warm-up rows
(at weightPercentage 60) and the working sets start at round 2. Alternating movements store their reps for
both sides together, so they're halved here to read per side, as the custom builder and the weight math count
them.
"""

from typing import Any, Dict, List, Optional


def _mode(row: Dict[str, Any]) -> str:
    """The weight mode as weight-grid.js codes it: SF (Smart Flex), C (Chains), E (Eccentric) or "" (Standard)."""
    if row.get("flex"):
        return "SF"
    if row.get("chains"):
        return "C"
    if row.get("eccentric"):
        return "E"
    return ""


def _number(value: Any) -> Optional[int]:
    return int(value) if isinstance(value, (int, float)) and value > 0 else None


def plan_blocks(sets: List[Dict[str, Any]], movements: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{number, movements: [{movementId, name, alternating, onMachine, unlisted, timed, sets: [...]}]}] in workout order.

    Each set: reps (per side for alternating movements), seconds (timed sets), pct (Tonal's weightPercentage,
    100 when not given), level (Aero's resistance level, else None), mode, warmUp, dropSet, burnout, spotter.
    """
    rows = [r for r in sets or [] if isinstance(r, dict) and r.get("movementId")]
    rows.sort(key=lambda r: (r.get("blockNumber") or 0, r.get("round") or 0, r.get("sortOrder") or 0))
    blocks: Dict[int, Dict[str, Any]] = {}
    for row in rows:
        number = row.get("blockNumber") or 0
        block = blocks.setdefault(number, {"number": number, "movements": [], "_by_id": {}})
        movement_id = row["movementId"]
        movement = block["_by_id"].get(movement_id)
        if movement is None:
            info = movements.get(movement_id) or {}
            movement = {
                "movementId": movement_id,
                "name": info.get("name") or "Unknown movement",
                "alternating": bool(info.get("isAlternating")),
                "onMachine": info.get("onMachine") is not False,
                "unlisted": bool(info.get("unlisted")) or not info,
                "timed": False,
                "sets": [],
            }
            block["_by_id"][movement_id] = movement
            block["movements"].append(movement)
        reps = _number(row.get("prescribedReps"))
        if reps and movement["alternating"]:
            reps = max(1, round(reps / 2))
        seconds = _number(row.get("prescribedDuration"))
        if seconds and not reps:
            movement["timed"] = True
        movement["sets"].append({
            "reps": reps,
            "seconds": seconds,
            "pct": _number(row.get("weightPercentage")) or 100,
            "level": _number(row.get("prescribedResistanceLevel")),
            "mode": _mode(row),
            "warmUp": bool(row.get("warmUp")),
            "dropSet": bool(row.get("dropSet")),
            "burnout": bool(row.get("burnout")),
            "spotter": bool(row.get("spotter")),
        })
    out = []
    for number in sorted(blocks):
        block = blocks[number]
        del block["_by_id"]
        out.append(block)
    return out
