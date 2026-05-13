"""CLI entry point for infinite-monkey."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import rich_click as click
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from rich.table import Table
from rich.text import Text

from infinite_monkey.collector import discover_repos, collect_repo_records
from infinite_monkey.analyzer import analyze_repo, load_exclusions, save_exclusions
from infinite_monkey.counter import count_loc
from infinite_monkey.report import generate_report

click.rich_click.USE_RICH_MARKUP = True
click.rich_click.SHOW_ARGUMENTS = True
click.rich_click.GROUP_ARGUMENTS_OPTIONS = True
click.rich_click.STYLE_OPTION = "bold cyan"
click.rich_click.STYLE_ARGUMENT = "bold cyan"
click.rich_click.STYLE_SWITCH = "bold green"

console = Console()

DEFAULT_CONFIG_DIR = Path(click.get_app_dir("infinite-monkey"))


def _detect_git_identity() -> str | None:
    """Return the global git user.name, or None."""
    try:
        result = subprocess.run(
            ["git", "config", "--global", "user.name"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        name = result.stdout.strip()
        return name or None
    except Exception:
        return None


@click.command()
@click.option(
    "-i",
    "--input-dir",
    "input_dirs",
    multiple=True,
    required=True,
    type=click.Path(exists=True, file_okay=False, resolve_path=True),
    help="Directory to scan for git repos (can be repeated).",
)
@click.option(
    "-o",
    "--output",
    required=True,
    type=click.Path(dir_okay=False, resolve_path=True),
    help="Path for the HTML report.",
)
@click.option(
    "--author",
    default=None,
    help="Git author name to track.  Defaults to [cyan]git config user.name[/].",
)
@click.option(
    "--model",
    "model_id",
    default="openrouter/anthropic/claude-sonnet-4",
    show_default=True,
    help="LLM model identifier (any model supported by the [cyan]llm[/] library).",
)
@click.option(
    "--config-dir",
    default=None,
    type=click.Path(resolve_path=True),
    help=f"Settings directory.  Default: {DEFAULT_CONFIG_DIR}",
)
@click.option(
    "--reanalyze",
    is_flag=True,
    default=False,
    help="Force the LLM to re-analyze every repo, ignoring cached exclusions.",
)
@click.option(
    "--skip-analysis",
    is_flag=True,
    default=False,
    help="Skip LLM analysis entirely; use only cached / built-in exclusions.",
)
@click.option(
    "--max-depth",
    default=1,
    show_default=True,
    help="How many directory levels deep to look for git repos inside each -i dir.",
)
def main(
    input_dirs: tuple[str, ...],
    output: str,
    author: str | None,
    model_id: str,
    config_dir: str | None,
    reanalyze: bool,
    skip_analysis: bool,
    max_depth: int,
) -> None:
    """Generate a year-by-year LoC/day probability-density report.

    Scans every git repository found under the [bold]-i[/bold] directories,
    uses an LLM to figure out which files are auto-generated or irrelevant,
    and produces an interactive HTML visualisation.
    """
    console.print(
        Panel.fit(
            "[bold]infinite-monkey[/bold]  —  LoC density over time",
            border_style="bright_blue",
        )
    )

    # --- resolve author ---
    if author is None:
        author = _detect_git_identity()
        if author is None:
            console.print(
                "[bold red]Error:[/] Could not detect git identity. "
                "Pass [cyan]--author[/] explicitly."
            )
            sys.exit(1)
    console.print(f"  Author    [bold]{author}[/]")
    if not skip_analysis:
        console.print(f"  Model     [dim]{model_id}[/]")

    # --- resolve config dir ---
    cfg = Path(config_dir) if config_dir else DEFAULT_CONFIG_DIR
    exclusions_dir = cfg / "exclusions"
    exclusions_dir.mkdir(parents=True, exist_ok=True)
    console.print(f"  Config    [dim]{cfg}[/]")
    console.print()

    # --- discover repos ---
    repos = discover_repos(input_dirs, max_depth=max_depth)
    console.print(f"  Found [bold green]{len(repos)}[/] repositories across {len(input_dirs)} input dir(s).")
    if not repos:
        console.print("[yellow]Nothing to do.[/]")
        sys.exit(0)
    console.print()

    # --- collect raw data ---
    all_records: list[dict] = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Collecting commit data", total=len(repos))
        for repo in repos:
            records = collect_repo_records(repo, author)
            if records:
                all_records.extend(records)
            progress.advance(task)

    repos_with_data = len({r["repo"] for r in all_records})
    console.print(
        f"  [bold]{len(all_records):,}[/] file-level records from "
        f"[bold]{repos_with_data}[/] repos with commits."
    )
    console.print()

    # --- per-repo analysis ---
    repo_names_in_data = sorted({r["repo"] for r in all_records})

    if not skip_analysis:
        import llm as llm_lib

        model = llm_lib.get_model(model_id)

        cached_count = 0
        analyzed_count = 0

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Analyzing repos with LLM", total=len(repo_names_in_data))

            for repo_name in repo_names_in_data:
                cached = load_exclusions(exclusions_dir, repo_name)
                if cached is not None and not reanalyze:
                    cached_count += 1
                    progress.advance(task)
                    continue

                progress.update(task, description=f"Analyzing [cyan]{repo_name}[/]")
                repo_records = [r for r in all_records if r["repo"] == repo_name]
                exclusion_rules = analyze_repo(model, repo_name, repo_records)
                save_exclusions(exclusions_dir, repo_name, exclusion_rules)
                analyzed_count += 1
                progress.advance(task)

        console.print(
            f"  [bold]{analyzed_count}[/] repos analyzed, "
            f"[dim]{cached_count} from cache[/]"
        )
        console.print()
    else:
        console.print("  [dim]Skipping LLM analysis (--skip-analysis)[/]")
        console.print()

    # --- count ---
    console.print("  Counting LoC …", end=" ")
    yearly_data = count_loc(all_records, exclusions_dir)
    console.print("[green]done[/]")

    # --- summary table ---
    years = sorted(yearly_data.keys())
    if years:
        table = Table(
            title="Year-by-Year Summary",
            title_style="bold",
            border_style="bright_black",
            show_lines=False,
        )
        table.add_column("Year", style="bold", justify="center")
        table.add_column("Active Days", justify="right")
        table.add_column("Total LoC", justify="right")
        table.add_column("Median", justify="right")
        table.add_column("P75", justify="right")
        table.add_column("Max", justify="right")

        for y in years:
            vals = sorted(v for v in yearly_data[y].values() if v > 0)
            n = len(vals)
            if n == 0:
                continue
            total = sum(vals)
            median = vals[n // 2]
            p75 = vals[3 * n // 4]
            mx = vals[-1]
            table.add_row(
                y,
                str(n),
                f"{total:,}",
                f"{median:,}",
                f"{p75:,}",
                f"{mx:,}",
            )

        console.print()
        console.print(table)
        console.print()

    # --- report ---
    generate_report(yearly_data, author, Path(output))
    console.print(
        f"  Report written to [bold link=file://{output}]{output}[/]"
    )
    console.print()
