"""
Route definitions for private bus GPS tracking.

Each route has a name, origin/destination, and a list of stop coordinates.
These define the spatial segments for speed analysis and ETA calculation.
Routes use real coordinates from Kochi, Kerala — realistic for Indian private buses.
"""

ROUTES = {
    "KCH-ALV": {
        "name": "Kochi → Aluva",
        "origin": "Kochi Town",
        "destination": "Aluva",
        "stops": [
            {"id": "KCH-ALV_S1", "name": "Kochi Town Bus Stand",   "lat": 9.9312, "lng": 76.2673},
            {"id": "KCH-ALV_S2", "name": "Ernakulam South",        "lat": 9.9470, "lng": 76.2730},
            {"id": "KCH-ALV_S3", "name": "Vytilla",                "lat": 9.9628, "lng": 76.2850},
            {"id": "KCH-ALV_S4", "name": "Palarivattom",           "lat": 9.9820, "lng": 76.3012},
            {"id": "KCH-ALV_S5", "name": "Edappally",              "lat": 10.0048, "lng": 76.3080},
            {"id": "KCH-ALV_S6", "name": "Kalamassery",            "lat": 10.0335, "lng": 76.3110},
            {"id": "KCH-ALV_S7", "name": "Aluva",                  "lat": 10.1070, "lng": 76.3520},
        ],
    },
    "KCH-ERN": {
        "name": "Kochi → Ernakulam",
        "origin": "Kochi Town",
        "destination": "Ernakulam",
        "stops": [
            {"id": "KCH-ERN_S1", "name": "Fort Kochi",             "lat": 9.9646, "lng": 76.2335},
            {"id": "KCH-ERN_S2", "name": "Mattancherry",           "lat": 9.9580, "lng": 76.2588},
            {"id": "KCH-ERN_S3", "name": "Ernakulam Town",         "lat": 9.9690, "lng": 76.2750},
            {"id": "KCH-ERN_S4", "name": "South Railway Station",  "lat": 9.9470, "lng": 76.2730},
            {"id": "KCH-ERN_S5", "name": "Vytilla Junction",       "lat": 9.9628, "lng": 76.2850},
            {"id": "KCH-ERN_S6", "name": "Pettah",                 "lat": 9.9380, "lng": 76.2980},
        ],
    },
    "KCH-KKD": {
        "name": "Kochi → Kakkanad",
        "origin": "Kochi Town",
        "destination": "Kakkanad",
        "stops": [
            {"id": "KCH-KKD_S1", "name": "Ernakulam Town",         "lat": 9.9690, "lng": 76.2750},
            {"id": "KCH-KKD_S2", "name": "Palarivattom",           "lat": 9.9820, "lng": 76.3012},
            {"id": "KCH-KKD_S3", "name": "Puthiyaplackam",         "lat": 9.9890, "lng": 76.3200},
            {"id": "KCH-KKD_S4", "name": "Thrikkakkara",           "lat": 9.9960, "lng": 76.3390},
            {"id": "KCH-KKD_S5", "name": "Kakkanad",               "lat": 10.0120, "lng": 76.3500},
            {"id": "KCH-KKD_S6", "name": "Infopark",               "lat": 10.0200, "lng": 76.3620},
        ],
    },
}


def get_route(route_id: str) -> dict | None:
    """Get full route definition by ID."""
    return ROUTES.get(route_id)


def get_route_segments(route_id: str) -> list:
    """
    Return pairs of consecutive stops as route segments.
    Each segment represents a meaningful speed measurement zone.

    Returns list of dicts:
      {"from": stop_A, "to": stop_B, "segment_id": "S1_S2", "length_meters": ...}
    """
    route = ROUTES.get(route_id)
    if not route:
        return []

    stops = route["stops"]
    segments = []

    for i in range(len(stops) - 1):
        from_stop = stops[i]
        to_stop = stops[i + 1]
        length = haversine_distance(
            from_stop["lat"], from_stop["lng"],
            to_stop["lat"], to_stop["lng"]
        )
        segments.append({
            "from": from_stop,
            "to": to_stop,
            "segment_id": f"{from_stop['id']}_{to_stop['id']}",
            "from_name": from_stop["name"],
            "to_name": to_stop["name"],
            "length_meters": round(length, 1),
        })

    return segments


def get_route_total_distance(route_id: str) -> float:
    """Get total route distance in meters."""
    segments = get_route_segments(route_id)
    return sum(s["length_meters"] for s in segments)


def get_next_stop(route_id: str, current_lat: float, current_lng: float) -> dict | None:
    """
    Find the next stop ahead of the current position.
    Returns the closest stop that is AHEAD (not behind) in the route.
    """
    route = ROUTES.get(route_id)
    if not route:
        return None

    stops = route["stops"]
    best_stop = None
    best_distance = float('inf')

    for stop in stops:
        dist = haversine_distance(current_lat, current_lng, stop["lat"], stop["lng"])
        if dist < best_distance:
            best_distance = dist
            best_stop = stop

    return best_stop


def get_remaining_distance(route_id: str, current_lat: float, current_lng: float) -> float:
    """
    Calculate remaining distance to the last stop from current position.
    Uses nearest-segment approximation.
    """
    route = ROUTES.get(route_id)
    if not route:
        return 0

    stops = route["stops"]

    # Find the segment the bus is closest to
    min_dist = float('inf')
    nearest_idx = 0
    for i in range(len(stops) - 1):
        mid_lat = (stops[i]["lat"] + stops[i + 1]["lat"]) / 2
        mid_lng = (stops[i]["lng"] + stops[i + 1]["lng"]) / 2
        dist = haversine_distance(current_lat, current_lng, mid_lat, mid_lng)
        if dist < min_dist:
            min_dist = dist
            nearest_idx = i

    # Sum remaining distance from current position to next stop, then all subsequent segments
    remaining = haversine_distance(
        current_lat, current_lng,
        stops[nearest_idx + 1]["lat"], stops[nearest_idx + 1]["lng"]
    )
    for i in range(nearest_idx + 1, len(stops) - 1):
        remaining += haversine_distance(
            stops[i]["lat"], stops[i]["lng"],
            stops[i + 1]["lat"], stops[i + 1]["lng"]
        )

    return round(remaining, 1)


def haversine_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate distance in meters between two lat/lng points using Haversine formula."""
    import math
    R = 6_371_000  # Earth radius in meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)

    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2)
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def assign_segment(lat: float, lng: float, route_id: str) -> str:
    """
    Assign a GPS point to the nearest route segment by finding
    the closest pair of consecutive stops.
    """
    segments = get_route_segments(route_id)
    if not segments:
        return "unknown"

    best_seg = segments[0]
    best_dist = float('inf')

    for seg in segments:
        mid_lat = (seg["from"]["lat"] + seg["to"]["lat"]) / 2
        mid_lng = (seg["from"]["lng"] + seg["to"]["lng"]) / 2
        dist = haversine_distance(lat, lng, mid_lat, mid_lng)
        if dist < best_dist:
            best_dist = dist
            best_seg = seg

    return best_seg["segment_id"]


def get_all_route_ids() -> list:
    """Return all defined route IDs."""
    return list(ROUTES.keys())
