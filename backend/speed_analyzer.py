"""
Historical Speed Analyzer.

Calculates per-segment speed statistics from stored GPS telemetry.
Divides routes into meaningful segments (between consecutive stops)
and computes robust statistics (median preferred over mean due to outliers).

Output per segment:
- avg_speed, median_speed, min_speed, max_speed
- observation_count
- avg_travel_time_s (average seconds between segment start/end)
"""

import numpy as np
from datetime import datetime, timezone

import db
import routes as route_defs
from config import SPEED_MIN_OBSERVATIONS


def calculate_segment_speeds(route_id: str) -> list:
    """
    Calculate speed statistics for every segment on a route.

    For each pair of consecutive stops, find GPS observations that fall
    within the segment corridor, and compute speed metrics.

    Returns list of segment stats dicts.
    """
    segments = route_defs.get_route_segments(route_id)
    if not segments:
        return []

    # Get all valid telemetry for this route
    telemetry = db.get_route_telemetry(route_id, limit=5000)

    if len(telemetry) < SPEED_MIN_OBSERVATIONS:
        return []

    results = []
    for seg in segments:
        seg_speeds = []
        seg_travel_times = []

        # Find observations near this segment
        for obs in telemetry:
            lat, lng = obs["latitude"], obs["longitude"]
            speed = obs.get("speed")
            if speed is None or speed <= 0:
                continue

            # Check if observation is near this segment
            if _point_near_segment(lat, lng, seg):
                seg_speeds.append(speed)

        # Calculate travel times between consecutive observations in this segment
        bus_observations = []
        for obs in telemetry:
            if _point_near_segment(obs["latitude"], obs["longitude"], seg):
                bus_observations.append(obs)

        # Sort by timestamp
        bus_observations.sort(key=lambda x: x["timestamp"])

        for i in range(1, len(bus_observations)):
            t1 = _parse_time(bus_observations[i - 1]["timestamp"])
            t2 = _parse_time(bus_observations[i]["timestamp"])
            if t1 and t2:
                dt = abs((t2 - t1).total_seconds())
                if 1 < dt < 600:  # Reasonable travel time
                    seg_travel_times.append(dt)

        if len(seg_speeds) >= SPEED_MIN_OBSERVATIONS:
            speeds_arr = np.array(seg_speeds)
            result = {
                "segment_id": seg["segment_id"],
                "from_name": seg["from_name"],
                "to_name": seg["to_name"],
                "length_meters": seg["length_meters"],
                "avg_speed": round(float(np.mean(speeds_arr)), 2),
                "median_speed": round(float(np.median(speeds_arr)), 2),
                "min_speed": round(float(np.min(speeds_arr)), 2),
                "max_speed": round(float(np.max(speeds_arr)), 2),
                "observation_count": len(seg_speeds),
                "avg_travel_time_s": round(
                    float(np.mean(seg_travel_times)), 1
                ) if seg_travel_times else None,
            }
            results.append(result)

            # Save to database
            db.save_speed_stats(
                segment_id=seg["segment_id"],
                route_id=route_id,
                avg_speed=result["avg_speed"],
                median_speed=result["median_speed"],
                min_speed=result["min_speed"],
                max_speed=result["max_speed"],
                observation_count=result["observation_count"],
                avg_travel_time_s=result["avg_travel_time_s"] or 0,
            )

    return results


def get_segment_prediction_context(bus_id: str, route_id: str) -> dict:
    """
    Build context for ML prediction based on historical speed patterns.
    Returns segment speeds and route-level aggregates.
    """
    stats = db.get_speed_stats_for_route(route_id)
    if not stats:
        return {"segments": [], "route_avg_speed": 0, "route_median_speed": 0}

    avg_speeds = [s["avg_speed"] for s in stats if s["avg_speed"] is not None]
    median_speeds = [s["median_speed"] for s in stats if s["median_speed"] is not None]

    return {
        "segments": stats,
        "route_avg_speed": round(float(np.mean(avg_speeds)), 2) if avg_speeds else 0,
        "route_median_speed": round(float(np.mean(median_speeds)), 2) if median_speeds else 0,
        "total_segments": len(stats),
    }


def predict_eta_from_speed_stats(route_id: str, current_segment_idx: int,
                                  remaining_distance_m: float) -> float:
    """
    Simple ETA prediction based on historical segment speeds.
    This is the non-ML fallback: if no LSTM model is available,
    use median segment speeds to estimate remaining travel time.
    """
    stats = db.get_speed_stats_for_route(route_id)
    if not stats or remaining_distance_m <= 0:
        return None

    # Find segment stats from current position onwards
    segments_remaining = stats[current_segment_idx:]
    if not segments_remaining:
        segments_remaining = stats

    # Use median speeds (robust to outliers)
    total_time = 0
    distance_covered = 0

    for seg_stat in segments_remaining:
        speed_ms = (seg_stat["median_speed"] or seg_stat["avg_speed"] or 25) / 3.6
        if speed_ms <= 0:
            speed_ms = 5  # Minimum 5 km/h

        seg_dist = seg_stat.get("avg_travel_time_s", 30) * speed_ms
        remaining = remaining_distance_m - distance_covered

        if remaining <= 0:
            break

        if seg_dist <= remaining:
            total_time += seg_stat.get("avg_travel_time_s", 30)
            distance_covered += seg_dist
        else:
            # Partial segment
            total_time += remaining / speed_ms
            distance_covered += remaining

    return round(total_time / 60, 2) if total_time > 0 else None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _point_near_segment(lat: float, lng: float, segment: dict, threshold_m: float = 300):
    """Check if a GPS point is within threshold_m of a segment midpoint."""
    mid_lat = (segment["from"]["lat"] + segment["to"]["lat"]) / 2
    mid_lng = (segment["from"]["lng"] + segment["to"]["lng"]) / 2

    import math
    R = 6_371_000
    phi1, phi2 = math.radians(lat), math.radians(mid_lat)
    dphi = math.radians(mid_lat - lat)
    dlam = math.radians(mid_lng - lng)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    dist = 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return dist <= threshold_m


def _parse_time(ts_str) -> datetime | None:
    """Parse timestamp string to datetime."""
    if isinstance(ts_str, datetime):
        return ts_str
    if not isinstance(ts_str, str):
        return None
    for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"]:
        try:
            dt = datetime.strptime(ts_str, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None
