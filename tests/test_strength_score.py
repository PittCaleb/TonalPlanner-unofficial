from tonalweb.strength_score import gender_label, shape_current, shape_distribution, shape_history


def test_shape_history_skips_rows_without_a_time_or_score_and_sorts_oldest_first():
    rows = [
        {"overall": 10, "activityTime": "2026-02-01T08:00:00-05:00", "workoutActivityId": "b"},
        {"overall": None, "activityTime": "2026-01-15T08:00:00-05:00"},
        {"overall": 9, "activityTime": ""},
        "junk",
        {"overall": "8.6", "upper": "x", "activityTime": "2026-01-01T07:30:00-05:00", "workoutActivityId": "a"},
    ]
    assert shape_history(rows) == [["2026-01-01", "07:30", 9, None, None, None, "a"],
                                   ["2026-02-01", "08:00", 10, None, None, None, "b"]]
    assert shape_history(None) == []


def test_shape_current_handles_empty_and_missing_families():
    assert shape_current([]) is None
    current = shape_current([{"strengthBodyRegion": "Core", "score": 5}])
    assert current == {"overall": None, "regions": [{"key": "core", "name": "Core", "score": 5, "families": []}],
                       "weakest": None}


def test_shape_distribution_and_gender_label():
    assert shape_distribution(None) is None
    assert shape_distribution({"percentile": 50, "overallScore": 400})["points"] == []
    assert gender_label("MALE") == "Male"
    assert gender_label("female") == "Female"
    assert gender_label("") is None
    assert gender_label("other") is None
