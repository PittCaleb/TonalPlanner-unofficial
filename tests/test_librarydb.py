import pytest
from pytonal_unofficial import TonalApiError, TonalAuthError

from tonalweb.librarydb import LibraryStore, default_library_db_path, main


class FakeClient:
    def __init__(self, workouts=None, programs=None, details=None, sets_error=None):
        self.workouts = workouts if workouts is not None else [
            {"id": "w1", "title": "Pull II", "coachId": "c1", "level": "ADVANCED", "duration": 2281, "type": "Linear",
             "primaryTrainingTypeName": "Strength", "publishedAt": "2023-02-08", "movementIds": ["m1", "m2"]},
            {"id": "w2", "title": "Legs", "coachId": "c1", "publishedAt": "2023-03-01", "movementIds": ["m1"]},
        ]
        self.programs = programs if programs is not None else [
            {"id": "p1", "name": "Built to Last", "coachId": "c1", "level": "BEGINNER", "weeks": 4,
             "workoutsPerWeek": 3, "publishedAt": "2026-01-01"},
        ]
        self.details = details or {
            "p1": {"programWorkouts": [{"workoutId": "pw1", "programWeek": 1, "programDay": 1, "workoutTitle": "Day 1"}],
                   "workouts": [{"id": "pw1", "level": "BEGINNER", "duration": 2477, "type": "Linear",
                                 "primaryTrainingTypeName": "Strength", "movementIds": ["m1", "m3"]}]},
            "pw1": {"title": "Day 1", "programId": "p1", "programWeek": 1, "programDay": 1, "publishedAt": "2026-01-01",
                    "sets": [{"movementId": "m1", "repetition": 10}, {"movementId": "m3", "repetition": 8}]},
            "w1": {"title": "Pull II", "publishedAt": "2023-02-08", "sets": [{"movementId": "m1"}, {"movementId": "m2"}]},
            "w2": {"title": "Legs", "publishedAt": "2023-03-01", "sets": [{"movementId": "m1"}]},
        }
        self.sets_error = sets_error
        self.calls = []
        self.closed = False

    def get_library_workouts(self):
        self.calls.append("workouts")
        return self.workouts

    def get_programs(self):
        self.calls.append("programs")
        return self.programs

    def get_coaches(self):
        self.calls.append("coaches")
        return [{"id": "c1", "firstName": "Pat", "lastName": "Lee"}]

    def get_movement_catalog(self):
        self.calls.append("movements")
        return [{"id": "m1", "name": "Bench Press"}, {"id": "m2", "name": "Row"}]

    def get_movement(self, movement_id):
        self.calls.append(f"movement:{movement_id}")
        return {"id": movement_id, "name": "Kneeling Cable Crunch", "publishState": "archived"}

    def get_program(self, program_id):
        self.calls.append(f"program:{program_id}")
        return self.details[program_id]

    def get_library_workout(self, workout_id):
        self.calls.append(f"workout:{workout_id}")
        if self.sets_error:
            raise self.sets_error
        if workout_id not in self.details:
            raise TonalApiError(404, "GET", "/v6/workouts/x", "")
        return self.details[workout_id]

    def close(self):
        self.closed = True


@pytest.fixture
def store(library_store):
    return library_store


def test_sync_map_saves_lists_and_program_sessions(store):
    client = FakeClient()
    counts = store.sync_map(client)
    assert counts == {"workouts": 2, "programs": 1, "programsMapped": 1, "coaches": 1}
    status = store.status()
    assert status["standalone"] == 2 and status["programSessions"] == 1 and status["programsMapped"] == 1
    assert status["withSets"] == 0 and status["coaches"] == 1


def test_programs_are_only_remapped_when_republished(store):
    client = FakeClient()
    store.sync_map(client)
    client.calls.clear()
    store.sync_map(client)
    assert "program:p1" not in client.calls
    client.programs[0]["publishedAt"] = "2026-02-01"
    store.sync_map(client)
    assert "program:p1" in client.calls


def test_records_tonal_drops_are_retired_not_deleted(store):
    client = FakeClient()
    store.sync_map(client)
    client.workouts = client.workouts[:1]
    store.sync_map(client)
    status = store.status()
    assert status["standalone"] == 1 and status["retired"] == 1


