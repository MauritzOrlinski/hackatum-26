def get_sector_metrics(ngo_id: str, sector: str):
    if sector == "education":
        # Pull school accessibility & student reach metrics instead of water/health
        return fetch_school_accessibility_metrics(ngo_id)
    return fetch_healthcare_accessibility_metrics(ngo_id)
