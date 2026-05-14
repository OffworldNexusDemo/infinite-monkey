"""Apply exclusion rules and count LoC per day, grouped by year."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Callable

from rich.console import Console

from infinite_monkey.analyzer import (
    BUILTIN_EXTENSIONS,
    BUILTIN_FILENAMES,
    BUILTIN_PATH_PATTERNS,
)


def _build_exclusion_fn(
    exclusions_dir: Path,
) -> Callable[[str, str, str], bool]:
    """Return a function ``(repo_name, filename, sha) -> bool``."""
    repo_rules: dict[str, dict] = {}
    if exclusions_dir.is_dir():
        for path in exclusions_dir.glob("*.json"):
            repo_name = path.stem
            try:
                repo_rules[repo_name] = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                pass

    skip_repos = {
        name for name, rules in repo_rules.items() if rules.get("skip_repo")
    }

    def is_excluded(repo: str, filename: str, sha: str) -> bool:
        if repo in skip_repos:
            return True

        _, ext = os.path.splitext(filename)
        if ext.lower() in BUILTIN_EXTENSIONS:
            return True

        basename = os.path.basename(filename)
        if basename in BUILTIN_FILENAMES:
            return True

        for pat in BUILTIN_PATH_PATTERNS:
            if pat in filename:
                return True

        rules = repo_rules.get(repo)
        if rules:
            for pat in rules.get("path_patterns", []):
                if pat in filename:
                    return True
            for ext_rule in rules.get("extensions", []):
                if ext.lower() == ext_rule.lower():
                    return True
            for fn_rule in rules.get("filenames", []):
                if basename == fn_rule:
                    return True
            for sha_prefix in rules.get("commit_shas", []):
                if sha.startswith(sha_prefix):
                    return True

        return False

    return is_excluded


def detect_duplicate_repos(
    records: list[dict],
    console: Console | None = None,
) -> set[str]:
    """Detect duplicate/forked repos and return the set of repo names to skip.

    Three detection strategies:

    1. **SHA-overlap**: if two repos share a large number of identical
       ``(sha, file)`` pairs, the smaller one is a fork/backup of the larger
       and gets dropped.

    2. **Superset-import**: a repo whose first commit adds a huge number of
       files that also exist in another repo (different SHAs) is a monorepo
       import.

    3. **Nested-subset**: a standalone repo whose files also appear inside
       another repo under a subdirectory prefix (e.g. ``gescomi2/foo.py``
       exists as ``activeseed/gescomi2/foo.py``).  The smaller standalone
       repo gets dropped.
    """
    skip: set[str] = set()

    # --- Strategy 1: SHA-overlap ---
    sha_file_repos: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in records:
        sha_file_repos[(r["sha"], r["file"])].add(r["repo"])

    repo_overlap: dict[tuple[str, str], int] = defaultdict(int)
    for (_sha, _f), repos in sha_file_repos.items():
        if len(repos) > 1:
            repos_sorted = sorted(repos)
            for i, r1 in enumerate(repos_sorted):
                for r2 in repos_sorted[i + 1 :]:
                    repo_overlap[(r1, r2)] += 1

    # Total records per repo (to decide which is the "main" one)
    repo_size: dict[str, int] = defaultdict(int)
    for r in records:
        repo_size[r["repo"]] += r["added"]

    for (r1, r2), shared in repo_overlap.items():
        if shared > 100:
            victim = r1 if repo_size[r1] <= repo_size[r2] else r2
            skip.add(victim)
            if console:
                console.print(
                    f"    [dim]Duplicate:[/] [yellow]{victim}[/] "
                    f"shares {shared:,} records with "
                    f"[green]{r1 if victim == r2 else r2}[/]"
                )

    # --- Shared data structures for strategies 2 & 3 ---
    repo_records: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        repo_records[r["repo"]].append(r)

    repo_files: dict[str, set[str]] = {}
    for repo, recs in repo_records.items():
        repo_files[repo] = {r["file"] for r in recs}

    # --- Strategy 2: Superset-import ---
    for repo, recs in repo_records.items():
        if repo in skip:
            continue

        commits: dict[str, dict] = {}
        for r in recs:
            sha = r["sha"]
            if sha not in commits:
                commits[sha] = {"files": set(), "added": 0, "deleted": 0}
            commits[sha]["files"].add(r["file"])
            commits[sha]["added"] += r["added"]
            commits[sha]["deleted"] += r["deleted"]

        total_added = sum(c["added"] for c in commits.values())
        if total_added == 0:
            continue

        for sha, c in commits.items():
            n_files = len(c["files"])
            if (
                n_files >= 50
                and c["added"] > 5000
                and c["deleted"] < c["added"] * 0.1
                and c["added"] > total_added * 0.3
            ):
                for other_repo, other_files in repo_files.items():
                    if other_repo == repo or other_repo in skip:
                        continue
                    overlap = c["files"] & other_files
                    if len(overlap) > n_files * 0.5:
                        skip.add(repo)
                        if console:
                            console.print(
                                f"    [dim]Superset:[/] [yellow]{repo}[/] "
                                f"commit {sha[:8]} imports {n_files} files, "
                                f"{len(overlap)} overlap with "
                                f"[green]{other_repo}[/]"
                            )
                        break
            if repo in skip:
                break

    # --- Strategy 3: Nested-subset ---
    # For each small repo, check if a larger repo contains its files under
    # a ``<reponame>/`` prefix.
    repos_by_size = sorted(repo_files.keys(), key=lambda r: len(repo_files[r]))

    for small_repo in repos_by_size:
        if small_repo in skip:
            continue
        small_files = repo_files[small_repo]
        if len(small_files) < 5:
            continue  # too small to judge

        for large_repo in repos_by_size:
            if large_repo == small_repo or large_repo in skip:
                continue
            if len(repo_files[large_repo]) <= len(small_files):
                continue

            large_files = repo_files[large_repo]
            # Check if large repo has files like "<small_repo>/<file>"
            prefixed = {
                f"{small_repo}/{f}" for f in small_files
            }
            overlap = prefixed & large_files
            if len(overlap) > len(small_files) * 0.5:
                skip.add(small_repo)
                if console:
                    console.print(
                        f"    [dim]Nested:[/]  [yellow]{small_repo}[/] "
                        f"({len(small_files)} files) is a subdirectory of "
                        f"[green]{large_repo}[/] "
                        f"({len(overlap)}/{len(small_files)} match)"
                    )
                break

    return skip


def count_loc(
    records: list[dict],
    exclusions_dir: Path,
    console: Console | None = None,
) -> dict[str, dict[str, int]]:
    """Apply exclusions, deduplicate repos, and return ``{year: {date: loc}}``."""
    # Step 1: detect duplicates
    skip_repos = detect_duplicate_repos(records, console=console)

    # Step 2: SHA-level dedup for remaining minor overlaps.
    # If the same (sha, file) appears in multiple repos, count only once.
    seen_sha_file: set[tuple[str, str]] = set()

    is_excluded = _build_exclusion_fn(exclusions_dir)

    daily: dict[str, int] = defaultdict(int)

    for r in records:
        repo = r["repo"]
        if repo in skip_repos:
            continue
        if is_excluded(repo, r["file"], r["sha"]):
            continue

        key = (r["sha"], r["file"])
        if key in seen_sha_file:
            continue
        seen_sha_file.add(key)

        daily[r["date"]] += r["added"]

    yearly: dict[str, dict[str, int]] = defaultdict(dict)
    for date, loc in daily.items():
        year = date[:4]
        yearly[year][date] = loc

    return dict(yearly)
