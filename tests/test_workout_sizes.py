"""Workout sizes on the Volume page: which workouts belong to each milestone, and how they're grouped and summed up."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).parent.parent / "src/tonalweb/static/js"
RUN = """
global.window = {};
require(process.argv[1]);
require(process.argv[2]);
const [volumes, step, size] = JSON.parse(require("fs").readFileSync(0, "utf8"));
const M = window.TonalWebMilestones, S = window.TonalWebSizes;
const workouts = volumes.map((volume, n) => ({ id: "w" + n, date: new Date(Date.UTC(2026, 0, 1 + n)).toISOString().slice(0, 10), volume }));
const entries = M.build(workouts, null).entries;
const max = Math.max(...volumes);
process.stdout.write(JSON.stringify(S.brackets(entries, M.reached(entries, step), step).map(b => ({
  key: b.key, from: b.from, current: b.current, ids: b.workouts.map(w => w.id),
  groups: S.groups(b.workouts, size, max), summary: S.summary(b.workouts) }))));
"""


def sizes(volumes, step=500_000, size=100_000):
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    done = subprocess.run([node, "-e", RUN, str(JS / "milestones.js"), str(JS / "workout-sizes.js")],
                          input=json.dumps([volumes, step, size]), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_each_workout_is_in_the_milestone_it_finished():
    current, first, everything = sizes([200_000, 200_000, 200_000, 50_000, 100_000])
    assert (current["key"], current["from"], current["current"]) == ("1000000", 500_000, True)
    assert current["ids"] == ["w3", "w4"]
    assert (first["key"], first["from"], first["current"]) == ("500000", 0, False)
    assert first["ids"] == ["w0", "w1", "w2"]          # the third one crossed 500,000
    assert everything["key"] == "all" and len(everything["ids"]) == 5


def test_groups_share_one_scale_and_hold_every_workout():
    current, first, everything = sizes([200_000, 200_000, 200_000, 50_000, 100_000])
    assert current["groups"] == [1, 1, 0]              # exactly 100,000 starts the second group
    assert first["groups"] == [0, 0, 3]
    assert everything["groups"] == [1, 1, 3]


def test_summary():
    current, first, everything = sizes([200_000, 200_000, 200_000, 50_000, 100_000])
    assert current["summary"] == {"count": 2, "median": 75_000, "average": 75_000, "biggest": 100_000}
    assert everything["summary"] == {"count": 5, "median": 200_000, "average": 150_000, "biggest": 200_000}


def test_no_empty_bracket_right_after_a_milestone_or_before_the_first():
    assert [b["key"] for b in sizes([250_000, 250_000])] == ["500000", "all"]
    only, everything = sizes([10_000])
    assert only["current"] and only["ids"] == everything["ids"] == ["w0"]
