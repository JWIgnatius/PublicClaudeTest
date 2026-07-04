# F1 Points Graph

Generates an interactive, self-contained **HTML** chart showing every driver's
**cumulative championship points after each race** — so you can see how the
season progressed.

Data comes from the free [Jolpica F1 API](https://api.jolpi.ca/ergast/) (the
Ergast successor). The chart uses each team's colour, tells the two teammates
apart with solid vs. dotted lines, ranks the legend by final points, and has
hover tooltips + zoom (it's a Plotly chart).

![preview](preview.png)

## Setup

The project ships with its own virtual environment recipe:

```bash
cd f1-points-graph
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

```bash
python f1_points_graph.py                  # latest season with data
python f1_points_graph.py --season 2023    # a specific season
python f1_points_graph.py --top 10         # only the top 10 drivers
python f1_points_graph.py --output foo.html
python f1_points_graph.py --offline        # bundled sample data, no network
```

Open the generated `f1_points_<season>.html` in any browser. The file is fully
self-contained (Plotly is embedded), so it works offline and is easy to share.

## Notes

- Per-round **driver standings** are cumulative and already include sprint
  points, so the lines reflect the true championship progression.
- If the network is unavailable the script prints a warning and falls back to
  the bundled `sample_data.json` (clearly labelled as illustrative — not real
  results).
- `--season current` resolves to whatever the latest season with results is.
