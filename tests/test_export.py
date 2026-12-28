"""The files the Export buttons save: their names, and the whole-workout columns."""

import csv
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_app import client, fake_tonal, sign_in  # noqa: F401  (fixtures and helpers)

EXPORT_JS = Path(__file__).parent.parent / "src/tonalweb/static/js/history-export.js"
RUN = """
const names = JSON.parse(require("fs").readFileSync(0, "utf8"));
let name, link;
global.window = { TonalWebHistory: { windowStart: function () { return ""; } } };
global.document = {
  body: { getAttribute: function (key) { return key === "data-name" ? name : null; }, appendChild: function () {} },
  createElement: function () { link = { click: function () {}, remove: function () {} }; return link; }
};
URL.createObjectURL = function () { return "blob:x"; };
URL.revokeObjectURL = function () {};
require(process.argv[1]);
process.stdout.write(JSON.stringify(names.map(function (n) {
  name = n;
  window.TonalWebExport.workouts({ movements: [] }, []);
  const workouts = link.download;
  window.TonalWebExport.movements({}, [], null);
  return [workouts, link.download];
})));
"""


WORKOUTS = """
const workouts = JSON.parse(require("fs").readFileSync(0, "utf8"));
let blob;
global.window = { TonalWebHistory: {} };
global.document = {
  body: { getAttribute: function () { return ""; }, appendChild: function () {} },
  createElement: function () { return { click: function () {}, remove: function () {} }; }
};
URL.createObjectURL = function (b) { blob = b; return "blob:x"; };
URL.revokeObjectURL = function () {};
require(process.argv[1]);
window.TonalWebExport.workouts({ movements: [] }, workouts);
blob.text().then(function (text) { process.stdout.write(text); });
"""


def test_workouts_export_has_time_under_tension_and_density():
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    base = {"date": "2026-12-27", "time": "16:08", "movements": []}
    workouts = [{**base, "name": "Holiday Break 1", "duration": 4734, "timeUnderTension": 926, "volume": 16602},
                {**base, "name": "No figures", "duration": None, "timeUnderTension": None, "volume": 500}]
    done = subprocess.run([node, "-e", WORKOUTS, str(EXPORT_JS)], input=json.dumps(workouts), capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    table = list(csv.reader(done.stdout.lstrip("\ufeff").splitlines()))
    assert {len(row) for row in table} == {len(table[0])}   # every row lines up with the headings
    rows = [dict(zip(table[0], row)) for row in table[1:]]
    columns = ("Workout minutes", "Time under tension (minutes)", "Density (lbs/min)")
    assert [tuple(row[c] for c in columns) for row in rows] == [("79", "15.4", "210"), ("", "", "")]


def test_export_file_names_say_whose_they_are():
    node = shutil.which("node")
    if not node:
        pytest.skip("node isn't installed")
    expected = {"Caleb": "-caleb", "Coach C": "-coach-c", "Zoë": "-zoë", "Sam's / <b>": "-sams-b", "../..": "", "": ""}
    done = subprocess.run([node, "-e", RUN, str(EXPORT_JS)], input=json.dumps([*expected, None]), capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    for files, who in zip(json.loads(done.stdout), [*expected.values(), ""]):
        for file, kind in zip(files, ("workouts", "movements")):
            assert re.fullmatch(rf"tonal-{kind}{who}-\d{{4}}-\d\d-\d\d\.csv", file), file


@pytest.mark.parametrize("path", ["/workouts", "/movements"])
def test_export_pages_carry_the_name(client, path):  # noqa: F811
    sign_in(client)
    assert re.search(r'<body[^>]* data-name="[^"]+"', client.get(path).text)
