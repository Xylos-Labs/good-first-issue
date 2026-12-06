# Contributing

Thanks for helping grow the list. There are two ways to contribute:

## Suggest a repository

Open an issue using the "Suggest a repo" template, or open a pull request
that adds one `owner/repo` line to `data/repositories.txt` and refreshes the
data with `python -m gfi.fetch`.

A repo belongs on the list when it meets all of these:

- It has open issues labelled `good first issue` or `help wanted`.
- It is actively maintained: a commit or a merged pull request in the last
  6 months, and maintainers who respond to issues or pull requests.
- Its tracked issues are genuinely beginner sized: a clear
  description, a small scope, and no deep prior knowledge of the codebase.

Repos that are archived, abandoned, or whose `good first issue` / `help
wanted` labels are unused do not belong here.

## Fix the fetch script or the docs

- `gfi/fetch.py` is stdlib-only Python 3.10+ - please keep it that way.
- Add or update tests in `tests/` for any behaviour change.
- Add an entry under `[Unreleased]` in `CHANGELOG.md` for any user-visible change.
- Run `python -m unittest discover -s tests -v` before opening a pull
  request.
- Do not use em dashes or en dashes anywhere - use a hyphen `-` instead.
