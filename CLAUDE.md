# Working on Tonal Planner

## Version number

- Every pull request that changes code raises the version by at least 0.0.1. One that only changes Markdown files
  (`todo.md`, `README.md`, this file) leaves it alone. It's set in one place: `__version__` in
  `src/tonalweb/__init__.py`. If another pull request merged first, raise it again from what's on `main`.
- Before committing, if the change might be big enough for a larger bump (0.x.0 or more), ask Caleb which it should be.
- The About page shows the version and the date of the last merge. The date is filled in by the deploy workflow;
  there's nothing to update by hand.
