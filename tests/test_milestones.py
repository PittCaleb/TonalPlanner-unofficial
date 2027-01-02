"""The milestone celebration: which one, what day, and the workout and time behind it."""

import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from tonalweb.app import milestone_reached

from test_app import client, fake_tonal, sign_in  # noqa: F401  (fixtures and helpers)

MILESTONES_JS = Path(__file__).parent.parent / "src/tonalweb/static/js/milestones.js"
RUN = """
global.window = {};
require(process.argv[1]);
const [workouts, total, step] = JSON.parse(require("fs").readFileSync(0, "utf8"));
const M = window.TonalWebMilestones;
process.stdout.write(JSON.stringify(M.reached(M.build(workouts, total).entries, step)));
"""
TODAY = date(2027, 1, 2)


def lifted(*days):
    return [{"date": (TODAY - timedelta(days=ago)).isoformat(), "totalVolume": volume} for ago, volume in days]


def test_finds_the_day_a_milestone_was_reached():
    daily = lifted((0, 5_000), (2, 10_000), (5, 10_000))
    found = milestone_reached(7_008_000, daily, TODAY)
    assert found == {"target": 7_000_000, "step": 1_000_000, "next": 8_000_000, "date": TODAY - timedelta(days=2)}
    # Landing exactly on it counts, and so does passing it today.
    assert milestone_reached(7_000_000, daily, TODAY)["date"] == TODAY


def test_milestones_are_every_500k_until_3_million():
    daily = lifted((1, 20_000))
    assert milestone_reached(1_510_000, daily, TODAY)["next"] == 2_000_000
    assert milestone_reached(1_510_000, daily, TODAY)["target"] == 1_500_000
    crossed = milestone_reached(3_010_000, daily, TODAY)
    assert (crossed["target"], crossed["next"]) == (3_000_000, 4_000_000)


def test_old_or_missing_milestones_are_not_celebrated():
    assert milestone_reached(7_500_000, lifted((1, 10_000)), TODAY) is None                # reached long ago
    assert milestone_reached(7_005_000, lifted((1, 4_000), (30, 10_000)), TODAY) is None   # 30 days ago: too old
    assert milestone_reached(7_005_000, lifted((1, 4_000), (29, 10_000)), TODAY)
    assert milestone_reached(400_000, lifted((1, 10_000)), TODAY) is None
    assert milestone_reached(None, lifted((1, 10_000)), TODAY) is None
    assert milestone_reached(7_005_000, [], TODAY) is None
    assert milestone_reached(7_005_000, [{"date": "soon", "totalVolume": 10_000}, {"date": TODAY.isoformat()}], TODAY) is None


def test_the_dashboard_has_it_only_after_a_milestone(client, fake_tonal, monkeypatch):  # noqa: F811
    sign_in(client)
    assert 'id="milestone-party"' not in client.get("/dashboard").text
    monkeypatch.setattr("tonalweb.app.milestone_reached", lambda *args: {
        "target": 7_000_000, "step": 1_000_000, "next": 8_000_000, "date": TODAY})
    page = client.get("/dashboard").text
    assert 'data-target="7000000"' in page and 'data-date="2027-01-02"' in page
    assert "January 2, 2027" in page and "Next stop: 8,000,000 lbs." in page


def reached(workouts, total, step):
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    done = subprocess.run([node, "-e", RUN, str(MILESTONES_JS)], input=json.dumps([workouts, total, step]),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_the_workout_days_and_count_behind_each_milestone():
    workouts = [{"id": f"w{n}", "name": f"Workout {n}", "date": (date(2026, 1, 1) + timedelta(days=2 * n)).isoformat(),
                 "time": "08:00", "volume": 100_000} for n in range(12)]
    workouts.append({"id": "yoga", "name": "Yoga", "date": "2026-01-02", "time": "08:00", "volume": 0})
    first, second = reached(workouts, 1_200_000, 500_000)
    assert (first["target"], first["entry"]["id"], first["days"], first["workouts"]) == (500_000, "w4", 8, 5)
    assert (second["target"], second["entry"]["id"], second["days"], second["workouts"]) == (1_000_000, "w9", 10, 5)
    # Tonal's total runs a little off the workouts' own: the line is scaled to end on it, so this one just makes it.
    assert [m["entry"]["id"] for m in reached(workouts[:10], 1_000_001, 1_000_000)] == ["w9"]
    assert reached(workouts[:10], 999_000, 1_000_000) == []
    assert reached([], 1_000_000, 500_000) == []
