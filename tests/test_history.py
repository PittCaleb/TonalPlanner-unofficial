from tonalweb.history import build_movement_history, set_summary, local_datetime, movement_details, movement_info


def test_local_datetime_uses_the_workout_timezone():
    when = local_datetime({"beginTime": "2026-07-01T02:30:00Z", "timezone": "America/Los_Angeles"})
    assert when.strftime("%Y-%m-%d %H:%M") == "2026-06-30 19:30"


def test_local_datetime_falls_back_on_bad_input():
    assert local_datetime({}) is None
    assert local_datetime({"beginTime": "not a date"}) is None
    when = local_datetime({"beginTime": "2026-07-01T12:00:00Z", "timezone": "Not/AZone"})
    assert when.strftime("%H:%M") == "08:00"


def test_movement_info_reads_the_catalog_fields():
    info = movement_info({
        "id": "m", "name": " Squat ", "bodyRegion": "lower", "bodyRegionDisplay": "Lower",
        "pushPull": "Push", "muscleGroups": ["Quads", "", None, "Glutes"], "family": "squat",
        "familyDisplay": "Squat", "onMachineInfo": {"armAngle": "High", "accessory": "Handles"},
        "trainingTypes": ["Strength"],
    })
    assert info["name"] == "Squat"
    assert info["bodyRegion"] == "Lower"
    assert info["armAngle"] == "High"
    assert info["accessory"] == "Handles"
    assert info["family"] == "Squat"
    assert info["muscleGroups"] == ["Quads", "Glutes"]


def test_movement_details_adds_text_and_flags():
    details = movement_details({"id": "m", "name": "Plank", "countReps": False, "skillLevel": 2,
                                "descriptionWhy": "Core."})
    assert details["countReps"] is False
    assert details["skillLevel"] == 2
    assert details["descriptionWhy"] == "Core."


def test_build_movement_history_orders_sessions_and_movements():
    catalog = [{"id": "a", "name": "Alpha"}, {"id": "b", "name": "Beta"}, {"id": "c", "name": "Unused"}]
    activities = [
        {"id": "w2", "beginTime": "2026-02-01T12:00:00Z", "timezone": "UTC",
         "workoutSetActivity": [{"movementId": "a", "repCount": 5, "totalVolume": 500, "maxWeight": 100,
                                 "oneRepMax": 120}]},
        {"id": "w1", "beginTime": "2026-01-01T12:00:00Z", "timezone": "UTC",
         "workoutSetActivity": [{"movementId": "a", "repCount": 5, "totalVolume": 400, "maxWeight": 80,
                                 "oneRepMax": 100},
                                {"movementId": "b", "repCount": 10, "totalVolume": 300},
                                {"movementId": "ghost", "repCount": 1},
                                {"repCount": 3}]},
        "not a workout",
    ]
    history = build_movement_history(activities, catalog)
    assert history["workoutCount"] == 2
    assert history["firstDate"] == "2026-01-01"
    assert history["lastDate"] == "2026-02-01"
    names = [m["name"] for m in history["movements"]]
    assert names[0] == "Alpha"
    assert "Unknown movement" in names
    assert names[-1] == "Unused"
    alpha = history["movements"][0]
    assert [s[0] for s in alpha["sessions"]] == ["2026-01-01", "2026-02-01"]
    assert alpha["sessions"][1][7] == 120.0
    assert alpha["sessions"][1][8] == [[5, 100.0, [], 0.0]]


def test_build_movement_history_with_nothing():
    history = build_movement_history([], [])
    assert history["movements"] == []
    assert history["firstDate"] is None


def test_set_summary_lists_modes_in_badge_order():
    summary = set_summary({"repCount": 10, "maxWeight": 62.44, "chains": True, "flex": True, "warmUp": True,
                           "chainsWeight": 12.5})
    assert summary == [10, 62.4, ["W", "SF", "C"], 12.5]


def test_set_summary_handles_missing_fields():
    assert set_summary({}) == [0, 0.0, [], 0.0]
