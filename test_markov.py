"""Tests for the random-walk library accessibility layer. None of them touch the network."""

import ast
import json
import socket
from pathlib import Path

import duckdb
import networkx as nx
import osmnx
import pytest

from waterpoint.pipeline import markov

BASE_LON, BASE_LAT, STEP = 36.80, -1.30, 0.01  # about 1.1 km between neighbouring nodes
BBOX = (36.7, -1.4, 36.9, -1.2)


def line_graph(n: int = 5) -> nx.MultiDiGraph:
    """Hand-built line 0-1-2-3-4 with two-way edges and osmnx-style x/y attributes."""
    G = nx.MultiDiGraph(crs="epsg:4326")
    for i in range(n):
        G.add_node(i, x=BASE_LON + i * STEP, y=BASE_LAT)
    for i in range(n - 1):
        G.add_edge(i, i + 1)
        G.add_edge(i + 1, i)
    return G


def at(node: int, ident: str) -> dict:
    return {"id": ident, "lat": BASE_LAT, "lon": BASE_LON + node * STEP}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any attempt to download a graph or open a socket fails the test."""

    def boom(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(osmnx, "graph_from_bbox", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)


def test_random_walk_hand_built_graph():
    G = line_graph()
    settlements = [at(0, "s0")]
    libraries = [at(4, "lib4")]

    short = markov.random_walk_accessibility(G, settlements, libraries, n_walks=400, max_steps=2)
    long = markov.random_walk_accessibility(G, settlements, libraries, n_walks=400, max_steps=10)

    assert list(long.columns) == ["settlement_id", "walk_probability", "mean_steps_to_library", "n_reached", "n_walks"]
    p_short = float(short.loc[0, "walk_probability"])
    p_long = float(long.loc[0, "walk_probability"])
    assert 0 < p_long <= 1
    assert p_long > p_short  # two steps cannot reach a library four edges away
    assert long.loc[0, "n_walks"] == 400
    assert long.loc[0, "mean_steps_to_library"] >= 4


def test_simulate_placement_delta_is_non_negative():
    G = line_graph()
    settlements = [at(0, "s0"), at(1, "s1")]
    existing = [at(4, "lib4")]
    candidates = [
        at(1, "c1"),
        at(2, "c2"),
        at(3, "c3"),
        {"id": "far", "lat": BASE_LAT + 1.0, "lon": BASE_LON},  # nowhere near a road
    ]
    kwargs = dict(n_walks=300, max_steps=6)

    ranked = markov.simulate_library_placement(G, settlements, existing, candidates, threshold=0.3, **kwargs)

    assert list(ranked.columns) == [
        "candidate_id",
        "delta_settlements_above_threshold",
        "new_fraction_above_threshold",
        "rank",
    ]
    assert (ranked["delta_settlements_above_threshold"] >= 0).all()
    assert ranked["rank"].tolist() == list(range(1, len(candidates) + 1))
    assert ranked["delta_settlements_above_threshold"].is_monotonic_decreasing
    assert ranked.loc[ranked["candidate_id"] == "far", "delta_settlements_above_threshold"].item() == 0
    assert ranked.loc[0, "delta_settlements_above_threshold"] > 0

    # The simulation must agree with simply re-running the walks with the candidate added.
    baseline = markov.random_walk_accessibility(G, settlements, existing, **kwargs)
    for cand in candidates:
        with_cand = markov.random_walk_accessibility(G, settlements, existing + [cand], **kwargs)
        newly = int(((with_cand["walk_probability"] >= 0.3) & (baseline["walk_probability"] < 0.3)).sum())
        got = ranked.loc[ranked["candidate_id"] == cand["id"], "delta_settlements_above_threshold"].item()
        assert got == newly
        assert (with_cand["walk_probability"] >= baseline["walk_probability"]).all()


def test_no_network_calls(tmp_path):
    G = line_graph()
    # Everything below runs while graph_from_bbox and sockets are blocked by the autouse fixture.
    df = markov.random_walk_accessibility(G, [at(0, "s0")], [at(4, "lib")], n_walks=50, max_steps=10)
    assert len(df) == 1

    path = markov.graph_cache_path(BBOX, "XX", tmp_path)
    osmnx.save_graphml(G, path)  # a pre-baked cache file
    loaded = markov.build_road_graph(BBOX, "XX", cache_dir=tmp_path)
    assert loaded.number_of_nodes() == G.number_of_nodes()

    other = (36.0, -2.0, 36.5, -1.5)
    with pytest.raises(FileNotFoundError) as err:
        markov.build_road_graph(other, "XX", cache_dir=tmp_path)
    assert str(markov.graph_cache_path(other, "XX", tmp_path)) in str(err.value)


def test_persist_skips_unknown_aois():
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE aoi (id VARCHAR PRIMARY KEY, name VARCHAR, kind VARCHAR)")
    conn.execute(
        """
        CREATE TABLE indicator_value (
            aoi_id VARCHAR, indicator VARCHAR, period_start DATE, period_end DATE,
            value DOUBLE, quality DOUBLE, source VARCHAR, meta VARCHAR, computed_at TIMESTAMP,
            PRIMARY KEY (aoi_id, indicator, period_start))
        """
    )
    conn.execute("INSERT INTO aoi VALUES ('known-site', 'Known', 'site')")

    import pandas as pd
    from datetime import date

    df = pd.DataFrame(
        {
            "settlement_id": ["known-site", "ghost-site"],
            "walk_probability": [0.4, 0.9],
            "mean_steps_to_library": [12.5, float("nan")],
            "n_reached": [200, 450],
            "n_walks": [500, 500],
        }
    )

    result = markov.persist_random_walk_indicator(conn, df, max_steps=200, snapshot_date=date(2026, 11, 28))
    assert result == {"written": 1, "skipped": 1}

    rows = conn.execute("SELECT aoi_id, indicator, period_start, period_end, value, meta FROM indicator_value").fetchall()
    assert len(rows) == 1
    aoi_id, indicator, start, end, value, meta = rows[0]
    assert (aoi_id, indicator, value) == ("known-site", "library_walk_probability", 0.4)
    assert (str(start), str(end)) == ("2026-11-28", "2026-11-29")
    meta = json.loads(meta)
    assert meta["method"] == "random_walk"
    assert meta["caveat"] == "approximation, not routing"
    assert (meta["n_walks"], meta["max_steps"], meta["graph_snapshot"]) == (500, 200, "2026-11-28")

    # Running again updates the same row instead of adding a second one.
    again = markov.persist_random_walk_indicator(conn, df, max_steps=200, snapshot_date=date(2026, 11, 28))
    assert again == {"written": 1, "skipped": 1}
    assert conn.execute("SELECT count(*) FROM indicator_value").fetchone()[0] == 1


def test_markov_module_wording_and_docstrings():
    source = Path(markov.__file__).read_text(encoding="utf-8")
    banned = ("pre" "dict", "time " "travel", "fore" "cast", "accessibility" "_state")
    for word in banned:
        assert word not in source.lower(), word

    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(node)
            assert doc, f"{node.name} has no docstring"
            first = doc.strip().splitlines()[0].strip()
            assert first.endswith("."), f"{node.name}: first docstring line should be one sentence"
