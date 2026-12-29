"""New workouts added to a saved history must give exactly what a full reload would."""

import json
import random
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from tonalweb.app import UPDATE_PAGE, create_app
from tonalweb.history import build_movement_history

from test_app import SECRET, fake_tonal, sign_in  # noqa: F401  (fixtures and helpers)

MERGE_JS = Path(__file__).parent.parent / "src/tonalweb/static/js/history-merge.js"
RUN = """
global.window = {};
require(process.argv[1]);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(cases.map(function (c) {
  const before = JSON.stringify(c.history);
  let result = c.history;
  c.updates.forEach(function (u) { result = result && window.TonalWebHistoryMerge.merge(result, u); });
  if (JSON.stringify(c.history) !== before) throw new Error("the original was changed");
  return result;
})));
"""


def merged(cases):
    """Runs the browser's own merge code. Each case is {"history", "updates"}."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    done = subprocess.run([node, "-e", RUN, str(MERGE_JS)], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


CATALOG = [
    {"id": "bar", "name": "Deadlift", "onMachine": True, "onMachineInfo": {"accessory": "StraightBar"}},
    {"id": "one", "name": "single row", "onMachine": True, "isTwoSided": True},
    {"id": "off", "name": "Burpee", "onMachine": False},
    {"id": "b2", "name": "Same Name", "onMachine": True}, {"id": "b1", "name": "same name", "onMachine": True},
    {"id": "hold", "name": "Pallof Hold", "onMachine": True, "countReps": False},
    {"id": "never", "name": "Never Done", "onMachine": True},
]


def random_activities(rng, count):
    """Workouts in time order, some at the same minute, with 1RMs close enough that rounding them would matter."""
    moment, out = datetime(2026, 1, 1, 12, tzinfo=timezone.utc), []
    for n in range(count):
        moment += timedelta(minutes=rng.choice([0, 0, 90, 60 * 24, 60 * 50]))
        rows = []
        for movement in rng.sample(["bar", "one", "off", "b1", "b2", "gone", "hold"], rng.randint(0, 6)):
            for repetition in range(1, rng.randint(2, 4)):
                rows.append({"movementId": movement, "blockNumber": 1, "repetition": repetition,
                             "repCount": rng.choice([0, 5, 10, 20]), "prescribedDuration": rng.choice([0, 30]), "totalVolume": rng.uniform(0, 900),
                             "maxWeight": rng.uniform(5, 90), "baseWeight": rng.choice([0, 40.5]),
                             "oneRepMax": rng.choice([0, 100, 100.01, 100.02, 100.04, 100.06, rng.uniform(90, 110)]),
                             "warmUp": rng.random() < .2, "eccentric": rng.random() < .2})
        out.append({"id": f"a{n}", "workoutId": f"w{rng.randint(0, 4)}", "beginTime": moment.isoformat(),
                    "timezone": "America/New_York", "totalDuration": rng.randint(0, 4000),
                    "activeDuration": rng.randint(0, 1500),
                    "totalVolume": rng.choice([0, 5000.5]), "recoveryWeight": rng.random() < .1,
                    "workoutSetActivity": rows})
    return out


def built(activities, check=True, **options):
    summaries = [{"id": a["id"], "name": "W " + a["id"], "workoutType": "Custom"} for a in activities[::2]]
    history = build_movement_history(activities, CATALOG, summaries, [], ["w1"], {"w2": {"program": "P", "coach": "C"}}, **options)
    return {**history, "userId": "u", "check": {"count": len(activities), "last": "x"}}


def test_adding_new_workouts_equals_a_full_reload():
    rng = random.Random(7)
    cases, expected, prs = [], [], 0
    for _ in range(400):
        activities = random_activities(rng, rng.randint(2, 30))
        cuts = sorted(rng.sample(range(1, len(activities)), rng.randint(1, min(3, len(activities) - 1))))   # added in 1-3 goes
        full = json.loads(json.dumps(built(activities)))
        names = {w["id"]: w for w in full["workouts"]}
        parts = [activities[a:b] for a, b in zip(cuts, cuts[1:] + [None])]
        case = {"history": built(activities[:cuts[0]]), "updates": [built(part, only_new=True) for part in parts]}
        for history in (case["history"], *case["updates"]):   # the same names whichever way it's cut
            for w in history["workouts"]:
                w.update({k: names[w["id"]][k] for k in ("name", "type", "source")})
        case["updates"][-1]["check"] = full["check"]
        cases.append(case)
        expected.append(full)
        new = {a["id"] for part in parts for a in part}
        prs += sum(len(w["prs"]) for w in full["workouts"] if w["id"] in new)
    assert prs > 300    # the cases do set PRs in the added workouts
    for got, want in zip(merged(cases), expected):
        # A movement no longer in Tonal's catalog keeps its place by name either way; everything else is identical.
        assert got == want


def test_what_cannot_simply_be_added_is_refused():
    activities = random_activities(random.Random(1), 6)
    history, late = built(activities[1:5]), built(activities[:1], only_new=True)
    new = built(activities[5:], only_new=True)
    cases = [{"history": history, "updates": [u]} for u in (
        new, late, {**new, "version": 1}, {**new, "userId": "someone else"}, {**new, "workouts": []})]
    results = merged(cases + [{"history": built([]), "updates": [new]}])
    assert results[0]["workoutCount"] == 5 and results[1:] == [None] * 5


# --- The server's side ---

@pytest.fixture
def site():
    return TestClient(create_app(secret_key=SECRET, client_id="cid"), follow_redirects=False)


@pytest.fixture
def listed(fake_tonal, monkeypatch):  # noqa: F811
    """Tonal's list of workouts, to change between requests."""
    first = fake_tonal().get_all_workout_activities()[0]
    workouts = [first, {**first, "id": "w-2", "beginTime": "2026-12-02T15:00:00Z"}]
    monkeypatch.setattr(fake_tonal, "get_all_workout_activities", lambda self: list(workouts))
    return workouts


