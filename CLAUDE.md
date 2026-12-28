# Working on Tonal Planner

## Version number

- Every pull request that changes code raises the version by at least 0.0.1. One that only changes Markdown files
  (`todo.md`, `README.md`, this file) leaves it alone. It's set in one place: `__version__` in
  `src/tonalweb/__init__.py`. If another pull request merged first, raise it again from what's on `main`.
- Before committing, if the change might be big enough for a larger bump (0.x.0 or more), ask Caleb which it should be.
- The About page shows the version and the date of the last merge. The date is filled in by the deploy workflow;
  there's nothing to update by hand.

## Data version

- People's browsers keep their finished workout history between visits and only add new workouts to it. Raise
  `DATA_VERSION` in `src/tonalweb/history.py` in any pull request that changes what `build_movement_history` returns:
  a field added, removed or renamed, or a calculation changed (PRs, 1RMs, weights, volume, sets, names or sources).
  Otherwise new workouts use the new math on top of old ones using the old, until the weekly full reload.
- Raising it makes each browser read the whole history from Tonal once more, so leave it alone for changes that don't
  touch that data (pages, charts, filters, settings, the library).
- `static/js/history-merge.js` must keep giving what a full reload would. If something new depends on older workouts,
  as PRs do, work it out there too, and cover it in `tests/test_history_update.py`.
