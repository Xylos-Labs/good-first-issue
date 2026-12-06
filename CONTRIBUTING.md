# Contributing

Thanks for helping grow the list. Please read and follow our
[Code of Conduct](CODE_OF_CONDUCT.md).

There are two ways to contribute:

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

## Rate limits and tokens

`gfi/fetch.py` calls the GitHub REST API, which limits how many requests
you can make per hour:

- Without a token: 60 requests per hour, shared by your IP address.
- With a personal access token: 5,000 requests per hour.

One fetch run makes 4 requests per tracked repo: 1 for the repo metadata,
1 per tracked label (`good first issue` and `help wanted`), and 1 for the
open pull requests. With a token set, a repo that has both tracked issues
and open PRs makes 1 extra GraphQL request for manually linked issues.
The list currently has 34 repos, so a full run needs about 136 requests -
more than double the 60 per hour allowed without a token. Without a token
the run will hit the limit partway through.

When the limit is hit, GitHub answers with HTTP 403 and the fetch prints
a warning and skips that repo: it shows a count of 0 in the README table
and its issues are missing from the output, while the other repos are
still fetched. You can tell a run is unauthenticated by the message
`No GITHUB_TOKEN set, using unauthenticated requests (60/hour limit).`

To run a full fetch, set a token first:

1. On GitHub, go to Settings, Developer settings, Personal access tokens,
   Tokens (classic).
2. Generate a new token. No scopes are needed - all tracked repos are
   public and the fetch only reads data.
3. Pass the token through the environment when you run the fetch:

    GITHUB_TOKEN=<your-token> python -m gfi.fetch

Do not commit the token, and do not paste it into issues or pull requests.
If you only want to check that the fetch works without writing files, use
`python -m gfi.fetch --dry-run` - a token is still recommended for a full
run.
