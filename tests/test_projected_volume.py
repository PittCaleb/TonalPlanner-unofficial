"""The projected volume of a planned workout, run through the browser's own code."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).parent.parent / "src/tonalweb/static/js"
RUN = """
global.window = { addEventListener() {} };
global.document = { getElementById() { return null; }, addEventListener() {} };
const dir = process.argv[1];
["history-data", "weight-grid", "projected-volume"].forEach(f => require(dir + "/" + f + ".js"));
const P = window.TonalWebProjectedVolume;
const { moves, history } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const result = P.project(moves, history);
process.stdout.write(JSON.stringify({ result, text: P.describe(result) }));
"""
COLUMNS = ["date", "time", "activityId", "sets", "reps", "volume", "maxWeight", "best1rm", "setList", "pr", "recovery", "seconds"]


def session(date, volume, *sets, recovery=False):
    """Each set is (reps, weight, 1RM, mode codes...)."""
    rows = [[reps, weight, list(modes), 0, orm, weight] for reps, weight, orm, *modes in sets]
    return [date, "10:00", "w" + date, len(rows), 0, volume, 0, 0, rows, False, recovery, 0]


def entry(*sessions, **flags):
    return {"sessions": list(sessions), "timed": False, "noWeight": False, **flags}


def move(movement_id, *sets, alternating=False):
    return {"movementId": movement_id, "alternating": alternating, "sets": [{"mode": "", "pct": 100, **s} for s in sets]}


def project(moves, **by_id):
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    done = subprocess.run([node, "-e", RUN, str(JS)], input=json.dumps(
        {"moves": moves, "history": {"byId": by_id, "columns": COLUMNS}}), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


# 100 lbs x 10 reps is a 1RM of 132.99 in Tonal's math; the last session was lighter. Volume is 2 x weight x reps.
PRESS = entry(session("2026-01-01", 2000, (10, 100, 132.99)), session("2026-02-01", 1600, (10, 80, 106.392)))


def test_volume_uses_each_movements_own_multiple_for_1rm_and_last():
    got = project([move("press", {"reps": 10}, {"reps": 10})], press=PRESS)
    assert (got["result"]["best"], got["result"]["last"]) == (4000, 3200)
    assert got["text"] == {"best": "4,000 lbs", "last": "3,200 lbs", "notes": []}


def test_warm_ups_and_modes_count():
    got = project([move("press", {"reps": 10, "pct": 60})], press=PRESS)["result"]
    assert got["best"] == 60 * 10 * 2
    got = project([move("press", {"reps": 10, "mode": "E"})], press=PRESS)["result"]
    assert got["best"] == pytest.approx(95 * 10 * 2 * 1.11)


def test_alternating_reps_are_per_side():
    curl = entry(session("2026-01-01", 1000, (20, 50, 66.495)))   # 10 a side, logged together
    assert project([move("curl", {"reps": 10}, alternating=True)], curl=curl)["result"]["best"] == 1000


def test_lifts_done_for_time_are_estimated_and_marked():
    got = project([move("press", {"seconds": 30})], press=PRESS)
    assert got["result"]["best"] == 2000 and got["result"]["estimated"] == 1
    assert got["text"]["best"] == "≈ 2,000 lbs"
    assert got["text"]["notes"] == ["Approximate: 1 lift done for time, estimated at 3 seconds a rep."]


def test_moves_without_volume_are_left_out_and_unknown_ones_are_reported():
    got = project([move("press", {"reps": 10}), move("plank", {"seconds": 30}), move("march", {"seconds": 30}),
                   move("new", {"reps": 10}), move("gone", {"reps": 10})],
                  press=PRESS, plank=entry(noWeight=True), march=entry(timed=True), new=entry())
    assert got["result"] == {"best": 2000, "last": 1600, "estimated": 0, "missing": 2}
    assert got["text"]["notes"] == ["2 movements not counted: no weight history yet."]


def test_nothing_to_show_for_a_workout_with_no_volume():
    assert project([move("plank", {"seconds": 30})], plank=entry(noWeight=True))["text"] is None


def test_a_movement_only_done_in_modes_or_recovery_still_projects():
    only = entry(session("2026-01-01", 1110, (10, 100, 140, "E"), recovery=True))
    got = project([move("only", {"reps": 10})], only=only)["result"]
    assert got["best"] == got["last"] == pytest.approx(105 * 10)
