"""Tonal's Strength Score, shaped for the Strength page: history, today's breakdown, and the benchmark."""

from typing import Any, Dict, Iterable, List, Optional

# Region order everywhere on the page, and Tonal's names for them in the current-score payload.
REGIONS = [("upper", "Upper", "Upper Body"), ("core", "Core", "Core"), ("lower", "Lower", "Lower Body")]
HISTORY_COLUMNS = ["date", "time", "overall", "upper", "core", "lower", "activityId"]


def _score(value: Any) -> Optional[int]:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def shape_history(rows: Iterable[Any]) -> List[list]:
    """Score history, oldest first, as rows of HISTORY_COLUMNS. activityTime already carries the local offset."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        when = str(row.get("activityTime") or "")
        overall = _score(row.get("overall"))
        if len(when) < 10 or overall is None:
            continue
        out.append([when[:10], when[11:16], overall, _score(row.get("upper")), _score(row.get("core")),
                    _score(row.get("lower")), row.get("workoutActivityId")])
    out.sort(key=lambda r: (r[0], r[1]))
    return out


def shape_current(rows: Iterable[Any]) -> Optional[Dict[str, Any]]:
    """Today's overall score and each region's score with its muscle-group (family) scores, weakest flagged."""
    by_region = {str(r.get("strengthBodyRegion")): r for r in rows or [] if isinstance(r, dict)}
    if not by_region:
        return None
    regions = []
    for key, label, tonal_name in REGIONS:
        row = by_region.get(tonal_name)
        if not row:
            continue
        families = [{"name": f.get("strengthFamily"), "score": _score(f.get("score"))}
                    for f in row.get("familyActivity") or []
                    if isinstance(f, dict) and f.get("strengthFamily") and _score(f.get("score")) is not None]
        families.sort(key=lambda f: -f["score"])
        regions.append({"key": key, "name": label, "score": _score(row.get("score")), "families": families})
    every = [f for r in regions for f in r["families"]]
    weakest = min(every, key=lambda f: f["score"])["name"] if every else None
    overall = by_region.get("Overall")
    return {"overall": _score(overall.get("score")) if overall else None, "regions": regions, "weakest": weakest}


def shape_distribution(payload: Any) -> Optional[Dict[str, Any]]:
    """Percentile and the curve of all members' scores as [score, share %] points."""
    if not isinstance(payload, dict):
        return None
    points = [[_score(p.get("score")), round(float(p.get("yValue") or 0), 3)]
              for p in payload.get("distributionPoints") or [] if isinstance(p, dict) and _score(p.get("score")) is not None]
    points.sort(key=lambda p: p[0])
    return {"score": _score(payload.get("overallScore")), "percentile": _score(payload.get("percentile")),
            "points": points}


def gender_label(value: Any) -> Optional[str]:
    """Tonal's profile says MALE/FEMALE; its benchmark wants Male/Female."""
    text = str(value or "").strip().lower()
    return {"male": "Male", "female": "Female"}.get(text)