def update(site, count, last):
    return site.get("/api/history-update", params={"count": count, "last": last})


def test_update_says_when_there_is_nothing_new_in_one_request(site, listed, fake_tonal):
    assert update(site, 2, "x").status_code == 401
    sign_in(site)
    saved = site.get("/api/movement-history").json()["check"]
    assert saved["count"] == 2 and saved["last"].startswith("w-2:2:18:")
    fake_tonal.activity_pages.clear()
    fake_tonal.customs_calls = 0
    assert update(site, **saved).json() == {"current": True}
    assert fake_tonal.activity_pages == [1] and fake_tonal.customs_calls == 0


def test_update_returns_only_the_new_workouts_and_they_merge(site, listed, fake_tonal):
    sign_in(site)
    before = site.get("/api/movement-history").json()
    heavier = [{**row, "oneRepMax": 150} for row in listed[0]["workoutSetActivity"]]
    listed.append({**listed[0], "id": "w-3", "beginTime": "2026-12-03T15:00:00Z", "workoutSetActivity": heavier})
    fake_tonal.activity_pages.clear()
    answer = update(site, **before["check"]).json()
    assert [w["id"] for w in answer["workouts"]] == ["w-3"] and answer["added"] == 1
    assert fake_tonal.activity_pages == [1]
    after = site.get("/api/movement-history").json()
    assert after["workouts"][0]["prs"] == ["m-bench"]
    assert merged([{"history": before, "updates": [answer]}]) == [after]
    assert update(site, **answer["check"]).json() == {"current": True}


def test_update_asks_for_a_full_reload_when_older_workouts_changed_or_there_are_too_many(site, listed):
    sign_in(site)
    saved = site.get("/api/movement-history").json()["check"]
    first, second = listed
    third = {**first, "id": "w-3"}
    for now in ([first], [first, third, second], [second], [], [second, third],
                [first, {**second, "workoutSetActivity": second["workoutSetActivity"][:1]}],
                [first, second] + [{**first, "id": f"n-{i}"} for i in range(UPDATE_PAGE - 1)]):
        listed[:] = now
        assert update(site, **saved).json() == {"full": True}, len(now)
    listed[:] = []
    empty = site.get("/api/movement-history").json()["check"]
    assert empty == {"count": 0, "last": ""} and update(site, **empty).json() == {"current": True}
    listed[:] = [first]
    assert update(site, **empty).json() == {"full": True}


def test_update_reports_tonal_trouble(site, fake_tonal, monkeypatch):  # noqa: F811
    sign_in(site)

    def down(self, offset=0, limit=20):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(fake_tonal, "get_workout_activities", down)
    assert update(site, 1, "x").status_code == 502


@pytest.mark.parametrize("part", ["summaries_error", "feed_error"])
def test_with_parts_missing_nothing_is_marked_for_keeping(site, listed, fake_tonal, part):  # noqa: F811
    sign_in(site)
    saved = site.get("/api/movement-history").json()["check"]
    listed.append({**listed[0], "id": "w-3", "beginTime": "2026-12-03T15:00:00Z"})
    setattr(fake_tonal, part, requests.ConnectionError("down"))
    answer = update(site, **saved).json()
    assert answer["added"] == 1 and "check" not in answer
    assert "check" not in site.get("/api/movement-history").json()
