import os
import requests
import geopandas as gpd
from shapely.geometry import Point
import duckdb

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

def fetch_ngo_schools_osm(place_name: str = "Uganda") -> gpd.GeoDataFrame:
    """Fetch schools from OpenStreetMap for a given region."""
    query = f"""
    [out:json][timeout:25];
    area[name="{place_name}"]->.searchArea;
    (
      node["amenity"="school"](area.searchArea);
      way["amenity"="school"](area.searchArea);
      relation["amenity"="school"](area.searchArea);
    );
    out body;
    >;
    out skel qt;
    """
    response = requests.post(OVERPASS_URL, data={"data": query})
    response.raise_for_status()
    data = response.json()

    elements = data.get("elements", [])
    schools = []
    nodes = {el["id"]: (el["lon"], el["lat"]) for el in elements if el["type"] == "node" and "lat" in el and "lon" in el}

    for el in elements:
        el_id = el.get("id")
        tags = el.get("tags", {})
        name = tags.get("name", "Unnamed School")
        amenity = tags.get("amenity", "school")

        lat, lon = None, None
        if el["type"] == "node":
            lat, lon = el.get("lat"), el.get("lon")
        elif el["type"] == "way" and "nodes" in el and el["nodes"]:
            first_node_id = el["nodes"][0]
            if first_node_id in nodes:
                lon, lat = nodes[first_node_id]

        if lat is not None and lon is not None:
            schools.append({
                "facility_id": f"osm_school_{el_id}",
                "ngo_id": tags.get("operator", "unaffiliated"),
                "name": name,
                "facility_type": amenity,
                "latitude": lat,
                "longitude": lon,
                "source": "OpenStreetMap",
                "geometry": Point(lon, lat)
            })

    if not schools:
        return gpd.GeoDataFrame(columns=["facility_id", "ngo_id", "name", "facility_type", "latitude", "longitude", "source", "geometry"], crs="EPSG:4326")

    return gpd.GeoDataFrame(schools, crs="EPSG:4326")
