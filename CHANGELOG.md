# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

- Add opt-in verbose API request logging, including rate-limit retry attempts.

### Fixed

- Closed or merged pull requests are dropped from `data/pull_requests.json`
  on refresh instead of lingering in the stored data and README counts.

### Added

- A Last updated column in the README repo table, using the most recent push date.

## [1.0.0] - 2026-12-04

### Added

- Good first issue tracker: a README table listing 14 repositories with
  counts of open issues labelled `good first issue` plus open issues
  labelled `help wanted`, and counts of open pull requests linked to a
  tracked issue.
- `gfi/fetch.py`: a stdlib-only Python 3.10+ fetch script that reads
  `data/repositories.txt`, queries the GitHub REST API for each repo, and
  writes `data/issues.json` and `data/pull_requests.json` and rewrites the
  README table.
- Daily refresh workflow (`.github/workflows/refresh.yml`) that runs the
  fetch at 06:00 UTC and commits updated data and README back to `main`
  when they change.
- `CONTRIBUTING.md` with the criteria a repository must meet to be tracked,
  an MIT `LICENSE`, and a "Suggest a repo" issue template.
- Tests for the fetch script in `tests/test_fetch.py`.
- DeepSource-style README header: a centered logo linked to
  goodfirstissue.xyloslabs.com, stars/forks/license/issues badges, welcome
  text, an "Adding a new project" criteria table, and a Contributors section.

[Unreleased]: https://github.com/Xylos-Labs/good-first-issue/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/Xylos-Labs/good-first-issue/releases/tag/v1.0.0
