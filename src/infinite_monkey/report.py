"""Generate the interactive HTML report using Plotly.js."""

from __future__ import annotations

import json
import math
from pathlib import Path


def _kde(values: list[int], eval_log: list[float]) -> list[float]:
    """Gaussian KDE in log₁₀-space.  Returns normalised density."""
    log_vals = [math.log10(v) for v in values if v > 0]
    n = len(log_vals)
    if n < 3:
        return [0.0] * len(eval_log)

    mean = sum(log_vals) / n
    var = sum((v - mean) ** 2 for v in log_vals) / n
    std = math.sqrt(var) if var > 0 else 0.1
    bw = 1.06 * std * (n ** (-1 / 5))
    bw = max(bw, 0.05)

    coeff = 1.0 / (bw * math.sqrt(2 * math.pi))
    pdf: list[float] = []
    for x in eval_log:
        density = 0.0
        for lv in log_vals:
            z = (x - lv) / bw
            density += coeff * math.exp(-0.5 * z * z)
        pdf.append(density / n)

    dx = eval_log[1] - eval_log[0] if len(eval_log) > 1 else 1.0
    area = sum(pdf) * dx
    if area > 0:
        pdf = [p / area for p in pdf]

    return pdf


def _year_color(index: int, total: int, opacity: float = 1.0) -> str:
    denom = max(total - 1, 1)
    hue = 220 - (index / denom * 220)
    return f"hsla({hue:.0f}, 75%, 55%, {opacity})"


