# Working on Tonal Planner

## Version number

- Every pull request that changes code raises the version by at least 0.0.1. One that only changes Markdown files
  (`todo.md`, `README.md`, this file) leaves it alone. It's set in one place: `__version__` in
  `src/tonalweb/__init__.py`. If another pull request merged first, raise it again from what's on `main`.
- Before committing, if the change might be big enough for a larger bump (0.x.0 or more), ask Caleb which it should be.
- The About page shows the version and the date of the last merge. The date is filled in by the deploy workflow;
  there's nothing to update by hand.

## Release notes

- **Every release updates the release history, and Caleb approves the wording first.** Before adding an entry, ask him
  what he'd like it to say, show him the exact name and bullets you propose, and wait for his OK. Don't push
  an entry he hasn't approved, and ask again if the wording changes.
- Every pull request that raises the version adds an entry at the top of `RELEASES` in `src/tonalweb/releases.py`: the
  same version, the date it's expected to merge, a short name for its main feature, and a bullet for each change. A
  test fails if the newest entry doesn't match `__version__`. If the merge slips to another day, update the date.
- The Release history page is public. Write what someone using the site would notice, in plain words, and leave out how
  the site is built, hosted or run. If there's nothing to notice, use one line saying so.

## Owner's manual

- **Every pull request that adds, changes or removes a feature updates the owner's manual in the same pull request**:
  `src/tonalweb/templates/manual.html`, public at `/manual`. Check everywhere the feature appears: its own section,
  the contents, the filter and sorting reference, the badges, the glossary, "What's kept, and where", troubleshooting,
  and "What you can't do in the Tonal app".
- Retake any picture that no longer matches the site. They're in `src/tonalweb/static/img/manual`. Never show a real
  name or email address in one.
- Update the one-page overview (`src/tonalweb/templates/overview.html`) too if the feature is mentioned there or is big
  enough to be. It must still print on one page.

## Data version

- People's browsers keep their finished workout history between visits and only add new workouts to it. Raise
  `DATA_VERSION` in `src/tonalweb/history.py` in any pull request that changes what `build_movement_history` returns:
  a field added, removed or renamed, or a calculation changed (PRs, 1RMs, weights, volume, sets, names or sources).
  Otherwise new workouts use the new math on top of old ones using the old, until the weekly full reload.
- Raising it makes each browser read the whole history from Tonal once more, so leave it alone for changes that don't
  touch that data (pages, charts, filters, settings, the library).
- `static/js/history-merge.js` must keep giving what a full reload would. If something new depends on older workouts,
  as PRs do, work it out there too, and cover it in `tests/test_history_update.py`.
