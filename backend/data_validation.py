"""
GPS Data Quality Validation.

Validates incoming GPS telemetry data for:
- Missing/invalid coordinates
- Invalid timestamps
- Out-of-range values
- Impossible speeds
- Duplicate timestamps
- Unrealistic GPS jumps between consecutive points

Usage:
    errors = validate_gps_point({"latitude": 40.75, "longitude": -73.97, ...})
    if errors:
        reject_point(errors)
"""

import math
from datetime import datetime, timezone

from config import (
    GPS_VALID_LAT_RANGE,
    GPS_VALID_LON_RANGE,
    GPS_MIN_ACCURACY_METERS,
    GPS_MAX_SPEED_KMH,
    GPS_MIN_INTERVAL_SECONDS,
    GPS_MAX_JUMP_METERS,
)


def validate_gps_point(data: dict, previous_point: dict = None) -> list:
    """
    Validate a single GPS telemetry reading.

    Args:
        data: GPS point with keys latitude, longitude, timestamp, etc.
        previous_point: The most recent valid GPS point for this bus (optional).

    Returns:
        List of error strings. Empty list means valid.
    """
    errors = []

    # ── Required Fields ────────────────────────────────────────────────────────
    if "latitude" not in data or "longitude" not in data:
        errors.append("Missing required fields: latitude and longitude")
        return errors

    if "timestamp" not in data:
        errors.append("Missing required field: timestamp")

    # ── Latitude Range ─────────────────────────────────────────────────────────
    lat = data.get("latitude")
    if not isinstance(lat, (int, float)):
        errors.append(f"latitude must be a number, got {type(lat).__name__}")
    elif lat < GPS_VALID_LAT_RANGE[0] or lat > GPS_VALID_LAT_RANGE[1]:
        errors.append(f"latitude {lat} out of range {GPS_VALID_LAT_RANGE}")

    # ── Longitude Range ────────────────────────────────────────────────────────
    lng = data.get("longitude")
    if not isinstance(lng, (int, float)):
        errors.append(f"longitude must be a number, got {type(lng).__name__}")
    elif lng < GPS_VALID_LON_RANGE[0] or lng > GPS_VALID_LON_RANGE[1]:
        errors.append(f"longitude {lng} out of range {GPS_VALID_LON_RANGE}")

    # ── Timestamp Validation ───────────────────────────────────────────────────
    ts_raw = data.get("timestamp")
    ts = None
    if ts_raw is not None:
        ts = _parse_timestamp(ts_raw)
        if ts is None:
            errors.append(f"Invalid timestamp format: {ts_raw}")
        else:
            # Check timestamp is not in the future (allow 5 minute clock skew)
            now = datetime.now(timezone.utc)
            if ts.tzinfo is None:
                # Assume UTC if no timezone
                pass
            diff = (now - ts).total_seconds()
            if diff < -3600:
                errors.append(f"Timestamp is {abs(diff):.0f}s in the future")
            if diff > 86400 * 365:
                errors.append(f"Timestamp is more than 1 year in the past")

    # ── Speed Validation ───────────────────────────────────────────────────────
    speed = data.get("speed")
    if speed is not None:
        if not isinstance(speed, (int, float)):
            errors.append(f"speed must be a number, got {type(speed).__name__}")
        elif speed < 0:
            errors.append(f"speed cannot be negative: {speed}")
        elif speed > GPS_MAX_SPEED_KMH:
            errors.append(
                f"speed {speed} km/h exceeds maximum {GPS_MAX_SPEED_KMH} km/h"
            )

    # ── Accuracy Validation ────────────────────────────────────────────────────
    accuracy = data.get("accuracy")
    if accuracy is not None:
        if not isinstance(accuracy, (int, float)):
            errors.append(f"accuracy must be a number, got {type(accuracy).__name__}")
        elif accuracy < 0:
            errors.append(f"accuracy cannot be negative: {accuracy}")
        elif accuracy > GPS_MIN_ACCURACY_METERS:
            errors.append(
                f"GPS accuracy {accuracy}m exceeds threshold {GPS_MIN_ACCURACY_METERS}m"
            )

    # ── Duplicate Timestamp Check ──────────────────────────────────────────────
    if ts is not None and previous_point is not None:
        prev_ts_raw = previous_point.get("timestamp")
        if prev_ts_raw is not None:
            prev_ts = _parse_timestamp(prev_ts_raw)
            if prev_ts is not None and ts == prev_ts:
                errors.append("Duplicate timestamp with previous observation")

    # ── GPS Jump Detection ─────────────────────────────────────────────────────
    if (previous_point is not None and ts is not None
            and lat is not None and lng is not None):
        prev_lat = previous_point.get("latitude")
        prev_lng = previous_point.get("longitude")
        prev_ts_raw = previous_point.get("timestamp")
        if prev_lat is not None and prev_lng is not None and prev_ts_raw is not None:
            prev_ts = _parse_timestamp(prev_ts_raw)
            if prev_ts is not None:
                dist = haversine_distance(lat, lng, prev_lat, prev_lng)
                dt = abs((ts - prev_ts).total_seconds())

                # Check for impossible jump
                if dist > GPS_MAX_JUMP_METERS:
                    errors.append(
                        f"GPS jump: {dist:.0f}m in {dt:.0f}s "
                        f"(max allowed: {GPS_MAX_JUMP_METERS}m)"
                    )

                # Check for impossible speed from jump
                if dt > 0 and dist > 0:
                    implied_speed_kmh = (dist / 1000) / (dt / 3600)
                    if implied_speed_kmh > GPS_MAX_SPEED_KMH:
                        errors.append(
                            f"Implied speed {implied_speed_kmh:.1f} km/h "
                            f"from GPS jump exceeds {GPS_MAX_SPEED_KMH} km/h"
                        )

    return errors


def haversine_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate distance in meters between two lat/lng points."""
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2)
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _parse_timestamp(ts) -> datetime | None:
    """Parse ISO format timestamp, return datetime or None."""
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts
    if not isinstance(ts, str):
        return None
    # Try Python's built-in fromisoformat first (handles +00:00 offsets)
    try:
        dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError):
        pass
    # Fallback to strptime formats
    for fmt in [
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ]:
        try:
            dt = datetime.strptime(ts, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def is_gps_point_valid(data: dict, previous_point: dict = None) -> bool:
    """Quick boolean check: is the GPS point valid?"""
    return len(validate_gps_point(data, previous_point)) == 0
