# Good First Issue

Make your first open-source contribution. This repo tracks repositories with
open issues labelled `good first issue` or `help wanted`, starting with the
Xylos-Labs projects and a few popular open-source repos.

**Browse all new good first issues at [goodfirstissue.xyloslabs.com](https://goodfirstissue.xyloslabs.com) - new good first issues are listed there.**

## Tracked repositories

Counts below cover open issues labelled `good first issue` **plus** open
issues labelled `help wanted`. "Open linked PRs" counts the open pull
requests that mention a tracked issue number (for example "Fixes #123").

<!-- BEGIN REPOS -->

| Repository | Language | Stars | Open issues | Open linked PRs |
| --- | --- | ---: | ---: | ---: |
| [Xylos-Labs/agent-memory-mini](https://github.com/Xylos-Labs/agent-memory-mini) | Python | 3 | [15](https://github.com/Xylos-Labs/agent-memory-mini/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 3 |
| [Xylos-Labs/agent-ops-mini](https://github.com/Xylos-Labs/agent-ops-mini) | Python | 1 | [19](https://github.com/Xylos-Labs/agent-ops-mini/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 3 |
| [Xylos-Labs/xylos-llm-apps](https://github.com/Xylos-Labs/xylos-llm-apps) | Python | 0 | [24](https://github.com/Xylos-Labs/xylos-llm-apps/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 2 |
| [Xylos-Labs/dna-promoter-classifier](https://github.com/Xylos-Labs/dna-promoter-classifier) | Python | 1 | [5](https://github.com/Xylos-Labs/dna-promoter-classifier/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [microsoft/vscode](https://github.com/microsoft/vscode) | TypeScript | 195732 | [114](https://github.com/microsoft/vscode/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [kubernetes/kubernetes](https://github.com/kubernetes/kubernetes) | Go | 129201 | [100](https://github.com/kubernetes/kubernetes/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 2 |
| [vercel/next.js](https://github.com/vercel/next.js) | JavaScript | 143956 | [11](https://github.com/vercel/next.js/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [facebook/react](https://github.com/facebook/react) | JavaScript | 252724 | [1](https://github.com/facebook/react/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [python/cpython](https://github.com/python/cpython) | Python | 78241 | [0](https://github.com/python/cpython/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [golang/go](https://github.com/golang/go) | Go | 139746 | [100](https://github.com/golang/go/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [rust-lang/rust](https://github.com/rust-lang/rust) | Rust | 122598 | [0](https://github.com/rust-lang/rust/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [freeCodeCamp/freeCodeCamp](https://github.com/freeCodeCamp/freeCodeCamp) | TypeScript | 459907 | [13](https://github.com/freeCodeCamp/freeCodeCamp/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 10 |
| [firstcontributions/first-contributions](https://github.com/firstcontributions/first-contributions) | - | 57083 | [1](https://github.com/firstcontributions/first-contributions/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |
| [nodejs/node](https://github.com/nodejs/node) | JavaScript | 123844 | [13](https://github.com/nodejs/node/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22%20OR%20label%3A%22help%20wanted%22) | 0 |

<!-- END REPOS -->

The table above is refreshed daily by the refresh workflow (see
`.github/workflows/refresh.yml`). Each count links to that repo's open
tracked-issue search on GitHub. The raw data behind the table lives in
`data/issues.json` (issues, with a `linked_prs` field per issue) and
`data/pull_requests.json` (open pull requests linked to tracked issues).

## Add a repository

1. Add one `owner/repo` line to `data/repositories.txt`.
2. Run the fetch script to refresh the data and the table:

```sh
python -m gfi.fetch
```

3. Commit `data/repositories.txt`, `data/issues.json`,
   `data/pull_requests.json` and `README.md`.

The repo must have open issues labelled `good first issue` or `help wanted`
and be actively maintained - see [CONTRIBUTING.md](CONTRIBUTING.md) for the
criteria.

## How it works

`gfi/fetch.py` is stdlib-only Python 3.10+. It reads
`data/repositories.txt`, calls the GitHub REST API for each repo (repo
metadata, open issues for each tracked label, and open pull requests), writes
`data/issues.json` and `data/pull_requests.json`, and rewrites the table in
this README between the `<!-- BEGIN REPOS -->` and `<!-- END REPOS -->`
markers. An issue carrying both labels is listed once, with both labels
recorded in its `matched_labels` field.

```sh
# Refresh the data (needs no token for the default repo list,
# but a token raises the limit from 60 to 5,000 requests/hour)
GITHUB_TOKEN=ghp_... python -m gfi.fetch

# Run the tests (stdlib unittest, no network)
python -m unittest discover -s tests -v
```

A scheduled workflow runs the fetch daily at 06:00 UTC and commits
`data/issues.json`, `data/pull_requests.json` and `README.md` back to `main`
when they change.

## License

MIT - see [LICENSE](LICENSE).
