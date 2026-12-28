"""Fetch open beginner issues and their linked PRs for tracked repos.

Stdlib only, Python 3.10+. Reads data/repositories.txt (one owner/repo per
line), calls the GitHub REST API, writes data/issues.json and
data/pull_requests.json, and refreshes the tracked-repos table in README.md
between the markers:

    <!-- BEGIN REPOS -->
    <!-- END REPOS -->

data/issues.json also carries a "by_language" grouping with per-language
repo and open issue counts, built from the same rows as the README table,
so the counts always match the table.
A "Last refreshed: ..." line in UTC, matching the generated_at timestamp in
data/issues.json, is written under the table on every run.
It also refreshes the "Issues by language" breakdown in README.md between
the markers:

    <!-- BEGIN LANGUAGES -->
    <!-- END LANGUAGES -->

Tracked issue labels: "good first issue" and "help wanted". An issue carrying
both labels is listed once, with both labels recorded in "matched_labels".

Linked PRs: for each repo the open pull requests (up to 30) are fetched, and
a PR is linked to a tracked issue when the PR title or body mentions the
issue number as "#<number>" (for example "Fixes #123" or "closes #45").
With a token, GitHub's manually linked issues are also included.
Links are recorded per issue ("linked_prs") and in data/pull_requests.json.

Usage:
    python -m gfi.fetch
    python -m gfi.fetch --repo microsoft/vscode
    python -m gfi.fetch --repo microsoft/vscode --repo facebook/react

With --repo, only the named repo(s) are fetched. Their entries in
data/issues.json and data/pull_requests.json are replaced and their rows
in the README table are updated; every other repo's entries are left
exactly as they were. A named repo must be listed in
data/repositories.txt, otherwise the run fails with a clear error.
A repo whose refresh fails keeps its previous entries.

Environment:
    GITHUB_TOKEN - optional personal access token. When set, requests are
        authenticated (5,000 requests/hour). Without a token the API allows
        only 60 requests/hour from the caller's IP. One run makes 4 requests
        per repo (metadata, one issues call per label, one pull-request call),
        plus one GraphQL request for manual links when authenticated and the
        repo has both tracked issues and open PRs.

Notes:
    - The list-issues endpoint returns pull requests too; those are filtered
      out (API items with a "pull_request" key).
    - Issues are sorted newest first.
    - A repo that fails (network error, 404, rate limit) is skipped with a
      warning; the other repos still make it into the output, and the failed
      repo shows a count of 0 in the README table.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

VERBOSE = False

API_BASE = "https://api.github.com"
LABELS = ["good first issue", "help wanted"]
PER_PAGE = 100
PR_PER_PAGE = 30
TABLE_BEGIN = "<!-- BEGIN REPOS -->"
TABLE_END = "<!-- END REPOS -->"
LANG_BEGIN = "<!-- BEGIN LANGUAGES -->"
LANG_END = "<!-- END LANGUAGES -->"
ISSUE_REF_RE = re.compile(r"(?<![\w./-])(?:([\w-]+/[\w.-]+))?#(\d+)\b")

ROOT = Path(__file__).resolve().parent.parent
REPOS_FILE = ROOT / "data" / "repositories.txt"
ISSUES_FILE = ROOT / "data" / "issues.json"
PRS_FILE = ROOT / "data" / "pull_requests.json"
README_FILE = ROOT / "README.md"


def parse_repo_list(text: str) -> list[str]:
    """Parse a repositories.txt body into a list of "owner/repo" strings.

    Blank lines and lines starting with "#" are ignored. Duplicates are
    removed, keeping the first occurrence. Invalid entries raise ValueError.
    """
    repos: list[str] = []
    invalid: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", line) or line.split("/")[1] in {".", ".."}:
            invalid.append(line)
            continue
        if line not in repos:
            repos.append(line)
    if invalid:
        raise ValueError("Invalid repository entries: " + ", ".join(repr(line) for line in invalid))
    return repos


def build_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "xylos-labs-good-first-issue",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def api_get(url: str, token: str | None) -> object:
    """GET a GitHub API URL and return the decoded JSON body."""
    request = urllib.request.Request(url, headers=build_headers(token))
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if VERBOSE:
                    print(f"GET {url} status={response.status}", file=sys.stderr)
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            if VERBOSE:
                print(f"GET {url} failed: {exc}", file=sys.stderr)
            if not isinstance(exc, urllib.error.HTTPError) or exc.code not in (403, 429) or attempt == 3:
                raise
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                delay = max(0.0, float(retry_after)) if retry_after else 5 * 2**attempt
            except ValueError:
                delay = 5 * 2**attempt
            time.sleep(delay)



def normalize_issue(
    raw: dict, repo: str, language: str | None, stars: int, matched_labels: list[str]
) -> dict | None:
    """Normalise one raw API issue dict, or return None for pull requests.

    Pull requests appear in the issues endpoint with a "pull_request" key.
    """
    if "pull_request" in raw:
        return None
    labels = [label.get("name", "") for label in raw.get("labels", []) if isinstance(label, dict)]
    return {
        "repo": repo,
        "number": raw.get("number"),
        "title": raw.get("title", ""),
        "url": raw.get("html_url", ""),
        "labels": labels,
        "matched_labels": matched_labels,
        "created_at": raw.get("created_at", ""),
        "author": (raw.get("user") or {}).get("login", ""),
        "language": language,
        "stars": stars,
        "linked_prs": [],
    }


def fetch_repo_issues(
    repo: str,
    token: str | None,
    notes_out: list[str] | None = None,
    *,
    metadata_out: dict | None = None,
) -> tuple[list[dict], str | None, int, str]:
    """Fetch open tracked-label issues for one repo, deduplicated by number.

    Returns (issues, language, stars, error). error is "" on success.
    When supplied, metadata_out also receives the push timestamp.
    An issue matching both labels is returned once, with both labels in
    "matched_labels". If the metadata call fails, the whole repo is skipped;
    if one label call fails, the other label's issues are still kept and the
    error is reported.
    """
    try:
        meta = api_get(f"{API_BASE}/repos/{repo}", token)
    except urllib.error.HTTPError as exc:
        return [], None, 0, (
            f"{repo} returned 404 - the repo may have been renamed or deleted"
            if exc.code == 404 else f"HTTP {exc.code} on repo metadata"
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return [], None, 0, f"network error on repo metadata: {exc}"
    if not isinstance(meta, dict):
        return [], None, 0, "unexpected repo metadata shape"
    language = meta.get("language")
    stars = meta.get("stargazers_count", 0) or 0
    if metadata_out is not None:
        metadata_out["pushed_at"] = meta.get("pushed_at")
    notes: list[str] = []
    if meta.get("archived") is True:
        notes.append("archived")
    full_name = meta.get("full_name")
    if isinstance(full_name, str) and full_name and full_name != repo:
        notes.append(f"renamed to {full_name}")
    if notes_out is not None:
        notes_out.extend(notes)
    by_number: dict[int, dict] = {}
    errors: list[str] = []
    for label in LABELS:
        encoded = label.replace(" ", "%20")
        url = (
            f"{API_BASE}/repos/{repo}/issues"
            f"?state=open&labels={encoded}&per_page={PER_PAGE}"
        )
        page = 1
        while True:
            try:
                items = api_get(f"{url}&page={page}", token)
            except urllib.error.HTTPError as exc:
                errors.append(f"HTTP {exc.code} on issues labelled {label!r}, page {page}")
                break
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                errors.append(f"network error on issues labelled {label!r}: {exc}")
                break
            if not isinstance(items, list):
                errors.append(f"unexpected issues shape for label {label!r}")
                break
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                number = raw.get("number")
                if number in by_number:
                    existing = by_number[number]
                    if label not in existing["matched_labels"]:
                        existing["matched_labels"].append(label)
                    continue
                issue = normalize_issue(raw, repo, language, stars, [label])
                if issue is not None:
                    by_number[number] = issue
            if len(items) < PER_PAGE:
                break
            page += 1
    return list(by_number.values()), language, stars, "; ".join(errors)


def normalize_pr(raw: dict, repo: str) -> dict:
    """Normalise one raw API pull-request dict."""
    return {
        "repo": repo,
        "pr_number": raw.get("number"),
        "pr_title": raw.get("title", ""),
        "pr_url": raw.get("html_url", ""),
        "author": (raw.get("user") or {}).get("login", ""),
        "state": raw.get("state", "open"),
        "linked_issue_numbers": [],
    }


def drop_stale_prs(prs: list[dict]) -> list[dict]:
    """Keep only PRs that are still open.

    A PR recorded by an earlier refresh can since have closed or merged;
    it must not stay in data/pull_requests.json or count in the README.
    Records without a state are kept, matching normalize_pr's default.
    """
    return [
        pr for pr in prs
        if isinstance(pr, dict) and pr.get("state", "open") == "open"
    ]


def extract_issue_refs(text: str, repo: str | None = None) -> list[int]:
    """Find unqualified references and references qualified with this repo."""
    return [
        int(number)
        for target, number in ISSUE_REF_RE.findall(text or "")
        if not target or (repo and target.lower() == repo.lower())
    ]


def fetch_repo_prs(repo: str, token: str | None) -> tuple[list[dict], dict[int, str], str]:
    """Fetch open pull requests for one repo (up to PR_PER_PAGE).

    Returns (prs, bodies, error). bodies maps PR number to its body text,
    which is where "Fixes #123" references usually live. error is "" on
    success.
    """
    url = f"{API_BASE}/repos/{repo}/pulls?state=open&per_page={PR_PER_PAGE}"
    try:
        items = api_get(url, token)
    except urllib.error.HTTPError as exc:
        return [], {}, f"HTTP {exc.code} on pull requests"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return [], {}, f"network error on pull requests: {exc}"
    if not isinstance(items, list):
        return [], {}, "unexpected pull requests shape"
    prs: list[dict] = []
    bodies: dict[int, str] = {}
    for raw in items:
        if not isinstance(raw, dict):
            continue
        if raw.get("state", "open") != "open":
            continue
        author = raw.get("user") or {}
        if author.get("type") == "Bot" or author.get("login", "").endswith("[bot]"):
            continue
        prs.append(normalize_pr(raw, repo))
        if raw.get("number") is not None:
            bodies[raw["number"]] = raw.get("body") or ""
    return prs, bodies, ""


def fetch_manual_pr_links(repo: str, prs: list[dict], token: str) -> dict[int, set[int]]:
    """Fetch manually linked issues for this repo's open PRs in one request."""
    owner, name = repo.split("/", 1)
    numbers = [pr["pr_number"] for pr in prs if isinstance(pr["pr_number"], int)]
    if not numbers:
        return {}
    # GitHub allows at most 10 manual issue links per PR.
    selections = "\n".join(
        f"pr{n}: pullRequest(number: {n}) {{"
        " closingIssuesReferences(first: 10, userLinkedOnly: true)"
        " { nodes { number repository { nameWithOwner } } } }"
        for n in numbers
    )
    query = (
        "query($owner: String!, $name: String!) {"
        f" repository(owner: $owner, name: $name) {{ {selections} }} }}"
    )
    payload = {"query": query, "variables": {"owner": owner, "name": name}}
    request = urllib.request.Request(
        f"{API_BASE}/graphql",
        data=json.dumps(payload).encode("utf-8"),
        headers={**build_headers(token), "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    repository = (result.get("data") or {}).get("repository")
    if result.get("errors") or not repository:
        raise ValueError("GitHub did not return manual PR links")

    links: dict[int, set[int]] = {}
    for number in numbers:
        pr = repository.get(f"pr{number}") or {}
        connection = pr.get("closingIssuesReferences") or {}
        links[number] = {
            node["number"]
            for node in connection.get("nodes") or []
            if node and node["repository"]["nameWithOwner"].casefold() == repo.casefold()
        }
    return links


def link_prs_to_issues(
    issues: list[dict],
    prs: list[dict],
    raw_pr_bodies: dict[int, str],
    manual_links: dict[int, set[int]] | None = None,
) -> list[dict]:
    """Link PRs by GitHub manual links and #<number> mentions in title or body.

    Only links to issues present in the tracked list for the same repo.
    Returns the PRs that link to at least one tracked issue, with
    "linked_issue_numbers" filled in, and fills each issue's "linked_prs".
    """
    tracked = {issue["number"] for issue in issues}
    by_number = {issue["number"]: issue for issue in issues}
    linked: list[dict] = []
    manual_links = manual_links or {}
    for pr in prs:
        number = pr["pr_number"]
        text = pr["pr_title"] + "\n" + raw_pr_bodies.get(number, "")
        mentions = set(extract_issue_refs(text, pr.get("repo")))
        refs = tracked.intersection(mentions | manual_links.get(number, set()))
        if not refs:
            continue
        pr["linked_issue_numbers"] = sorted(refs)
        linked.append(pr)
        for number in pr["linked_issue_numbers"]:
            by_number[number]["linked_prs"].append(pr["pr_number"])
    for issue in issues:
        issue["linked_prs"] = sorted(set(issue["linked_prs"]))
    return linked


def sort_issues_newest_first(issues: list[dict]) -> list[dict]:
    def key(item: dict) -> str:
        return item.get("created_at", "")

    return sorted(issues, key=key, reverse=True)


def tracked_issues_url(repo: str) -> str:
    """GitHub search URL for a repo's open tracked-label issues."""
    query = 'is:issue is:open label:"good first issue" OR label:"help wanted"'
    return f"https://github.com/{repo}/issues?q=" + urllib.parse.quote(query, safe="")


def format_push_date(pushed_at: object) -> str:
    """Return the calendar date from a GitHub push timestamp, if available."""
    if isinstance(pushed_at, str):
        try:
            return date.fromisoformat(pushed_at[:10]).isoformat()
        except ValueError:
            pass
    return "-"


def build_repo_rows(
    repos: list[str],
    meta: dict[str, dict],
    counts: dict[str, int],
    pr_counts: dict[str, int],
) -> list[dict]:
    """Build one README table row per tracked repo, sorted by open-issue count.

    Rows are sorted by open-issue count, highest first. The sort is stable,
    so repos with the same count keep their repositories.txt order. The
    input list is not modified; only the display order changes.
    """
    rows: list[dict] = []
    for repo in repos:
        info = meta.get(repo, {})
        rows.append(
            {
                "repo": repo,
                "language": info.get("language") or "-",
                "count": counts.get(repo, 0),
                "stars": info.get("stars", 0),
                "pr_count": pr_counts.get(repo, 0),
                "last_updated": format_push_date(info.get("pushed_at")),
                "url": tracked_issues_url(repo),
            }
        )
    return sorted(rows, key=lambda row: row["count"], reverse=True)


def render_repo_row(row: dict) -> str:
    """Render one tracked-repo Markdown table row."""
    return (
        f"| [{row['repo']}](https://github.com/{row['repo']}) "
        f"| {row['language']} | {row['stars']} "
        f"| [{row['count']}]({row['url']}) | {row['pr_count']} | {row.get('last_updated', '-')} |"
    )


def render_repo_table(rows: list[dict]) -> str:
    """Render the tracked-repos Markdown table."""
    lines = [
        "| Repository | Language | Stars | Open issues | Open linked PRs | Last updated |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(render_repo_row(row))
    return "\n".join(lines)


UNKNOWN_LANGUAGE = "Unknown"


def build_by_language(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Group repo and open-issue counts by primary language.

    Rows are the same rows rendered in the README table, so the counts
    here always match the table. Repos without a known language (shown
    as "-" in the table) are grouped under "Unknown". Languages are
    ordered by issue count descending, then name ascending.
    """
    grouped: dict[str, dict[str, int]] = {}
    for row in rows:
        language = row["language"]
        if language == "-":
            language = UNKNOWN_LANGUAGE
        entry = grouped.setdefault(language, {"repos": 0, "issues": 0})
        entry["repos"] += 1
        entry["issues"] += row["count"]
    return dict(
        sorted(grouped.items(), key=lambda item: (-item[1]["issues"], item[0]))
    )


def format_last_refreshed(generated_at: str) -> str:
    """Format a generated_at timestamp as a README "Last refreshed" line.

    generated_at is the ISO 8601 UTC timestamp stored in data/issues.json
    (for example "2026-12-04T03:25:00.123456Z"). The line shows the same
    moment in UTC to minute precision, for example
    "Last refreshed: 2026-12-04 03:25 UTC". An unparseable value is shown
    as-is rather than failing the refresh.
    """
    try:
        moment = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        stamp = moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError, AttributeError):
        stamp = generated_at
    return f"Last refreshed: {stamp}"


REPO_ROW_RE = re.compile(r"^\| \[([^\]]+)\]\(https://github\.com/[^)]+\)")


def update_readme_rows(readme_text: str, rows: list[dict], repos: list[str]) -> str:
    """Replace only the given repos' rows in the README table.

    Rows for every other repo are left untouched. A row for a refreshed
    repo that is missing from the table is inserted in repositories.txt
    order. Returns the text unchanged when the markers are missing.
    """
    begin = readme_text.find(TABLE_BEGIN)
    end = readme_text.find(TABLE_END)
    if begin == -1 or end == -1 or end < begin:
        return readme_text
    head = readme_text[: begin + len(TABLE_BEGIN)]
    tail = readme_text[end:]
    lines = readme_text[begin + len(TABLE_BEGIN) : end].split("\n")
    new_lines = {row["repo"]: render_repo_row(row) for row in rows}
    replaced: set[str] = set()
    out: list[str] = []
    for line in lines:
        match = REPO_ROW_RE.match(line)
        if match and match.group(1) in new_lines:
            out.append(new_lines[match.group(1)])
            replaced.add(match.group(1))
        else:
            out.append(line)
    for repo in new_lines:
        if repo in replaced:
            continue
        line = new_lines[repo]
        index = repos.index(repo)
        insert_at: int | None = None
        for previous in reversed(repos[:index]):
            for i, existing in enumerate(out):
                match = REPO_ROW_RE.match(existing)
                if match and match.group(1) == previous:
                    insert_at = i + 1
                    break
            if insert_at is not None:
                break
        if insert_at is None:
            for following in repos[index + 1 :]:
                for i, existing in enumerate(out):
                    match = REPO_ROW_RE.match(existing)
                    if match and match.group(1) == following:
                        insert_at = i
                        break
                if insert_at is not None:
                    break
        if insert_at is None:
            insert_at = len(out)
            while insert_at > 0 and out[insert_at - 1].strip() == "":
                insert_at -= 1
        out.insert(insert_at, line)
    return head + "\n".join(out) + tail


def load_json_payload(path: Path) -> dict:
    """Load a previously written JSON data file, or {} if missing/invalid."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}
def build_language_rows(repo_rows: list[dict]) -> list[dict]:
    """Aggregate repo rows into one row per language.

    Each row has the language, the number of tracked repos in that language
    and the number of open issues in that language. Repos with no language
    already show as "-" in the repo rows, so they group under one "-" row.
    Rows are sorted by open issues descending, then repos descending, then
    language ascending, so the order is deterministic. Totals match the
    repos table exactly because both are built from the same repo rows.
    """
    totals: dict[str, dict] = {}
    for row in repo_rows:
        language = row["language"]
        entry = totals.setdefault(language, {"language": language, "repos": 0, "issues": 0})
        entry["repos"] += 1
        entry["issues"] += row["count"]
    return sorted(
        totals.values(),
        key=lambda item: (-item["issues"], -item["repos"], item["language"]),
    )


def render_language_table(rows: list[dict]) -> str:
    """Render the per-language breakdown Markdown table."""
    lines = [
        "| Language | Repos | Open issues |",
        "| --- | ---: | ---: |",
    ]
    for row in rows:
        lines.append(f"| {row['language']} | {row['repos']} | {row['issues']} |")
    return "\n".join(lines)


def update_readme_section(
    readme_text: str, content: str, begin_marker: str, end_marker: str
) -> str:
    """Replace the content between two markers with new content.

    Returns the updated text. If the markers are missing, the text is
    returned unchanged.
    """
    begin = readme_text.find(begin_marker)
    end = readme_text.find(end_marker)
    if begin == -1 or end == -1 or end < begin:
        return readme_text
    head = readme_text[: begin + len(begin_marker)]
    tail = readme_text[end:]
    return f"{head}\n\n{content}\n\n{tail}"


def update_readme_table(readme_text: str, table: str, generated_at: str | None = None) -> str:
    """Replace the content between the REPOS markers with the new table.

    When generated_at is given, a "Last refreshed: ..." line matching that
    timestamp is written under the table, inside the markers, so every
    refresh updates it. Returns the updated text. If the markers are
    missing, the text is returned unchanged.
    """
    content = table
    if generated_at is not None:
        content = f"{table}\n\n{format_last_refreshed(generated_at)}"
    return update_readme_section(readme_text, content, TABLE_BEGIN, TABLE_END)


def update_readme_language_table(readme_text: str, table: str) -> str:
    """Replace the content between the LANGUAGES markers with the new table.

    Returns the updated text. If the markers are missing, the text is
    returned unchanged.
    """
    return update_readme_section(readme_text, table, LANG_BEGIN, LANG_END)


def main(argv: list[str] | None = None) -> int:
    global VERBOSE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="Log API requests to stderr")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and summarize without writing files")
    parser.add_argument(
        "--repo",
        action="append",
        nargs="+",
        metavar="OWNER/REPO",
        default=[],
        help="Fetch only this repo (repeatable); must be listed in data/repositories.txt",
    )
    args = parser.parse_args(argv)
    VERBOSE = args.verbose
    try:
        repos = parse_repo_list(REPOS_FILE.read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"Invalid entries in {REPOS_FILE}: {exc}", file=sys.stderr)
        return 1

    if not repos:
        print(f"No repos found in {REPOS_FILE}", file=sys.stderr)
        return 1
    requested = [name for group in args.repo for name in group]
    selected: list[str] | None = None
    if requested:
        selected = []
        for name in requested:
            match = next((r for r in repos if r.casefold() == name.casefold()), None)
            if match is None:
                print(
                    f"Error: unknown repo {name!r} - not listed in {REPOS_FILE}",
                    file=sys.stderr,
                )
                return 2
            if match not in selected:
                selected.append(match)
    repos_to_fetch = selected if selected is not None else repos
    token = os.environ.get("GITHUB_TOKEN") or None
    if token is None:
        print("No GITHUB_TOKEN set, using unauthenticated requests (60/hour limit).")

    all_issues: list[dict] = []
    all_prs: list[dict] = []
    failed: list[str] = []
    failure_reasons: dict[str, str] = {}
    meta: dict[str, dict] = {}
    counts: dict[str, int] = {}
    pr_counts: dict[str, int] = {}
    repo_notes: dict[str, list[str]] = {}
    for repo in repos_to_fetch:
        repo_note_list: list[str] = []
        repo_metadata: dict = {}
        issues, language, stars, error = fetch_repo_issues(
            repo,
            token,
            notes_out=repo_note_list,
            metadata_out=repo_metadata,
        )
        if error and not issues:
            print(f"Warning: skipping {repo}: {error}", file=sys.stderr)
            failed.append(repo)
            failure_reasons[repo] = error
            counts[repo] = 0
            pr_counts[repo] = 0
            continue
        if error:
            print(f"Warning: {repo} partially fetched: {error}", file=sys.stderr)
        meta[repo] = {**repo_metadata, "language": language, "stars": stars}
        counts[repo] = len(issues)
        for note in repo_note_list:
            if note == "archived":
                print(f"Warning: {repo} is archived", file=sys.stderr)
            elif note.startswith("renamed to "):
                print(f"Warning: {repo} was {note}", file=sys.stderr)
        if repo_note_list:
            repo_notes[repo] = repo_note_list

        prs, bodies, pr_error = fetch_repo_prs(repo, token)
        if pr_error:
            print(f"Warning: {repo} PRs not fetched: {pr_error}", file=sys.stderr)
            prs = []
            bodies = {}
        manual_links = {}
        if token and issues and prs:
            try:
                manual_links = fetch_manual_pr_links(repo, prs, token)
            except (OSError, ValueError) as exc:
                print(f"Warning: {repo} manual PR links not fetched: {exc}", file=sys.stderr)
        linked = link_prs_to_issues(issues, prs, bodies, manual_links)
        pr_counts[repo] = len(linked)
        all_issues.extend(issues)
        all_prs.extend(linked)
        print(f"{repo}: {len(issues)} open issues, {len(linked)} linked open PRs")
        if token is None:
            time.sleep(1)

    # Single-repo mode: replace only the refreshed repos' entries in the
    # existing data files, keeping every other repo exactly as it was. A
    # refreshed repo whose fetch failed keeps its previous entries.
    payload_failed = failed
    payload_reasons = failure_reasons
    payload_notes = repo_notes
    refreshed_ok: list[str] = []
    if selected is not None and not args.dry_run:
        refreshed_ok = [repo for repo in selected if repo not in failed]
        refreshed_set = set(refreshed_ok)
        old_issues_payload = load_json_payload(ISSUES_FILE)
        old_prs_payload = load_json_payload(PRS_FILE)
        old_issues = old_issues_payload.get("issues", [])
        old_prs = old_prs_payload.get("pull_requests", [])
        merged_issues = [
            issue
            for issue in old_issues
            if isinstance(issue, dict) and issue.get("repo") not in refreshed_set
        ]
        merged_issues.extend(all_issues)
        merged_prs = drop_stale_prs([
            pr
            for pr in old_prs
            if isinstance(pr, dict) and pr.get("repo") not in refreshed_set
        ])
        merged_prs.extend(all_prs)
        all_issues = merged_issues
        all_prs = merged_prs
        payload_failed = [
            repo for repo in old_issues_payload.get("repos_failed", []) if repo not in refreshed_set
        ] + [repo for repo in failed if repo not in old_issues_payload.get("repos_failed", [])]
        payload_reasons = {
            key: value
            for key, value in old_issues_payload.get("repo_failure_reasons", {}).items()
            if key not in refreshed_set
        }
        payload_reasons.update(failure_reasons)
        payload_notes = {
            key: value
            for key, value in old_issues_payload.get("repo_notes", {}).items()
            if key not in refreshed_set
        }
        payload_notes.update(repo_notes)

    all_issues = sort_issues_newest_first(all_issues)
    all_prs = sorted(all_prs, key=lambda p: (p["repo"], p["pr_number"]))
    # Built once here so the README table and the by_language grouping
    # always come from the same rows and can never disagree.
    rows = build_repo_rows(repos, meta, counts, pr_counts)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "labels_tracked": LABELS,
        "repos_tracked": len(repos),
        "repos_failed": payload_failed,
        "repo_failure_reasons": payload_reasons,
        "issue_count": len(all_issues),
        "issues": all_issues,
        "by_language": build_by_language(rows),
        "repo_notes": payload_notes,
    }
    if not args.dry_run:
        ISSUES_FILE.parent.mkdir(parents=True, exist_ok=True)
        ISSUES_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

        pr_payload = {
            "generated_at": payload["generated_at"],
            "repos_tracked": len(repos),
            "pr_count": len(all_prs),
            "pull_requests": all_prs,
        }
        PRS_FILE.write_text(json.dumps(pr_payload, indent=2) + "\n", encoding="utf-8")

        if README_FILE.exists():
            old_text = README_FILE.read_text(encoding="utf-8")
            if selected is not None:
                rows = build_repo_rows(refreshed_ok, meta, counts, pr_counts)
                new_text = update_readme_rows(old_text, rows, repos)
            else:
                table = render_repo_table(rows)
                new_text = update_readme_table(old_text, table, payload["generated_at"])
        table = render_repo_table(rows)
        language_table = render_language_table(build_language_rows(rows))
        if README_FILE.exists():
            old_text = README_FILE.read_text(encoding="utf-8")
            repos_text = update_readme_rows(old_text, rows, repos) if selected is not None else update_readme_table(old_text, table, payload["generated_at"])
            if repos_text == old_text:
                print(
                    "README.md repos markers not found, repos table not updated",
                    file=sys.stderr,
                )
            new_text =repos_text if selected is not None else  update_readme_language_table(repos_text, language_table)
            if selected is None and new_text == repos_text:
                print(
                    "README.md language markers not found, "
                    "language table not updated",
                    file=sys.stderr,
                )
            if new_text != old_text:
                README_FILE.write_text(new_text, encoding="utf-8")
                print("Updated the tables in README.md")

    print(
        f"Fetched {len(all_issues)} issues and {len(all_prs)} linked PRs "
        f"from {len(repos_to_fetch) - len(failed)}/{len(repos_to_fetch)} repos."
    )
    if args.dry_run:
        print("Dry run: no files written.")
    else:
        print(f"Wrote {ISSUES_FILE} and {PRS_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
