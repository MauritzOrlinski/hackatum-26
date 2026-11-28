import networkx as nx
import osmnx as ox
from shapely.geometry import Polygon, MultiPoint
import geopandas as gpd

def calculate_facility_access(G: nx.MultiDiGraph, settlement_nodes: list, facility_nodes: list):
    """Generalized Dijkstra routing for any facility set (hospitals, schools, etc.)."""
    lengths, _ = nx.multi_source_dijkstra(G, sources=facility_nodes, weight="travel_time_sec")

    results = {}
    for s_node in settlement_nodes:
        if s_node in lengths:
            results[s_node] = {
                "travel_time_seconds": lengths[s_node],
                "travel_time_minutes": lengths[s_node] / 60.0
            }
        else:
            results[s_node] = {
                "travel_time_seconds": float('inf'),
                "travel_time_minutes": float('inf')
            }
    return results

def generate_isochrone_polygon(G: nx.MultiDiGraph, center_node: int, max_time_seconds: float) -> gpd.GeoDataFrame:
    """Generate walking isochrone polygon (e.g., 15 or 30 mins) around a facility node."""
    subgraph = nx.ego_graph(G, center_node, radius=max_time_seconds, distance="travel_time_sec")
    node_points = [
        (data['x'], data['y']) for _, data in subgraph.nodes(data=True) if 'x' in data and 'y' in data
    ]
    if not node_points:
        return None

    polygon = MultiPoint(node_points).convex_hull
    return gpd.GeoDataFrame(geometry=[polygon], crs="EPSG:4326")
