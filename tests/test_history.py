import pytest

from tonalweb.history import (build_movement_history, calories_burned, format_clock, format_duration, local_datetime, movement_details,
                              movement_info, performed_sets, set_summary, workout_density,
                              workout_detail)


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
        {"id": "w2", "beginTime": "2026-02-01T12:00:00Z", "timezone": "UTC", "activeDuration": 926,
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
    assert [w["timeUnderTension"] for w in history["workouts"]] == [926, None]   # newest first
    names = [m["name"] for m in history["movements"]]
    assert names[0] == "Alpha"
    assert "Unknown movement" in names
    assert names[-1] == "Unused"
    alpha = history["movements"][0]
    assert [s[0] for s in alpha["sessions"]] == ["2026-01-01", "2026-02-01"]
    assert alpha["sessions"][1][7] == 120.0
    assert alpha["sessions"][1][8] == [[5, 100.0, [], 0.0, 120.0, 0.0]]


def test_build_movement_history_says_how_reps_are_counted():
    catalog = [{"id": "a", "name": "Alpha", "isAlternating": True}, {"id": "b", "name": "Beta", "isTwoSided": True}]
    by_id = {m["id"]: m for m in build_movement_history([], catalog)["movements"]}
    assert (by_id["a"]["isAlternating"], by_id["a"]["isTwoSided"]) == (True, False)
    assert (by_id["b"]["isAlternating"], by_id["b"]["isTwoSided"]) == (False, True)


def test_build_movement_history_with_nothing():
    history = build_movement_history([], [])
    assert history["movements"] == []
    assert history["firstDate"] is None


def test_performed_sets_merges_the_two_sides_of_a_set():
    rows = [
        {"movementId": "a", "blockNumber": 1, "repetition": 1, "sideNumber": 1, "repCount": 10, "maxWeight": 20,
         "totalVolume": 200, "oneRepMax": 30, "eccentric": True},
        {"movementId": "a", "blockNumber": 1, "repetition": 1, "sideNumber": 2, "repCount": 9, "maxWeight": 22,
         "totalVolume": 198, "oneRepMax": 31, "chains": True, "chainsWeight": 4},
        {"movementId": "a", "blockNumber": 1, "repetition": 2, "repCount": 8, "maxWeight": 25, "volume": 200},
    ]
    sets = performed_sets(rows)
    assert len(sets) == 2
    first = sets[0]
    assert (first["reps"], first["maxWeight"], first["volume"], first["oneRepMax"]) == (10, 22, 398, 31)
    assert first["baseWeight"] == 0
    assert first["modes"] == ["E", "C"]
    assert first["sides"] == 2
    assert sets[1]["volume"] == 200


def test_performed_sets_keeps_rows_without_set_numbers_apart():
    sets = performed_sets([{"movementId": "a", "repCount": 5}, {"movementId": "a", "repCount": 5}, "junk"])
    assert len(sets) == 2


def test_set_summary_lists_modes_in_badge_order():
    performed = performed_sets([{"repCount": 10, "maxWeight": 62.44, "chains": True, "flex": True, "warmUp": True,
                                 "chainsWeight": 12.5, "oneRepMax": 80.04, "baseWeight": 50}])[0]
    assert set_summary(performed) == [10, 62.4, ["W", "SF", "C"], 12.5, 80.0, 50.0]


def test_set_summary_handles_missing_fields():
    assert set_summary(performed_sets([{}])[0]) == [0, 0.0, [], 0.0, 0.0, 0.0, None]


def test_build_movement_history_flags_1rm_prs_and_lists_workouts():
    def workout(wid, day, orm):
        return {"id": wid, "beginTime": f"2026-03-{day:02d}T12:00:00Z", "timezone": "UTC", "totalDuration": 600,
                "workoutSetActivity": [{"movementId": "a", "repCount": 5, "oneRepMax": orm, "totalVolume": 100}]}
    history = build_movement_history(
        [workout("w3", 3, 110), workout("w1", 1, 100), workout("w2", 2, 95)],
        [{"id": "a", "name": "Alpha"}],
        [{"id": "w3", "name": "Third", "workoutType": "Strength", "isInProgram": True}],
    )
    pr = history["sessionColumns"].index("pr")
    flags = [s[pr] for s in history["movements"][0]["sessions"]]
    assert flags == [False, False, True]
    newest = history["workouts"][0]
    assert newest["id"] == "w3"
    assert newest["name"] == "Third"
    assert newest["inProgram"] is True
    assert newest["prs"] == ["a"]
    assert newest["volume"] == 100
    assert history["workouts"][1]["name"] is None


def test_workout_detail_groups_by_block_and_splits_volume():
    activity = {
        "id": "w", "workoutId": "lib", "beginTime": "2026-03-02T17:00:00Z", "timezone": "UTC",
        "totalDuration": 3700, "percentCompleted": 100,
        "workoutSetActivity": [
            {"movementId": "squat", "blockNumber": 2, "repetition": 1, "repCount": 8, "maxWeight": 100,
             "totalVolume": 800, "oneRepMax": 120},
            {"movementId": "press", "blockNumber": 1, "repetition": 1, "repCount": 10, "maxWeight": 40,
             "totalVolume": 400, "warmUp": True},
            {"movementId": "press", "blockNumber": 1, "repetition": 2, "repCount": 10, "maxWeight": 50,
             "totalVolume": 500},
        ],
    }
    catalog = [
        {"id": "squat", "name": "Squat", "bodyRegionDisplay": "Lower", "muscleGroups": ["Quads"]},
        {"id": "press", "name": "Press", "bodyRegionDisplay": "Upper", "muscleGroups": ["Shoulders", "Triceps"]},
    ]
    detail = workout_detail(activity, catalog, {"id": "w", "name": "Full Body"})
    assert detail["name"] == "Full Body"
    assert detail["weekday"] == "Monday"
    assert detail["displayDate"] == "Monday, March 2, 2026"
    assert detail["displayTime"] == "5:00 PM"
    assert [b["label"] for b in detail["blocks"]] == ["Block 1", "Block 2"]
    press = detail["blocks"][0]["movements"][0]
    assert [s["number"] for s in press["sets"]] == [1, 2]
    assert press["volume"] == 900
    assert detail["volume"] == 1700
    assert detail["sets"] == 3
    assert detail["regions"][0] == {"name": "Upper", "volume": 900, "percent": 53}
    assert ("Shoulders", 1) in detail["muscles"]  # the warm-up set doesn't count


def test_workout_detail_with_no_sets_or_numbers():
    detail = workout_detail({"id": "w", "workoutSetActivity": [{"movementId": "x", "repCount": 3}]}, [])
    assert detail["blocks"][0]["label"] == "Block 1"
    assert detail["date"] is None
    assert detail["regions"][0]["name"] == "Other"


def _one_set_with(accessory):
    catalog = [{"id": "m", "name": "Move", "onMachineInfo": {"accessory": accessory}}]
    activity = {"id": "w", "beginTime": "2026-12-05T12:00:00Z", "timezone": "UTC", "workoutSetActivity": [
        {"movementId": "m", "blockNumber": 1, "repetition": 1, "repCount": 6, "totalVolume": 414, "baseWeight": 34.5,
         "maxWeight": 40.5, "avgWeight": 36, "eccentricWeight": 6, "oneRepMax": 41.6, "eccentric": True}]}
    return activity, catalog


def test_bar_weights_are_the_whole_bars():
    activity, catalog = _one_set_with("StraightBar")
    session = build_movement_history([activity], catalog)["movements"][0]["sessions"][0]
    assert session[5:8] == [414, 69.0, 83.2]  # volume already counts both cables
    assert session[8] == [[6, 81.0, ["E"], 12.0, 83.2, 69.0]]
    move = workout_detail(activity, catalog)["blocks"][0]["movements"][0]
    assert (move["volume"], move["maxWeight"], move["best1rm"]) == (414, 69.0, 83.2)
    assert (move["sets"][0]["baseWeight"], move["sets"][0]["avgWeight"]) == (69.0, 72.0)


def test_handle_and_rope_weights_are_left_as_tonal_reports_them():
    for accessory in ("Handles", "Rope", None):
        activity, catalog = _one_set_with(accessory)
        session = build_movement_history([activity], catalog)["movements"][0]["sessions"][0]
        assert session[5:8] == [414, 34.5, 41.6]
        assert workout_detail(activity, catalog)["blocks"][0]["movements"][0]["maxWeight"] == 34.5


def _timed_burpee(**catalog_fields):
    row = {"movementId": "b", "blockNumber": 1, "repCount": 0, "prescribedDuration": 25}
    activity = {"id": "w", "beginTime": "2026-12-05T12:00:00Z", "timezone": "UTC", "workoutSetActivity": [
        dict(row, repetition=1, totalVolume=309, baseWeight=5, maxWeight=5, oneRepMax=5), dict(row, repetition=2)]}
    return activity, [dict({"id": "b", "name": "Burpee", "muscleGroups": ["Chest"]}, **catalog_fields)]


def test_off_machine_movements_have_no_weight_volume_or_1rm():
    activity, catalog = _timed_burpee(onMachine=False)
    history = build_movement_history([activity], catalog)
    session = history["movements"][0]["sessions"][0]
    assert session[5:8] == [0, 0.0, 0.0]
    assert session[8] == [[0, 0.0, [], 0.0, 0.0, 0.0, 25], [0, 0.0, [], 0.0, 0.0, 0.0, None]]  # done, then skipped
    detail = workout_detail(activity, catalog)
    assert (detail["volume"], detail["blocks"][0]["volume"], detail["regions"][0]["volume"]) == (0, 0, 0)
    assert [s["done"] for s in detail["blocks"][0]["movements"][0]["sets"]] == [True, False]
    assert detail["muscles"] == [("Chest", 1)]  # the skipped set trained nothing


def _suitcase_march(count_reps):
    row = {"movementId": "s", "blockNumber": 1, "prescribedDuration": 30, "repCount": 0, "totalVolume": 600,
           "baseWeight": 60, "maxWeight": 60, "oneRepMax": 60}
    skipped = dict(row, repetition=2, totalVolume=0, baseWeight=0, maxWeight=0, oneRepMax=0)
    lighter = dict(row, repetition=1, baseWeight=50, maxWeight=50, oneRepMax=50)
    activities = [
        {"id": "w1", "beginTime": "2026-11-01T12:00:00Z", "timezone": "UTC", "totalVolume": 0,
         "workoutSetActivity": [lighter, lighter]},
        {"id": "w2", "beginTime": "2026-11-08T12:00:00Z", "timezone": "UTC", "totalVolume": 0,
         "workoutSetActivity": [dict(row, repetition=1, duration=31), dict(row, repetition=1), skipped, skipped]}]   # a row per side
    return activities, [{"id": "s", "name": "Suitcase March", "bodyRegionDisplay": "Core", "muscleGroups": ["Obliques"],
                         "onMachine": True, "isTwoSided": True, "countReps": count_reps}]


def test_timed_movements_keep_their_weight_but_have_no_volume_1rm_or_prs():
    activities, catalog = _suitcase_march(count_reps=False)
    history = build_movement_history(activities, catalog)
    movement, cols = history["movements"][0], history["sessionColumns"]
    assert movement["timed"] is True and movement["best"] is None
    last = dict(zip(cols, movement["sessions"][1]))
    assert (last["volume"], last["best1rm"], last["pr"], last["maxWeight"]) == (0, 0.0, False, 60.0)
    assert last["seconds"] == 61   # 31s really spent, 30s where that's not recorded, nothing for the skipped set
    assert last["setList"] == [[0, 60.0, [], 0.0, 0.0, 60.0, 31], [0, 0.0, [], 0.0, 0.0, 0.0, None]]
    assert [(w["volume"], w["prs"]) for w in history["workouts"]] == [(0, []), (0, [])]
    detail = workout_detail(activities[1], catalog)
    entry = detail["blocks"][0]["movements"][0]
    assert (entry["volume"], entry["best1rm"], entry["maxWeight"], entry["seconds"]) == (0, 0.0, 60.0, 61)
    assert (detail["blocks"][0]["volume"], detail["regions"][0]["volume"]) == (0, 0)
    assert detail["muscles"] == [("Obliques", 1)]


def test_lifts_counted_in_reps_keep_everything_when_done_for_time():
    activities, catalog = _suitcase_march(count_reps=True)
    history = build_movement_history(activities, catalog)
    last = dict(zip(history["sessionColumns"], history["movements"][0]["sessions"][1]))
    assert (last["volume"], last["best1rm"], last["pr"], last["seconds"]) == (1200, 60.0, True, 0)


def test_weights_stay_when_the_catalog_does_not_say_a_movement_is_off_the_machine():
    for fields in ({"onMachine": True}, {}):
        activity, catalog = _timed_burpee(**fields)
        assert build_movement_history([activity], catalog)["movements"][0]["sessions"][0][5:8] == [309, 5.0, 5.0]


def test_calories_prefer_tonals_own_estimate():
    assert calories_burned({"calories": [{"algorithm": "Tonal", "caloriesBurned": 223.76}]}) == 224
    assert calories_burned({"calories": [{"algorithm": "AppleWatch", "caloriesBurned": 300},
                                         {"algorithm": "Tonal", "caloriesBurned": 210.2}]}) == 210
    assert calories_burned({"calories": [{"algorithm": "Other", "caloriesBurned": 99.6}]}) == 100
    assert calories_burned({"calories": [{"algorithm": "Tonal", "caloriesBurned": 0}]}) is None
    assert calories_burned({"calories": None}) is None and calories_burned({}) is None
    assert workout_detail({"id": "w", "calories": [{"algorithm": "Tonal", "caloriesBurned": 46.8}]}, [])["calories"] == 47


def test_format_duration():
    assert format_duration(None) is None
    assert format_duration(0) is None
    assert format_duration(2520) == "42m"
    assert format_duration(3900) == "1h 05m"


def test_workout_labels_name_the_source():
    from tonalweb.history import workout_labels
    program = workout_labels("w", {"name": "Week 1 - Day 1", "level": "Intermediate"},
                             {"programName": "The Blueprint", "coachName": "Coach Kim", "level": "Advanced"})
    assert (program["name"], program["program"], program["coach"], program["source"], program["level"]) == (
        "Week 1 - Day 1", "The Blueprint", "Coach Kim", "Program", "Intermediate")
    assert program["inProgram"] is True
    assert workout_labels("mine", {"name": "My Split"}, {}, {"mine"})["source"] == "Custom"
    assert workout_labels("x", {"workoutType": "Custom"})["source"] == "Custom"
    assert workout_labels("x", {"workoutType": "Free Lift"})["source"] == "Free lift"
    assert workout_labels("x", {"workoutType": "DailyLift", "isGuidedWorkout": True})["source"] == "Daily Lift"
    assert workout_labels("x", {"isGuidedWorkout": True})["source"] == "Guided"
    assert workout_labels("x", {}, {"coachName": "Coach Kim"})["source"] == "Guided"
    assert workout_labels("x", {}, {"workoutTitle": "Quick Bicep Drop"})["name"] == "Quick Bicep Drop"
    assert workout_labels(None)["source"] == "Other"


def test_history_workouts_carry_program_and_custom_labels():
    activities = [
        {"id": "a1", "workoutId": "mine", "beginTime": "2026-03-01T17:00:00Z", "workoutSetActivity": []},
        {"id": "a2", "workoutId": "prog", "beginTime": "2026-03-02T17:00:00Z", "workoutSetActivity": []},
    ]
    feed = [{"activityId": "a2", "workoutPreview": {"programName": "The Blueprint", "coachName": "Coach Kim"}},
            {"activityId": "a9"}, "junk"]
    history = build_movement_history(activities, [], feed=feed, custom_workout_ids=["mine", None])
    by_id = {w["id"]: w for w in history["workouts"]}
    assert by_id["a1"]["source"] == "Custom"
    assert by_id["a2"]["program"] == "The Blueprint"
    assert by_id["a2"]["workoutId"] == "prog"


def test_readable_title_turns_program_codes_into_weeks_and_days():
    from tonalweb.history import readable_title
    assert readable_title("WO6 (W2D3)") == "Week 2 - Day 3"
    assert readable_title("W01 (W1D1)") == "Week 1 - Day 1"
    assert readable_title("Action Arms") == "Action Arms"
    assert readable_title(None) is None


def test_library_names_win_over_the_feed():
    from tonalweb.history import workout_labels
    labels = workout_labels("w", {}, {"coachName": "Kim", "programName": "Blueprint"},
                            library={"coach": "Kim Lee", "program": "The Blueprint", "title": "WO1 (W1D2)"})
    assert (labels["coach"], labels["program"], labels["name"]) == ("Kim Lee", "The Blueprint", "Week 1 - Day 2")



def test_recovery_mode_workouts_are_flagged_and_their_sets_marked():
    rows = [{"movementId": "a", "repCount": 8, "oneRepMax": 50, "totalVolume": 200, "maxWeight": 25}]
    normal = {"id": "n", "beginTime": "2026-03-01T12:00:00Z", "timezone": "UTC", "workoutSetActivity": rows}
    light = {"id": "r", "beginTime": "2026-03-02T12:00:00Z", "timezone": "UTC", "recoveryWeight": True,
             "workoutSetActivity": rows}
    history = build_movement_history([normal, light], [{"id": "a", "name": "Alpha"}], [])
    columns = history["sessionColumns"]
    sessions = history["movements"][0]["sessions"]
    assert [s[columns.index("recovery")] for s in sessions] == [False, True]
    assert sessions[1][columns.index("setList")][0][2] == ["R"]
    assert sessions[0][columns.index("setList")][0][2] == []
    assert {w["id"]: w["recovery"] for w in history["workouts"]} == {"n": False, "r": True}


def test_workout_detail_marks_recovery_mode():
    activity = {"id": "r", "beginTime": "2026-03-02T12:00:00Z", "timezone": "UTC", "recoveryWeight": True,
                "workoutSetActivity": [{"movementId": "a", "repCount": 8, "totalVolume": 200}]}
    detail = workout_detail(activity, [{"id": "a", "name": "Alpha"}])
    assert detail["recovery"] is True
    assert detail["blocks"][0]["movements"][0]["sets"][0]["modes"] == ["R"]


def test_warm_up_sets_do_not_count_toward_the_session_1rm():
    rows = [{"movementId": "a", "setId": "s1", "warmUp": True, "repCount": 6, "oneRepMax": 90, "totalVolume": 300},
            {"movementId": "a", "setId": "s2", "repCount": 0, "oneRepMax": 0, "totalVolume": 0}]
    activity = {"id": "w", "beginTime": "2026-03-02T12:00:00Z", "timezone": "UTC", "workoutSetActivity": rows}
    history = build_movement_history([activity], [{"id": "a", "name": "Alpha"}], [])
    session = history["movements"][0]["sessions"][0]
    assert session[history["sessionColumns"].index("best1rm")] == 0
    assert workout_detail(activity, [{"id": "a", "name": "Alpha"}])["blocks"][0]["movements"][0]["best1rm"] == 0


def test_drop_sets_do_not_count_toward_the_1rm_or_prs_but_burnouts_do():
    def activity(day, rows):
        return {"id": day, "beginTime": f"2026-03-{day}T12:00:00Z", "timezone": "UTC",
                "workoutSetActivity": [dict(movementId="a", setId=f"{day}-{i}", **r) for i, r in enumerate(rows)]}
    first = activity("02", [{"repCount": 8, "oneRepMax": 67.7, "totalVolume": 432},
                            {"repCount": 20, "dropSet": True, "oneRepMax": 93.4, "totalVolume": 900}])
    second = activity("09", [{"repCount": 6, "oneRepMax": 74.2, "totalVolume": 378},
                             {"repCount": 7, "burnout": True, "oneRepMax": 76.8, "totalVolume": 420}])
    history = build_movement_history([first, second], [{"id": "a", "name": "Alpha"}], [])
    cols = history["sessionColumns"]
    sessions = history["movements"][0]["sessions"]
    assert [s[cols.index("best1rm")] for s in sessions] == [67.7, 76.8]
    assert [s[cols.index("pr")] for s in sessions] == [False, True]  # the drop set's 93.4 no longer blocks the PR
    assert workout_detail(first, [{"id": "a", "name": "Alpha"}])["blocks"][0]["movements"][0]["best1rm"] == 67.7


def test_set_summary_marks_drop_sets_but_not_burnouts():
    performed = performed_sets([{"repCount": 20, "dropSet": True, "burnout": True}])[0]
    assert set_summary(performed)[2] == ["D"]


def missed_switch_history(second_side_reps, **catalog):
    """A normal 10-rep set per side, then a workout with a 20-rep set, with this many reps on its second side."""
    def activity(day, sides):
        rows = [{"movementId": "a", "blockNumber": 1, "repetition": 1, "sideNumber": n, "repCount": reps,
                 "baseWeight": 39, "maxWeight": 39, "oneRepMax": orm, "totalVolume": 39 * reps}
                for n, (reps, orm) in enumerate(sides, 1)]
        return {"id": day, "beginTime": f"2026-03-{day}T12:00:00Z", "timezone": "UTC", "workoutSetActivity": rows}
    long_set = [(20, 67.5)] + ([] if second_side_reps is None else [(second_side_reps, 60)])
    movement = {"id": "a", "name": "Alpha", **catalog}
    second = activity("09", long_set)
    history = build_movement_history([activity("02", [(10, 51.9), (10, 51.9)]), second], [movement], [])
    cols = history["sessionColumns"]
    session = history["movements"][0]["sessions"][1]
    return [session[cols.index(c)] for c in ("best1rm", "pr", "reps", "volume")], workout_detail(second, [movement])


def test_a_long_set_on_one_side_only_does_not_count_toward_the_1rm_or_prs():
    for second_side in (None, 0):  # no row for the other side, or an empty one
        row, detail = missed_switch_history(second_side, isTwoSided=True)
        assert row == [0, False, 20, 780]  # the reps and volume stay as Tonal logged them
        move = detail["blocks"][0]["movements"][0]
        assert (move["best1rm"], move["sets"][0]["modes"], detail["hasMissedSwitch"]) == (0, ["ERR"], True)
        assert move["sets"][0]["tonalOneRepMax"] == 67.5  # shown in parentheses on the workout page


def test_real_long_sets_still_count_toward_the_1rm_and_prs():
    row, detail = missed_switch_history(20, isTwoSided=True)
    assert row == [67.5, True, 20, 1560]
    assert detail["hasMissedSwitch"] is False
    assert missed_switch_history(None)[0][:2] == [67.5, True]  # both arms together
    assert missed_switch_history(None, isTwoSided=True, isAlternating=True)[0][:2] == [67.5, True]


@pytest.mark.parametrize("volume, seconds, density", [
    (16602, 4734, 210), (19545, 7089, 165),   # both as shown in Tonal's app
    (0, 4734, None), (16602, 0, None), (16602, None, None)])
def test_density_is_volume_per_minute_of_the_whole_workout(volume, seconds, density):
    assert workout_density(volume, seconds) == density


@pytest.mark.parametrize("seconds, text", [(926, "15:26"), (65, "1:05"), (4734, "1:18:54"), (0, None), (None, None)])
def test_clock_times_read_as_tonal_shows_them(seconds, text):
    assert format_clock(seconds) == text
