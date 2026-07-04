#!/usr/bin/env python3
"""Build an interactive HTML chart of F1 drivers' cumulative points by race.

Data comes from the Ergast-compatible Jolpica F1 API
(https://api.jolpi.ca/ergast/). For each round of a season we read the
*driver standings after that round*, which are cumulative and already include
sprint points, so the resulting lines show exactly how the championship
progressed race by race.

Usage:
    python f1_points_graph.py                     # current-ish season, live data
    python f1_points_graph.py --season 2023
    python f1_points_graph.py --top 10            # only the top 10 finishers
    python f1_points_graph.py --offline           # use bundled sample data
    python f1_points_graph.py --output mychart.html

No network? Pass --offline to render the bundled illustrative sample instead.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import plotly.graph_objects as go

try:
    import requests
except ImportError:  # pragma: no cover - requests is a declared dependency
    requests = None

API_BASE = "https://api.jolpi.ca/ergast/f1"
HERE = Path(__file__).resolve().parent
SAMPLE_PATH = HERE / "sample_data.json"

# Official-ish team colours. Ergast constructorId -> hex. Teammates share a
# colour and are told apart by line dash + the driver label at the line end.
TEAM_COLORS = {
    "red_bull": "#3671C6",
    "ferrari": "#E8002D",
    "mercedes": "#00D2BE",
    "mclaren": "#FF8000",
    "aston_martin": "#229971",
    "alpine": "#0093CC",
    "williams": "#64C4FF",
    "rb": "#6692FF",
    "alphatauri": "#6692FF",
    "sauber": "#52E252",
    "alfa": "#900000",
    "haas": "#B6BABD",
}
# Fallback palette for any constructor we don't have a brand colour for.
FALLBACK_COLORS = [
    "#8EC7D2", "#C7A3E0", "#E0B584", "#9ED1A8", "#E09AB5", "#B9BDC4",
]


def fetch_json(url: str, retries: int = 4) -> dict:
    """GET a URL with polite retry/backoff; return parsed JSON."""
    if requests is None:
        raise RuntimeError("The 'requests' package is required for live data.")
    delay = 2.0
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=30, headers={"User-Agent": "f1-points-graph"})
            resp.raise_for_status()
            return resp.json()
        except Exception as err:  # network hiccup / rate limit
            last_err = err
            if attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def resolve_season(season: str) -> str:
    """Turn 'current' / 'latest' into a concrete year the API has data for."""
    if season not in ("current", "latest", None):
        return str(season)
    data = fetch_json(f"{API_BASE}/current/driverStandings.json")
    lists = data["MRData"]["StandingsTable"]["StandingsLists"]
    if lists:
        return lists[0]["season"]
    # No results yet this year -> fall back to the previous season.
    return str(int(data["MRData"]["StandingsTable"].get("season", "2024")) - 1)


def fetch_season(season: str) -> dict:
    """Fetch the whole season into our intermediate structure.

    Returns:
        {
          "season": "2024",
          "sample": False,
          "rounds":  [{"round": 1, "raceName": "Bahrain Grand Prix"}, ...],
          "drivers": {driverId: {"name","code","constructorId","points":[...]}}
        }
    """
    season = resolve_season(season)

    schedule = fetch_json(f"{API_BASE}/{season}.json")
    races = schedule["MRData"]["RaceTable"]["Races"]
    if not races:
        raise RuntimeError(f"No schedule found for season {season}.")

    rounds: list[dict] = []
    drivers: dict[str, dict] = {}
    completed = 0

    for race in races:
        rnd = int(race["round"])
        url = f"{API_BASE}/{season}/{rnd}/driverStandings.json"
        data = fetch_json(url)
        lists = data["MRData"]["StandingsTable"]["StandingsLists"]
        if not lists:
            # This round hasn't happened yet; stop here.
            break
        completed += 1
        rounds.append({"round": rnd, "raceName": race["raceName"]})

        standings = lists[0]["DriverStandings"]
        seen = set()
        for entry in standings:
            drv = entry["Driver"]
            did = drv["driverId"]
            seen.add(did)
            constructor_id = entry["Constructors"][-1]["constructorId"]
            rec = drivers.setdefault(
                did,
                {
                    "name": drv.get("familyName", did),
                    "code": drv.get("code", did[:3].upper()),
                    "constructorId": constructor_id,
                    "points": [],
                },
            )
            rec["constructorId"] = constructor_id  # keep latest team
            # Back-fill any missed rounds (e.g. driver debuted mid-season).
            while len(rec["points"]) < completed - 1:
                rec["points"].append(None)
            rec["points"].append(float(entry["points"]))

        # Drivers absent from this round carry their previous total forward.
        for did, rec in drivers.items():
            if did not in seen:
                last = next((p for p in reversed(rec["points"]) if p is not None), 0.0)
                while len(rec["points"]) < completed:
                    rec["points"].append(last)

        print(f"  round {rnd:>2}: {race['raceName']}", file=sys.stderr)
        time.sleep(0.3)  # be gentle with the public API

    if not rounds:
        raise RuntimeError(f"Season {season} has no completed races yet.")

    return {"season": season, "sample": False, "rounds": rounds, "drivers": drivers}


def load_sample() -> dict:
    with open(SAMPLE_PATH) as fh:
        data = json.load(fh)
    data["sample"] = True
    return data


def build_figure(data: dict, top: int | None) -> go.Figure:
    rounds = data["rounds"]
    x_labels = [r["raceName"] for r in rounds]
    x_short = [r["raceName"].replace(" Grand Prix", "").strip() for r in rounds]

    def final_points(rec: dict) -> float:
        pts = [p for p in rec["points"] if p is not None]
        return pts[-1] if pts else 0.0

    drivers = sorted(data["drivers"].items(), key=lambda kv: final_points(kv[1]), reverse=True)
    if top:
        drivers = drivers[:top]

    # Two drivers per team get the same colour; distinguish with dash pattern.
    seen_team: dict[str, int] = {}
    fallback_idx = 0
    fig = go.Figure()

    for did, rec in drivers:
        cid = rec["constructorId"]
        if cid in TEAM_COLORS:
            color = TEAM_COLORS[cid]
        else:
            color = FALLBACK_COLORS[fallback_idx % len(FALLBACK_COLORS)]
            fallback_idx += 1
        n = seen_team.get(cid, 0)
        seen_team[cid] = n + 1
        dash = "solid" if n == 0 else "dot"

        y = rec["points"][: len(rounds)]
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y,
                mode="lines+markers",
                name=f"{rec['code']} · {final_points(rec):g}",
                line=dict(color=color, width=2.5, dash=dash),
                marker=dict(size=6, color=color),
                connectgaps=True,
                hovertemplate=(
                    f"<b>{rec['name']}</b> ({rec['code']})<br>"
                    "%{x}<br>Points: %{y:g}<extra></extra>"
                ),
            )
        )

    title = f"F1 {data['season']} — Drivers' Championship Points by Race"
    subtitle = "Cumulative points after each round"
    if data.get("sample"):
        subtitle = "⚠ ILLUSTRATIVE SAMPLE DATA — not official results (run without --offline for live data)"

    fig.update_layout(
        template="plotly_dark",
        title=dict(
            text=f"{title}<br><span style='font-size:13px;color:#9aa0a6'>{subtitle}</span>",
            x=0.02,
            xanchor="left",
        ),
        xaxis=dict(title="", tickangle=-40, showgrid=False),
        yaxis=dict(title="Cumulative points", gridcolor="rgba(255,255,255,0.08)", zeroline=False),
        hovermode="x unified",
        legend=dict(title="Driver · pts", bgcolor="rgba(0,0,0,0)"),
        plot_bgcolor="#15151E",
        paper_bgcolor="#15151E",
        font=dict(color="#E8E8E8", family="Inter, Arial, sans-serif"),
        margin=dict(l=70, r=40, t=90, b=90),
        height=720,
    )
    return fig


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--season", default="current", help="Season year, e.g. 2024 (default: current).")
    parser.add_argument("--top", type=int, default=None, help="Only show the top N drivers by final points.")
    parser.add_argument("--offline", action="store_true", help="Use the bundled sample data instead of the API.")
    parser.add_argument("--output", default=None, help="Output HTML path (default: f1_points_<season>.html).")
    args = parser.parse_args()

    if args.offline:
        print("Loading bundled sample data…", file=sys.stderr)
        data = load_sample()
    else:
        print(f"Fetching {args.season} season from Jolpica F1 API…", file=sys.stderr)
        try:
            data = fetch_season(args.season)
        except Exception as err:
            print(f"\nCould not fetch live data: {err}", file=sys.stderr)
            print("Falling back to bundled sample data. Re-run with a network "
                  "connection for real results.\n", file=sys.stderr)
            data = load_sample()

    fig = build_figure(data, args.top)

    output = args.output or f"f1_points_{data['season']}.html"
    fig.write_html(output, include_plotlyjs=True, full_html=True)
    print(f"\nWrote {output}  ({len(data['rounds'])} rounds, "
          f"{len(data['drivers'])} drivers)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
