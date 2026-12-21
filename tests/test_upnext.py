from tonalweb.upnext import planned_workouts


def day(date, *tiles, **extra):
    return {"date": date, "tiles": list(tiles), **extra}


def tile(workout_id, kind="PROGRAM_WORKOUT", **extra):
    return {"type": kind, "workoutId": workout_id, "title": workout_id, **extra}


def test_keeps_planned_workouts_from_today_in_date_order_up_to_the_limit():
    calendar = {"dailySchedules": [
        day("2026-12-24", tile("d")), day("2026-12-21", tile("a"), tile("b")), day("2026-12-20", tile("past")),
        day("2026-12-23", tile("c")), day("2026-12-25", tile("e")),
    ]}
    assert [w["workoutId"] for w in planned_workouts(calendar, "2026-12-21")] == ["a", "b", "c", "d"]
    assert [w["workoutId"] for w in planned_workouts(calendar, "2026-12-21", limit=2)] == ["a", "b"]


def test_skips_done_and_suggested_workouts_and_keeps_only_todays_daily_lift():
    calendar = {"dailySchedules": [
        day("2026-12-21", tile("done", completed=True), tile("summary", "CUSTOM_WORKOUT_SUMMARY"),
            tile("lift", "DAILY_LIFT_WORKOUT"), {"type": "WORKOUT"}, "junk", recommendationType="ACTIVE"),
        day("2026-12-22", tile("suggested", "WORKOUT"), tile("lift", "DAILY_LIFT_WORKOUT"),
            recommendationType="RECOVERY"),
        day("2026-12-23", tile("scheduled", "WORKOUT", duration="764")),
    ]}
    found = planned_workouts(calendar, "2026-12-21")
    assert [w["workoutId"] for w in found] == ["lift", "scheduled"] and found[1]["duration"] == 764
    assert found[0]["dailyLift"] and not found[1]["dailyLift"]


def test_handles_an_empty_or_odd_calendar():
    assert planned_workouts(None, "2026-12-21") == []
    assert planned_workouts({"dailySchedules": None}, "2026-12-21") == []