def test_an_empty_or_failed_list_retires_nothing(store):
    client = FakeClient()
    store.sync_map(client)
    client.workouts = []
    store.sync_map(client)
    assert store.status()["retired"] == 0


def test_trickle_fetches_sets_program_sessions_first_and_finds_by_movement(store):
    client = FakeClient()
    store.sync_map(client)
    client.calls.clear()
    assert store.trickle_sets(client) == 3
    assert client.calls[0] == "workout:pw1"
    assert store.status()["withSets"] == 3
    client.calls.clear()
    assert store.trickle_sets(client) == 0 and client.calls == []
    found = store.workouts_with_movements(["m1", "m3"])
    assert [(w["id"], w["program"], w["week"]) for w in found] == [("pw1", "Built to Last", 1)]
    assert {w["id"] for w in store.workouts_with_movements(["m1"])} == {"w1", "w2", "pw1"}
    assert store.workouts_with_movements([]) == []


def test_trickle_limit_and_auth_error(store):
    client = FakeClient()
    store.sync_map(client)
    assert store.trickle_sets(client, limit=1) == 1
    with pytest.raises(TonalAuthError):
        store.trickle_sets(FakeClient(sets_error=TonalAuthError("expired")))


def test_daily_sync_maps_once_a_day_and_fetches_no_sets(store):
    client = FakeClient()
    assert store.daily_sync(lambda: client) is True
    store._thread.join(5)
    assert client.closed and store.status()["programsMapped"] == 1
    assert store.status()["withSets"] == 0 and not any(c.startswith("workout:") for c in client.calls)
    assert store.daily_sync(lambda: FakeClient()) is False   # same day, nothing left to do
    assert store.status()["lastSync"]


def test_a_later_sign_in_resumes_unfinished_mapping_without_the_lists(store):
    first = FakeClient()
    first.get_program = lambda program_id: (_ for _ in ()).throw(TonalAuthError("expired"))
    assert store.daily_sync(lambda: first) is True
    store._thread.join(5)
    assert first.closed and store.status()["programsMapped"] == 0
    second = FakeClient()
    assert store.daily_sync(lambda: second) is True
    store._thread.join(5)
    assert second.calls == ["program:p1"]
    assert store.status()["programsMapped"] == 1


def test_sets_are_fetched_on_demand_then_kept(store):
    client = FakeClient()
    store.sync_map(client)
    client.calls.clear()
    assert store.sets_for(client, "pw1") == [{"movementId": "m1", "repetition": 10}, {"movementId": "m3", "repetition": 8}]
    assert store.sets_for(client, "pw1")[0]["movementId"] == "m1"
    assert client.calls == ["workout:pw1"]
    assert store.sets_for(client, "nope") == []   # Tonal has no such workout, and it isn't saved
    assert store.status()["workouts"] == 3
    assert store.sets_for(FakeClient(sets_error=TonalApiError(500, "GET", "/x", "")), "w1") is None


