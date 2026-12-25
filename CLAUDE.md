# Working on Tonal Planner

## Version number

- Every pull request raises the version by at least 0.0.1. It's set in one place: `__version__` in
  `src/tonalweb/__init__.py`. If another pull request merged first, raise it again from what's on `main`.
- Before committing, if the change might be big enough for a larger bump (0.x.0 or more), ask Caleb which it should be.
- The About page shows the version and the date of the last merge. The date is filled in by the deploy workflow;
  there's nothing to update by hand.
