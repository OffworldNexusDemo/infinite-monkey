"""Discover git repositories and collect per-file commit data."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def discover_repos(
    input_dirs: tuple[str, ...] | list[str],
    max_depth: int = 1,
) -> list[Path]:
    """Find all git repositories under the given directories."""
    repos: list[Path] = []
    seen: set[str] = set()

    for base in input_dirs:
        base_path = Path(base).resolve()
        if not base_path.is_dir():
            continue

        # Check if base itself is a repo
        if (base_path / ".git").is_dir():
            real = str(base_path)
            if real not in seen:
                repos.append(base_path)
                seen.add(real)

        # Walk children up to max_depth
        for depth in range(1, max_depth + 1):
            pattern = "/".join(["*"] * depth) + "/.git"
            for git_dir in base_path.glob(pattern):
                repo = git_dir.parent.resolve()
                real = str(repo)
                if real not in seen:
                    repos.append(repo)
                    seen.add(real)

    return sorted(repos, key=lambda p: p.name.lower())


def collect_repo_records(repo: Path, author: str) -> list[dict]:
    """Extract per-file numstat records for the given author from a repo.

    Returns a list of dicts with keys:
        repo, sha, date, file, added, deleted
    """
    cmd = [
        "git",
        "-C",
        str(repo),
        "log",
        f"--author={author}",
        "--no-merges",
        "--numstat",
        "--format=COMMIT:%H|%as",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except Exception:
        return []

    records: list[dict] = []
    repo_name = repo.name
    current_sha: str | None = None
    current_date: str | None = None

    for line in result.stdout.split("\n"):
        if line.startswith("COMMIT:"):
            parts = line[7:].split("|")
            current_sha = parts[0][:12]
            current_date = parts[1]
        elif line.strip() and current_sha and current_date:
            parts = line.split("\t")
            if len(parts) == 3:
                added_s, deleted_s, fname = parts
                if added_s == "-":
                    continue  # binary file
                try:
                    records.append(
                        {
                            "repo": repo_name,
                            "sha": current_sha,
                            "date": current_date,
                            "file": fname,
                            "added": int(added_s),
                            "deleted": int(deleted_s) if deleted_s != "-" else 0,
                        }
                    )
                except ValueError:
                    continue

    return records
