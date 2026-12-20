import pytest
import requests
from pytonal_unofficial import TonalApiError, TonalAuthError

from tonalweb.library import WorkoutLibrary


def api_error(status):
    return TonalApiError(status, "GET", "/v6/workouts/x", "")


class Client:
    def __init__(self, workouts, programs=None, coaches=None):
        self.workouts, self.programs = workouts, programs or {}
        self.coaches = coaches if coaches is not None else [{"id": "c-1", "name": "Kim Lee"}]
        self.workout_calls = []

    def get_library_workout(self, workout_id):
        self.workout_calls.append(workout_id)
        value = self.workouts[workout_id]
        if isinstance(value, Exception):
            raise value
        return value

    def get_program(self, program_id):
        value = self.programs[program_id]
        if isinstance(value, Exception):
            raise value
        return value

    def get_coaches(self):
        if isinstance(self.coaches, Exception):
            raise self.coaches
        return self.coaches


def test_labels_name_program_and_coach():
    client = Client({"w1": {"title": "Week 1 - Day 1", "programId": "p1", "coachId": "c-1"},
                     "w2": {"title": "Action Arms", "programId": None, "coachId": "c-1"}},
                    {"p1": {"name": " Built to Last "}})
    labels = WorkoutLibrary().labels(client, ["w1", "w2", None])
    assert labels["w1"] == {"title": "Week 1 - Day 1", "program": "Built to Last", "coach": "Kim Lee",
                            "programId": "p1", "coachId": "c-1", "week": None, "day": None}
    assert (labels["w2"]["program"], labels["w2"]["programId"], labels["w2"]["coach"]) == (None, None, "Kim Lee")


def test_missing_records_are_remembered_but_failures_are_retried():
    client = Client({"gone": api_error(404), "flaky": requests.ConnectionError("down"), "busy": api_error(503)})
    library = WorkoutLibrary()
    assert library.labels(client, ["gone", "flaky", "busy"]) == {}
    library.labels(client, ["gone", "flaky", "busy"])
    assert sorted(client.workout_calls) == ["busy", "busy", "flaky", "flaky", "gone"]


def test_sign_in_failures_are_raised():
    with pytest.raises(TonalAuthError):
        WorkoutLibrary().labels(Client({"w1": TonalAuthError("expired")}), ["w1"])


def test_program_and_coach_failures_just_leave_names_off():
    client = Client({"w1": {"title": "T", "programId": "p1", "coachId": "c-1"}},
                    {"p1": requests.ConnectionError("down")}, coaches=requests.ConnectionError("down"))
    labels = WorkoutLibrary().labels(client, ["w1"])["w1"]
    assert (labels["program"], labels["coach"], labels["programId"], labels["coachId"]) == (None, None, None, None)


def test_older_pytonal_without_get_program_still_names_the_coach():
    class OldClient(Client):
        get_program = None
    client = OldClient({"w1": {"title": "T", "programId": "p1", "coachId": "c-1"}},
                       coaches=[{"id": "c-1", "firstName": "Kim", "lastName": "Lee"}, {"name": "no id"}])
    assert WorkoutLibrary().labels(client, ["w1"])["w1"]["coach"] == "Kim Lee"


def test_programs_list_their_sessions_in_order():
    client = Client({}, {"p1": {"name": "Built to Last", "weeks": 2, "workoutsPerWeek": 2, "level": "INTERMEDIATE",
                                "coachId": "c-1", "programWorkouts": [
                                    {"workoutId": "b", "programWeek": 2, "programDay": 1, "workoutTitle": "W2D1"},
                                    {"workoutId": "a", "programWeek": 1, "programDay": 1, "workoutTitle": " W1D1 "},
                                    {"programWeek": 1}, "junk"]},
                         "p2": {"name": " "}, "gone": api_error(404)})
    programs = WorkoutLibrary().programs(client, ["p1", "p2", "gone", None])
    assert list(programs) == ["p1"]
    assert programs["p1"]["coachIds"] == ["c-1"]
    assert [s["workoutId"] for s in programs["p1"]["sessions"]] == ["a", "b"]
    assert programs["p1"]["sessions"][0]["title"] == "W1D1"


def test_coaches_carry_their_profile():
    client = Client({}, coaches=[{"id": "c-1", "name": "Kim Lee", "trainingStyle": "Driven", "about": "Strong.",
                                  "instagramHandle": "@kim", "active": False, "isGuest": True},
                                 {"id": "c-2", "firstName": " ", "lastName": None}])
    coach = WorkoutLibrary().coaches(client)
    assert list(coach) == ["c-1"]
    assert coach["c-1"] == {"id": "c-1", "name": "Kim Lee", "trainingStyle": "Driven", "about": "Strong.",
                            "instagram": "kim", "active": False, "guest": True}


def test_saved_library_is_read_back_so_a_restart_skips_tonal(tmp_path):
    path = tmp_path / "cache" / "workout-library.json"
    first = Client({"w1": {"title": "Week 1 - Day 1", "programId": "p1", "coachId": "c-1"}},
                   {"p1": {"name": "Built to Last"}})
    assert WorkoutLibrary(path=path).labels(first, ["w1"])["w1"]["program"] == "Built to Last"
    assert path.exists()

    # A fresh process (another user, after a restart) answers from the file without asking Tonal.
    second = Client({}, {}, coaches=AssertionError("coaches should come from the file"))
    labels = WorkoutLibrary(path=path).labels(second, ["w1"])
    assert labels["w1"] == {"title": "Week 1 - Day 1", "program": "Built to Last", "coach": "Kim Lee",
                            "programId": "p1", "coachId": "c-1", "week": None, "day": None}
    assert second.workout_calls == []


def test_saved_library_grows_across_users(tmp_path):
    path = tmp_path / "workout-library.json"
    WorkoutLibrary(path=path).labels(Client({"w1": {"title": "One"}}), ["w1"])
    WorkoutLibrary(path=path).labels(Client({"w2": {"title": "Two"}}), ["w2"])
    both = Client({})
    labels = WorkoutLibrary(path=path).labels(both, ["w1", "w2"])
    assert [labels[w]["title"] for w in ("w1", "w2")] == ["One", "Two"]
    assert both.workout_calls == []


def test_saved_library_drops_expired_records_and_survives_a_bad_file(tmp_path, monkeypatch):
    path = tmp_path / "workout-library.json"
    WorkoutLibrary(path=path).labels(Client({"w1": {"title": "Old"}}), ["w1"])
    later = __import__("time").time() + 8 * 24 * 3600
    monkeypatch.setattr("tonalweb.library.time.time", lambda: later)
    again = Client({"w1": {"title": "New"}})
    assert WorkoutLibrary(path=path).labels(again, ["w1"])["w1"]["title"] == "New"
    assert again.workout_calls == ["w1"]

    path.write_text("not json")
    fresh = Client({"w1": {"title": "Fetched"}})
    assert WorkoutLibrary(path=path).labels(fresh, ["w1"])["w1"]["title"] == "Fetched"


def test_library_path_can_be_turned_off_or_moved(monkeypatch, tmp_path):
    from tonalweb.library import default_library_path
    monkeypatch.setenv("TONALWEB_CACHE_DIR", "off")
    assert default_library_path() is None
    monkeypatch.setenv("TONALWEB_CACHE_DIR", str(tmp_path))
    assert default_library_path() == tmp_path / "workout-library.json"
    monkeypatch.delenv("TONALWEB_CACHE_DIR")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert default_library_path() == tmp_path / "xdg" / "tonalweb" / "workout-library.json"
