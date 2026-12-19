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
    assert labels == {"w1": {"title": "Week 1 - Day 1", "program": "Built to Last", "coach": "Kim Lee"},
                      "w2": {"title": "Action Arms", "program": None, "coach": "Kim Lee"}}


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
    assert WorkoutLibrary().labels(client, ["w1"]) == {"w1": {"title": "T", "program": None, "coach": None}}


def test_older_pytonal_without_get_program_still_names_the_coach():
    class OldClient(Client):
        get_program = None
    client = OldClient({"w1": {"title": "T", "programId": "p1", "coachId": "c-1"}},
                       coaches=[{"id": "c-1", "firstName": "Kim", "lastName": "Lee"}, {"name": "no id"}])
    assert WorkoutLibrary().labels(client, ["w1"])["w1"]["coach"] == "Kim Lee"