def generate_report(
    yearly_data: dict[str, dict[str, int]],
    author: str,
    output: Path,
) -> None:
    """Write the interactive HTML report to *output*."""
    years = sorted(yearly_data.keys())
    if not years:
        output.write_text("<html><body><p>No data.</p></body></html>")
        return

    # Evaluation grid — log₁₀ from 0 (1 LoC) to 4.2 (~15 000 LoC)
    n_pts = 200
    x_log = [i * 4.2 / (n_pts - 1) for i in range(n_pts)]
    x_lin = [10**xl for xl in x_log]

    # KDE + peaks
    pdfs: dict[str, list[float]] = {}
    peaks: dict[str, dict] = {}
    summaries: dict[str, dict] = {}

    for y in years:
        vals = [v for v in yearly_data[y].values() if v > 0]
        pdf = _kde(vals, x_log)
        pdfs[y] = pdf

        n = len(vals)
        if n > 0:
            sorted_vals = sorted(vals)
            summaries[y] = {
                "n": n,
                "total": sum(vals),
                "median": sorted_vals[n // 2],
                "p75": sorted_vals[3 * n // 4],
                "max": sorted_vals[-1],
            }
        else:
            summaries[y] = {"n": 0, "total": 0, "median": 0, "p75": 0, "max": 0}

        if any(p > 0 for p in pdf):
            mi = max(range(len(pdf)), key=lambda i: pdf[i])
            peaks[y] = {"x": x_lin[mi], "y": pdf[mi], "loc": round(x_lin[mi])}
        else:
            peaks[y] = {"x": 0, "y": 0, "loc": 0}

    # --- Build Plotly traces ---
    traces: list[dict] = []
    n_years = len(years)

    for i, y in enumerate(years):
        s = summaries[y]
        ht = (
            f"<b>{y}</b><br>"
            f"Days: {s['n']}<br>"
            f"Total: {s['total']:,}<br>"
            f"Median: {s['median']}<br>"
            f"P75: {s['p75']}<br>"
            f"Max: {s['max']:,}"
        )
        traces.append(
            {
                "x": [round(x, 2) for x in x_lin],
                "y": pdf if y == years[-1] else pdfs[y],  # fix: always use pdfs[y]
                "type": "scatter",
                "mode": "lines",
                "name": y,
                "legendgroup": y,
                "line": {
                    "color": _year_color(i, n_years),
                    "width": 2.5 if i >= n_years - 2 else 1.5,
                },
                "hovertemplate": ht + "<extra></extra>",
                "visible": True if i >= n_years - 5 else "legendonly",
            }
        )

    # Fix the y reference above — always pdfs[y]
    for idx, y in enumerate(years):
        traces[idx]["y"] = pdfs[y]

    # Peak markers
    for i, y in enumerate(years):
        p = peaks[y]
        if p["loc"] == 0:
            continue
        loc_label = f"{p['loc']:,}" if p["loc"] < 1000 else f"{p['loc'] / 1000:.1f}k"
        traces.append(
            {
                "x": [p["x"]],
                "y": [p["y"]],
                "type": "scatter",
                "mode": "markers+text",
                "name": f"{y} peak",
                "legendgroup": y,
                "text": [f"{y}: {loc_label} LoC/day"],
                "textposition": "top center",
                "textfont": {"color": _year_color(i, n_years), "size": 11},
                "marker": {
                    "color": _year_color(i, n_years),
                    "size": 8,
                    "symbol": "diamond",
                },
                "showlegend": False,
                "visible": True if i >= n_years - 5 else "legendonly",
                "hoverinfo": "skip",
            }
        )

    years_json = json.dumps(years)
    traces_json = json.dumps(traces)

    html = f"""\
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>infinite-monkey — {author}</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
       margin: 0; padding: 20px; background: #0d1117; color: #c9d1d9; }}
#chart {{ width: 100%; height: 85vh; }}
h1 {{ text-align: center; font-weight: 300; font-size: 1.5em; margin: 10px 0 5px; }}
.sub {{ text-align: center; color: #8b949e; font-size: 0.9em; margin-bottom: 10px; }}
.ctrls {{ text-align: center; margin: 10px 0; }}
button {{ background: #21262d; color: #c9d1d9; border: 1px solid #30363d;
          padding: 6px 14px; border-radius: 6px; cursor: pointer; margin: 0 4px;
          font-size: 0.85em; }}
button:hover {{ background: #30363d; }}
footer {{ text-align: center; color: #484f58; font-size: 0.8em; margin-top: 12px; }}
</style>
</head>
<body>
<h1>Probability Density of LoC per Day — {author}</h1>
<div class="sub">
  KDE in log-space &middot; Click legend entries to toggle years &middot;
  Progressive colouring: blue (old) → red (recent)
</div>
<div class="ctrls">
  <button onclick="showAll()">Show All</button>
  <button onclick="showRecent()">Recent 5 Years</button>
  <button onclick="hideAll()">Hide All</button>
</div>
<div id="chart"></div>
<footer>Generated by <strong>infinite-monkey</strong></footer>
<script>
const traces = {traces_json};
const years = {years_json};

const layout = {{
  paper_bgcolor: '#0d1117', plot_bgcolor: '#0d1117',
  font: {{ color: '#c9d1d9', family: '-apple-system, sans-serif' }},
  xaxis: {{
    type: 'log',
    title: {{ text: 'Lines of Code / Day' }},
    gridcolor: '#21262d',
    tickvals: [1,2,5,10,20,50,100,200,500,1000,2000,5000,10000],
    ticktext: ['1','2','5','10','20','50','100','200','500','1k','2k','5k','10k'],
    range: [0, 4.2],
  }},
  yaxis: {{ title: {{ text: 'Probability Density' }}, gridcolor: '#21262d' }},
  legend: {{ bgcolor: 'rgba(13,17,23,0.8)', bordercolor: '#30363d', borderwidth: 1,
             font: {{ size: 12 }} }},
  hovermode: 'x unified',
  margin: {{ l: 60, r: 20, t: 20, b: 60 }},
}};

Plotly.newPlot('chart', traces, layout, {{ responsive: true }});

function _vis(fn) {{
  const data = document.getElementById('chart').data;
  Plotly.restyle('chart', 'visible', data.map(t => {{
    const grp = t.legendgroup || '';
    return fn(grp);
  }}));
}}
function showAll()    {{ _vis(() => true); }}
function hideAll()   {{ _vis(() => 'legendonly'); }}
function showRecent() {{ _vis(g => years.indexOf(g) >= years.length - 5 ? true : 'legendonly'); }}
</script>
</body>
</html>"""

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html)
