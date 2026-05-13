"""Apply exclusion rules and count LoC per day, grouped by year."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path

from infinite_monkey.analyzer import (
    BUILTIN_EXTENSIONS,
    BUILTIN_FILENAMES,
    BUILTIN_PATH_PATTERNS,
    load_exclusions,
)


def _build_exclusion_fn(
    exclusions_dir: Path,
) -> "callable":
    """Return a function ``(repo_name, filename, sha) -> bool``."""
    # Pre-load all cached exclusion files
    repo_rules: dict[str, dict] = {}
    if exclusions_dir.is_dir():
        for path in exclusions_dir.glob("*.json"):
            repo_name = path.stem
            try:
                repo_rules[repo_name] = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                pass

    # Pre-compute set of repos to skip entirely (duplicates)
    skip_repos = {name for name, rules in repo_rules.items() if rules.get("skip_repo")}

    def is_excluded(repo: str, filename: str, sha: str) -> bool:
        if repo in skip_repos:
            return True

        # --- built-in rules (always apply) ---
        _, ext = os.path.splitext(filename)
        if ext.lower() in BUILTIN_EXTENSIONS:
            return True

        basename = os.path.basename(filename)
        if basename in BUILTIN_FILENAMES:
            return True

        for pat in BUILTIN_PATH_PATTERNS:
            if pat in filename:
                return True

        # --- per-repo LLM rules ---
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


def count_loc(
    records: list[dict],
    exclusions_dir: Path,
) -> dict[str, dict[str, int]]:
    """Apply exclusions and return ``{year: {date: loc}}``."""
    is_excluded = _build_exclusion_fn(exclusions_dir)

    daily: dict[str, int] = defaultdict(int)

    for r in records:
        if is_excluded(r["repo"], r["file"], r["sha"]):
            continue
        daily[r["date"]] += r["added"]

    yearly: dict[str, dict[str, int]] = defaultdict(dict)
    for date, loc in daily.items():
        year = date[:4]
        yearly[year][date] = loc

    return dict(yearly)
