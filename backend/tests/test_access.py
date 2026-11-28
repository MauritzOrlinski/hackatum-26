"""Walking time to a health facility on a hand-made road network. No network access."""

import networkx as nx
import pytest

from waterpoint.pipeline import access

LON, LAT, STEP = 33.0, 0.0, 0.009  # about 1 km between neighbouring junctions on the equator


def line_graph(n: int = 6) -> nx.MultiDiGraph:
    """Junctions 0-1-...-5 in a line, 1,000 m apart, walkable both ways."""
    G = nx.MultiDiGraph(crs="epsg:4326")
    for i in range(n):
        G.add_node(i, x=LON + i * STEP, y=LAT)
    for i in range(n - 1):
        G.add_edge(i, i + 1, length=1000.0)
        G.add_edge(i + 1, i, length=1000.0)
    return G


def at(junction: float, north_m: float = 0.0) -> dict:
    """A point at a junction (or between two), optionally some metres north of the road."""
    return {"id": "p", "lat": LAT + north_m / 111_195, "lon": LON + junction * STEP}


def test_shortest_route_adds_the_stretches_off_the_network_at_both_ends():
    # site 500 m north of junction 0, clinic 500 m north of junction 3: 0.5 + 3 + 0.5 km at 5 km/h
    result = access.network_estimates(line_graph(), at(0, 500), [at(3, 500)], n_walks=50, max_steps=400)
    assert result["shortest_min"] == pytest.approx(48, abs=1)


def test_random_walk_arrives_but_takes_longer_than_the_shortest_route():
    result = access.network_estimates(line_graph(), at(0), [at(3)], n_walks=200, max_steps=400)
    assert result["probability"] == 1.0  # on a short line every walk gets there eventually
    assert result["walk_min"] > result["shortest_min"] == pytest.approx(36, abs=1)
    assert result["steps"] >= 3


def test_a_walk_that_is_too_short_does_not_arrive():
    result = access.network_estimates(line_graph(), at(0), [at(5)], n_walks=50, max_steps=3)
    assert result["probability"] == 0.0 and result["walk_min"] is None
    assert result["shortest_min"] == pytest.approx(60, abs=1)  # the route exists all the same


def test_sites_and_facilities_far_from_any_junction_are_left_out():
    far_site = at(0, access.SNAP_M + 500)
    assert access.network_estimates(line_graph(), far_site, [at(3)], n_walks=10, max_steps=10) is None
    far_clinic = at(3, access.SNAP_M + 500)
    result = access.network_estimates(line_graph(), at(0), [far_clinic], n_walks=10, max_steps=10)
    assert result == {"shortest_min": None, "probability": 0.0, "walk_min": None, "steps": None}


def test_site_bbox_is_a_box_of_the_radius_around_the_point():
    west, south, east, north = access.site_bbox(0.0, 33.0, radius_km=11.12)
    assert (north - south) == pytest.approx(0.2, abs=0.001) and (east - west) == pytest.approx(0.2, abs=0.001)