def test_default_path_and_cli(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    assert default_library_db_path() is None
    monkeypatch.setenv("TONALWEB_DATA_DIR", str(tmp_path))
    assert default_library_db_path() == tmp_path / "library.sqlite3"
    main([])
    assert "No saved library yet." in capsys.readouterr().out
    LibraryStore(tmp_path / "library.sqlite3")
    main(["--path", str(tmp_path / "library.sqlite3")])
    assert "standalone" in capsys.readouterr().out


def test_a_day_is_a_us_eastern_day(monkeypatch):
    from datetime import datetime
    import tonalweb.librarydb as librarydb

    class Late(datetime):
        @classmethod
        def now(cls, tz=None):   # 11:30 p.m. Eastern is already the next day in UTC
            return datetime(2026, 12, 22, 4, 30, tzinfo=librarydb.timezone.utc).astimezone(tz)
    monkeypatch.setattr(librarydb, "datetime", Late)
    assert librarydb._today() == "2026-12-21"


def test_program_records_give_their_workouts_movements_and_details(store):
    store.sync_map(FakeClient())
    assert [w["id"] for w in store.workouts_with_movements(["m3"])] == ["pw1"]
    info = store.workout("pw1")
    assert info["duration"] == 2477 and info["level"] == "Beginner" and info["type"] == "Strength"


def test_movement_counts_cover_current_workouts_and_their_programs(store):
    store.sync_map(FakeClient())
    counts = store.movement_counts()
    expected = {w["id"] for w in store.workouts_with_movements(["m1"])}
    assert counts["m1"]["workouts"] == len(expected)
    assert counts["m3"] == {"workouts": 1, "programs": 1}
    with store._connect() as db:
        db.execute("UPDATE workouts SET retired_at = 'x' WHERE id = 'pw1'")
    assert "m3" not in store.movement_counts()


def test_programs_mapped_before_details_were_kept_are_remapped_once(library_database):
    path = library_database
    store = LibraryStore(path, sleep=lambda s: None)
    store.sync_map(FakeClient())
    with store._connect() as db:
        db.execute("DELETE FROM meta WHERE `key` = 'program_workout_details'")   # as an older copy would be
    assert LibraryStore(path).has_unfinished_work()
    again = LibraryStore(path, sleep=lambda s: None)
    again.sync_map(FakeClient(), lists=False)
    assert not LibraryStore(path).has_unfinished_work()


def test_version_goes_up_only_when_the_library_changes(store):
    client = FakeClient()
    before = store.version
    assert store.claim_today()
    claimed = store.version
    assert claimed > before
    assert not store.claim_today()   # a later sign-in the same day changes nothing
    store.browse(), store.status(), store.workout("w1"), store.has_unfinished_work()
    assert store.version == claimed
    store.sync_map(client)
    mapped = store.version
    assert mapped > claimed
    store.sets_for(client, "w1")
    fetched = store.version
    assert fetched > mapped
    store.sets_for(client, "w1")     # the saved copy: nothing new
    assert store.version == fetched


def test_only_one_of_many_sign_ins_at_once_claims_the_day(store):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda _: store.claim_today(), range(16)))
    assert claims.count(True) == 1


def test_records_come_back_exactly_as_saved(store):
    movements = [f"{i:036d}" for i in range(60)]   # past MySQL's usual 1,024 characters for GROUP_CONCAT
    words = "Caf\u00e9 \U0001f4aa 100% \"ready?\" it's \\ " + "x" * 70000   # past what a TEXT column holds
    client = FakeClient(workouts=[
        {"id": "w1", "title": "100% Pull? \U0001f4aa", "description": words, "shortDescription": "", "targetArea": "Back",
         "movementIds": movements[::-1] + movements[:1]},
        {"id": "W1", "title": "Another", "publishedAt": None}])
    store.sync_map(client)
    card = store.cards(["w1"])["w1"]
    assert card["title"] == "100% Pull? \U0001f4aa" and card["description"] == words and card["targetArea"] == "Back"
    assert card["movementIds"] == movements[::-1]
    by_id = {w["id"]: w for w in store.browse()}
    assert sorted(by_id["w1"]["movements"]) == movements
    assert by_id["W1"]["title"] == "Another" and by_id["W1"]["movements"] == []   # ids differ by case alone


def test_a_failed_change_saves_nothing(store):
    before = store.version
    with pytest.raises(ZeroDivisionError):
        with store._change() as db:
            store._set_meta(db, "x", "1")
            1 / 0
    with store._connect() as db:
        assert store._meta(db, "x") is None
    assert store.version == before


def test_sync_looks_up_movements_tonals_list_leaves_out_once(store):
    client = FakeClient()
    store.sync_map(client)
    assert [c for c in client.calls if c.startswith("movement:")] == ["movement:m3"]   # a program session's movement
    assert store.movement_names() == {"m3": "Kneeling Cable Crunch"}
    assert store.saved_movements(["m1", "m3"])["m3"]["publishState"] == "archived"
    again = FakeClient()
    store.sync_map(again)
    assert not [c for c in again.calls if c.startswith("movement:")]


def test_a_members_own_movement_is_not_saved(store):
    store.save_movement({"id": "mine", "name": "My Move", "customMovement": True})
    assert store.movement_names() == {}
