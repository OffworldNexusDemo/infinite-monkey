# infinite-monkey

> If you put a monkey in front of a keyboard for long enough, it will
> eventually write Shakespeare. This tool measures how fast your monkey types.

`infinite-monkey` scans your local git repositories, uses an LLM to figure out
which files are auto-generated, vendored, or otherwise not hand-written code,
and produces an interactive HTML report showing the **probability density of
lines of code per day**, year by year.

The result is a single self-contained HTML file with overlaid KDE curves — one
per year — so you can see how your coding intensity has evolved over time.

## What it does

1. **Discovers** all git repositories under the directories you point it at.
2. **Collects** per-file, per-commit addition counts for the target author.
3. **Analyses** each repository with an LLM to identify auto-generated code,
   vendored libraries, data dumps, mass-reformat commits, and initial imports.
4. **Caches** the exclusion rules so subsequent runs are instant.
5. **Counts** hand-written lines of code per day, after filtering.
6. **Renders** an interactive Plotly.js report with Gaussian KDE in log-space,
   peak markers, and year-over-year progressive colouring.

## Quick start

```bash
# Clone and install (requires Python >= 3.11 and uv)
git clone https://github.com/your-user/infinite-monkey.git
cd infinite-monkey
uv sync

# Set your OpenRouter API key
export OPENROUTER_KEY="sk-or-v1-..."

# Generate a report
uv run infinite-monkey -i ~/dev -o report.html
```

Open `report.html` in a browser.

## Installation

The only prerequisite is [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/your-user/infinite-monkey.git
cd infinite-monkey
uv sync
```

## Usage

```
infinite-monkey -i DIRECTORY [-i DIRECTORY ...] -o FILE [OPTIONS]
```

| Flag | Description |
|------|-------------|
| `-i`, `--input-dir` | Directory to scan for repos. Repeatable. |
| `-o`, `--output` | Path for the HTML report. |
| `--author` | Git author name. Defaults to `git config user.name`. |
| `--model` | LLM model identifier. Default: `openrouter/anthropic/claude-sonnet-4`. |
| `--config-dir` | Where to store cached exclusion rules. Default: `~/.config/infinite-monkey`. |
| `--reanalyze` | Re-run LLM analysis for every repo, ignoring cache. |
| `--skip-analysis` | Skip LLM entirely; use only cached and built-in rules. |
| `--max-depth` | How deep to recurse looking for repos. Default: 1. |

### Examples

```bash
# Multiple input directories
uv run infinite-monkey -i ~/dev -i ~/work -o report.html

# Use a cheaper model
uv run infinite-monkey -i ~/dev -o report.html \
    --model openrouter/google/gemini-2.5-flash

# Re-run analysis after changing code in a repo
uv run infinite-monkey -i ~/dev -o report.html --reanalyze

# Fast re-render without any LLM calls
uv run infinite-monkey -i ~/dev -o report.html --skip-analysis
```

## Setting up an LLM provider

`infinite-monkey` uses [llm](https://llm.datasette.io/) as its model
abstraction layer. Any provider with an `llm` plugin works.

### OpenRouter (recommended)

OpenRouter gives you access to hundreds of models through a single API key.

1. Create an account at [openrouter.ai](https://openrouter.ai/).
2. Generate an API key at [openrouter.ai/keys](https://openrouter.ai/keys).
3. Export it:

```bash
export OPENROUTER_KEY="sk-or-v1-..."
```

Or store it permanently:

```bash
uv run llm keys set openrouter
# paste your key when prompted
```

### Anthropic direct

```bash
pip install llm-anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
uv run infinite-monkey -i ~/dev -o report.html --model claude-sonnet-4
```

### Any other provider

Install the corresponding [llm plugin](https://llm.datasette.io/en/stable/plugins/directory.html),
set the API key, and pass the model identifier with `--model`.

## What gets excluded

Built-in rules (always applied, no LLM needed):

- **Django migrations**, lock files, binary assets, images, fonts, archives
- `node_modules/`, `vendor/`, `dist/`, `build/`, `target/`
- WordPress internals (`wp-admin/`, `wp-includes/`, `wp-content/plugins/`)
- IDE configuration (`.idea/`, `.vscode/`)
- Minified bundles (`.min.js`, `.min.css`)

The LLM adds repo-specific rules on top, such as:

- "Exclude `front/src/lib/client/` — auto-generated OpenAPI client"
- "Exclude commit `174aa89f` — monorepo import of existing codebase"
- "Exclude `playbook/group_vars/` — Ansible vault encrypted blobs"

All rules are stored as JSON in `~/.config/infinite-monkey/exclusions/` and can
be hand-edited if the LLM got something wrong.

## How the chart works

Each year is represented as a **probability density function** (PDF) estimated
with a Gaussian kernel in log-space. The X-axis is logarithmic (1–15,000
LoC/day) and the Y-axis is normalised, so curves are directly comparable
regardless of how many active days each year had.

- Colours progress from **blue** (oldest year) to **red** (most recent).
- A **diamond marker** on each curve shows the peak (mode) — your most typical
  daily output for that year.
- Click legend entries to toggle individual years on and off.

## License

MIT
