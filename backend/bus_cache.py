"""
In-Memory Bus State Cache.

Enterprise-grade caching layer for real-time bus positions.
Eliminates repeated SQLite queries for hot-path reads (WebSocket
handlers, passenger polling, GPS staleness checks).

Architecture:
    GPS Telemetry → validate → write to DB → update cache → broadcast
    Passenger read → read from cache (no DB hit)
    Staleness check → read from cache (no DB hit)
    Cache miss → fallback to DB

Thread-safety:
    All operations use threading.Lock for concurrent access.
    Flask's threading async_mode + GPS simulator threads both
    read/write bus state simultaneously.

Design decisions:
    - Write-through: every DB write also updates cache
    - Read-through: cache miss falls back to DB
    - No TTL expiry: bus state is always current (updated by GPS)
    - Stale entries detected by GPS timestamp age, not TTL
"""

import threading
from datetime import datetime, timezone

import db
from config import MODE_GPS_ACTIVE


class InMemoryBusCache:
    """
    Thread-safe in-memory cache for bus status records.

    Single source of truth for:
    - Current bus position (lat/lng)
    - Current tracking mode (GPS_ACTIVE, GPS_STALE, PREDICTED)
    - Last GPS timestamp
    - Speed, accuracy, heading
    - Trip and route associations
    """

    def __init__(self):
        self._cache = {}       # bus_id → status dict
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def initialize(self):
        """
        Populate cache from database on server startup.
        Call once after db.init_database() and db.seed_demo_data().
        """
        statuses = db.get_all_bus_statuses()
        with self._lock:
            for status in statuses:
                self._cache[status["bus_id"]] = dict(status)

        print(f"[BusCache] Initialized with {len(self._cache)} buses")

    def get(self, bus_id):
        """
        Get bus status from cache. Falls back to DB on miss.

        Returns:
            dict with bus status, or None if not found.
        """
        # Check cache first
        with self._lock:
            if bus_id in self._cache:
                self._hits += 1
                return dict(self._cache[bus_id])

        # Cache miss — query DB
        self._misses += 1
        status = db.get_bus_status(bus_id)
        if status:
            with self._lock:
                self._cache[bus_id] = dict(status)
            return dict(status)

        return None

    def get_all(self):
        """
        Get all bus statuses from cache.

        Returns:
            dict of {bus_id: status_dict}
        """
        with self._lock:
            return {bid: dict(s) for bid, s in self._cache.items()}

    def get_all_as_list(self):
        """Get all bus statuses as a list (matches db.get_all_bus_statuses format)."""
        with self._lock:
            return [dict(s) for s in self._cache.values()]

    def update_position(self, bus_id, latitude, longitude, mode,
                        last_gps_timestamp=None, speed=None, accuracy=None,
                        heading=None, route_id=None, trip_id=None, driver_id=None):
        """
        Update bus position in cache (called on every valid GPS point).
        Also writes through to the database.
        """
        now = datetime.now(timezone.utc).isoformat()

        with self._lock:
            if bus_id in self._cache:
                entry = self._cache[bus_id]
                entry["latitude"] = latitude
                entry["longitude"] = longitude
                entry["mode"] = mode
                entry["last_gps_timestamp"] = last_gps_timestamp or now
                entry["last_update"] = now
                entry["total_observations"] = entry.get("total_observations", 0) + 1
                if speed is not None:
                    entry["speed"] = speed
                if accuracy is not None:
                    entry["accuracy"] = accuracy
                if heading is not None:
                    entry["heading"] = heading
                if route_id:
                    entry["route_id"] = route_id
                if trip_id:
                    entry["trip_id"] = trip_id
                if driver_id:
                    entry["driver_id"] = driver_id
            else:
                self._cache[bus_id] = {
                    "bus_id": bus_id,
                    "latitude": latitude,
                    "longitude": longitude,
                    "mode": mode,
                    "last_gps_timestamp": last_gps_timestamp or now,
                    "last_update": now,
                    "total_observations": 1,
                    "speed": speed,
                    "accuracy": accuracy,
                    "heading": heading,
                    "route_id": route_id,
                    "trip_id": trip_id,
                    "driver_id": driver_id,
                }

        # Write through to database
        db.update_bus_status(
            bus_id=bus_id,
            route_id=route_id or "",
            latitude=latitude,
            longitude=longitude,
            mode=mode,
            last_gps_timestamp=last_gps_timestamp or now,
            trip_id=trip_id,
            driver_id=driver_id,
            speed=speed,
            accuracy=accuracy,
            heading=heading,
        )

    def update_mode(self, bus_id, mode):
        """
        Update bus tracking mode in cache and database.
        Called by GPS staleness monitor during mode transitions.
        """
        with self._lock:
            if bus_id in self._cache:
                self._cache[bus_id]["mode"] = mode
                self._cache[bus_id]["last_update"] = (
                    datetime.now(timezone.utc).isoformat()
                )

        db.update_bus_status_mode(bus_id, mode)

    def remove(self, bus_id):
        """Remove a bus from the cache (e.g., when trip ends)."""
        with self._lock:
            self._cache.pop(bus_id, None)

    def stats(self):
        """Return cache performance statistics."""
        total = self._hits + self._misses
        hit_rate = (self._hits / total * 100) if total > 0 else 0
        return {
            "cached_buses": len(self._cache),
            "cache_hits": self._hits,
            "cache_misses": self._misses,
            "hit_rate_percent": round(hit_rate, 1),
        }


# ── Singleton instance ────────────────────────────────────────────────────────
# Import this as: from bus_cache import bus_cache
bus_cache = InMemoryBusCache()
