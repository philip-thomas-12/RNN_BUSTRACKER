"""
ETA Calculator.

Calculates Estimated Time of Arrival for buses using:
1. Current GPS position
2. Remaining route distance
3. Historical segment speed statistics
4. Current speed (from GPS)
5. LSTM prediction (when GPS is stale)

Provides ETA to the next stop and to the final destination.
"""

from datetime import datetime, timezone

import db
import routes as route_defs
from config import ETA_DEFAULT_SPEED_KMH, ETA_ARRIVAL_BUFFER_SECONDS, ETA_MAX_MINUTES


def calculate_eta(bus_id: str, route_id: str = None) -> dict:
    """
    Calculate ETA for a bus.

    Returns:
        {
            "bus_id": str,
            "route_id": str,
            "mode": str,              # GPS_ACTIVE, PREDICTED
            "current_speed_kmh": float,
            "remaining_distance_m": float,
            "next_stop": str,
            "eta_to_next_stop_min": float,
            "eta_to_destination_min": float,
            "eta_source": str,        # "live_gps", "historical_speed", "lstm"
            "arrival_time": str,       # ISO timestamp of estimated arrival
            "confidence": str          # "high", "medium", "low"
        }
    """
    status = db.get_bus_status(bus_id)
    if not status or not status.get("latitude"):
        return {"error": f"No tracking data for bus {bus_id}"}

    route_id = route_id or status.get("route_id")
    if not route_id:
        return {"error": "No route specified"}

    lat = status["latitude"]
    lng = status["longitude"]
    current_speed = status.get("speed")
    mode = status.get("mode", "GPS_ACTIVE")

    # Get route info
    route = route_defs.ROUTES.get(route_id)
    if not route:
        return {"error": f"Route {route_id} not found"}

    # Calculate remaining distance
    remaining_distance = route_defs.get_remaining_distance(route_id, lat, lng)

    # Find next stop
    next_stop = route_defs.get_next_stop(route_id, lat, lng)
    next_stop_name = next_stop["name"] if next_stop else "Destination"

    # Calculate ETA based on available data
    eta_source = "historical_speed"
    confidence = "medium"

    if mode == "GPS_ACTIVE" and current_speed and current_speed > 0:
        # Use live GPS speed
        speed_kmh = current_speed
        eta_source = "live_gps"
        confidence = "high"
    else:
        # Use historical segment speed
        speed_kmh = _get_historical_speed(route_id, lat, lng)
        if speed_kmh is None:
            speed_kmh = ETA_DEFAULT_SPEED_KMH
            confidence = "low"
        eta_source = "historical_speed"
        if mode == "PREDICTED":
            confidence = "low"

    # Calculate time in minutes
    remaining_hours = (remaining_distance / 1000) / speed_kmh if speed_kmh > 0 else 1
    eta_minutes = round(remaining_hours * 60, 1)
    eta_minutes = min(eta_minutes, ETA_MAX_MINUTES)

    # ETA to next stop (approximate: next stop is ~1/total_segments away)
    segments = route_defs.get_route_segments(route_id)
    total_segments = max(1, len(segments))
    eta_to_next = round(eta_minutes / total_segments, 1) if total_segments > 0 else None

    # Calculate arrival time
    now = datetime.now(timezone.utc)
    arrival_time = now.timestamp() + (eta_minutes * 60) + ETA_ARRIVAL_BUFFER_SECONDS
    arrival_dt = datetime.fromtimestamp(arrival_time, tz=timezone.utc)

    return {
        "bus_id": bus_id,
        "route_id": route_id,
        "route_name": route.get("name", "Unknown"),
        "mode": mode,
        "current_speed_kmh": round(speed_kmh, 1) if speed_kmh else None,
        "remaining_distance_m": round(remaining_distance, 1),
        "next_stop": next_stop_name,
        "eta_to_next_stop_min": eta_to_next,
        "eta_to_destination_min": eta_minutes,
        "eta_source": eta_source,
        "arrival_time": arrival_dt.isoformat(),
        "arrival_time_local": arrival_dt.strftime("%I:%M %p"),
        "confidence": confidence,
        "destination": route.get("destination", "Unknown"),
    }


def _get_historical_speed(route_id: str, lat: float, lng: float) -> float | None:
    """
    Get the historical median speed for the route segment nearest to
    the given position.
    """
    stats = db.get_speed_stats_for_route(route_id)
    if not stats:
        return None

    # Find the nearest segment
    segment_id = route_defs.assign_segment(lat, lng, route_id)

    for s in stats:
        if s["segment_id"] == segment_id:
            return s.get("median_speed") or s.get("avg_speed")

    # Fallback: return route average
    median_speeds = [s["median_speed"] for s in stats if s.get("median_speed")]
    if median_speeds:
        return sum(median_speeds) / len(median_speeds)

    return None


def calculate_all_bus_etas() -> list:
    """Calculate ETAs for all active buses."""
    statuses = db.get_all_bus_statuses()
    etas = []
    for status in statuses:
        bus_id = status["bus_id"]
        eta = calculate_eta(bus_id)
        if "error" not in eta:
            etas.append(eta)
    return etas
