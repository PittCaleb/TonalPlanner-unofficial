"""The names of the files the Export buttons save."""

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
