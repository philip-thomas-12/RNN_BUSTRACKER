"""
SQLite Database Layer for Private Bus Tracking + ETA System.

Manages:
1. GPS Telemetry — Raw GPS observations from driver phones
2. Bus Status — Current position, tracking mode for each bus
3. Users — Drivers and passengers
4. Trips — Active/completed trip records
5. Speed Stats — Per-segment historical speed statistics
"""

import os
import sqlite3
from datetime import datetime, timezone

from config import DB_NAME

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, DB_NAME)


def _get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_database():
    """Initialize all tables for bus tracking."""
    conn = _get_conn()
    cursor = conn.cursor()

    # ── Users Table ────────────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('driver', 'passenger', 'admin')),
            phone TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Buses Table ────────────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS buses (
            bus_id TEXT PRIMARY KEY,
            route_id TEXT,
            plate_number TEXT,
            capacity INTEGER DEFAULT 40,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (route_id) REFERENCES routes(route_id)
        )
    """)

    # ── Routes Table ───────────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS routes (
            route_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            origin TEXT,
            destination TEXT,
            total_distance_m REAL,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Bus Stops Table ────────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bus_stops (
            stop_id TEXT PRIMARY KEY,
            route_id TEXT NOT NULL,
            name TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            stop_order INTEGER NOT NULL,
            FOREIGN KEY (route_id) REFERENCES routes(route_id)
        )
    """)

    # ── Trips Table ────────────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trips (
            trip_id TEXT PRIMARY KEY,
            bus_id TEXT NOT NULL,
            driver_id TEXT NOT NULL,
            route_id TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'SCHEDULED'
                CHECK(state IN ('SCHEDULED', 'ACTIVE', 'COMPLETED', 'CANCELLED')),
            started_at TEXT,
            ended_at TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (bus_id) REFERENCES buses(bus_id),
            FOREIGN KEY (driver_id) REFERENCES users(id),
            FOREIGN KEY (route_id) REFERENCES routes(route_id)
        )
    """)

    # ── Driver-Bus Assignments ─────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS driver_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            driver_id TEXT NOT NULL,
            bus_id TEXT NOT NULL,
            route_id TEXT NOT NULL,
            assigned_at TEXT DEFAULT (datetime('now')),
            is_active INTEGER DEFAULT 1,
            FOREIGN KEY (driver_id) REFERENCES users(id),
            FOREIGN KEY (bus_id) REFERENCES buses(bus_id),
            FOREIGN KEY (route_id) REFERENCES routes(route_id)
        )
    """)

    # ── GPS Telemetry Table ────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gps_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_id TEXT NOT NULL,
            driver_id TEXT,
            trip_id TEXT,
            route_id TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            timestamp TEXT NOT NULL,
            speed REAL,
            accuracy REAL,
            heading REAL,
            is_valid INTEGER DEFAULT 1,
            validation_errors TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Bus Status Table ───────────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bus_status (
            bus_id TEXT PRIMARY KEY,
            trip_id TEXT,
            route_id TEXT,
            driver_id TEXT,
            latitude REAL,
            longitude REAL,
            mode TEXT DEFAULT 'GPS_ACTIVE',
            last_gps_timestamp TEXT,
            last_update TEXT,
            total_observations INTEGER DEFAULT 0,
            speed REAL,
            accuracy REAL,
            heading REAL
        )
    """)

    # ── Speed Statistics Table ─────────────────────────────────────────────────
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS speed_stats (
            segment_id TEXT NOT NULL,
            route_id TEXT NOT NULL,
            avg_speed REAL,
            median_speed REAL,
            min_speed REAL,
            max_speed REAL,
            observation_count INTEGER,
            avg_travel_time_s REAL,
            last_updated TEXT,
            PRIMARY KEY (segment_id, route_id)
        )
    """)

    # ── Indexes for common queries ─────────────────────────────────────────────
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_telemetry_bus_time "
        "ON gps_telemetry (bus_id, timestamp DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_telemetry_route "
        "ON gps_telemetry (route_id, timestamp DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trips_bus "
        "ON trips (bus_id, state)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trips_driver "
        "ON trips (driver_id, state)"
    )

    conn.commit()
    conn.close()
    print(f"Database initialized: {DB_PATH}")


# ── User Operations ──────────────────────────────────────────────────────────

def create_user(user_id: str, name: str, role: str, phone: str = None):
    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO users (id, name, role, phone) VALUES (?, ?, ?, ?)",
        (user_id, name, role, phone)
    )
    conn.commit()
    conn.close()


def get_user(user_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_users_by_role(role: str) -> list:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM users WHERE role = ?", (role,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Bus Operations ───────────────────────────────────────────────────────────

def create_bus(bus_id: str, route_id: str, plate_number: str = None, capacity: int = 40):
    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO buses (bus_id, route_id, plate_number, capacity) "
        "VALUES (?, ?, ?, ?)",
        (bus_id, route_id, plate_number, capacity)
    )
    conn.commit()
    conn.close()


def get_bus(bus_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM buses WHERE bus_id = ?", (bus_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_buses() -> list:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM buses WHERE is_active = 1").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Trip Operations ──────────────────────────────────────────────────────────

def create_trip(trip_id: str, bus_id: str, driver_id: str, route_id: str) -> str:
    conn = _get_conn()
    conn.execute(
        "INSERT INTO trips (trip_id, bus_id, driver_id, route_id, state) "
        "VALUES (?, ?, ?, ?, 'SCHEDULED')",
        (trip_id, bus_id, driver_id, route_id)
    )
    conn.commit()
    conn.close()
    return trip_id


def start_trip(trip_id: str):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    conn.execute(
        "UPDATE trips SET state = 'ACTIVE', started_at = ? WHERE trip_id = ?",
        (now, trip_id)
    )
    conn.commit()
    conn.close()


def end_trip(trip_id: str):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    conn.execute(
        "UPDATE trips SET state = 'COMPLETED', ended_at = ? WHERE trip_id = ?",
        (now, trip_id)
    )
    conn.commit()
    conn.close()


def cancel_trip(trip_id: str):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    conn.execute(
        "UPDATE trips SET state = 'CANCELLED', ended_at = ? WHERE trip_id = ?",
        (now, trip_id)
    )
    conn.commit()
    conn.close()


def get_trip(trip_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM trips WHERE trip_id = ?", (trip_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_active_trip_for_bus(bus_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM trips WHERE bus_id = ? AND state = 'ACTIVE' ORDER BY started_at DESC LIMIT 1",
        (bus_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_active_trip_for_driver(driver_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM trips WHERE driver_id = ? AND state = 'ACTIVE' ORDER BY started_at DESC LIMIT 1",
        (driver_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_driver_buses(driver_id: str) -> list:
    """Get buses assigned to a driver."""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT b.*, da.assigned_at
        FROM driver_assignments da
        JOIN buses b ON da.bus_id = b.bus_id
        WHERE da.driver_id = ? AND da.is_active = 1
    """, (driver_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Driver Assignments ───────────────────────────────────────────────────────

def assign_driver(driver_id: str, bus_id: str, route_id: str):
    conn = _get_conn()
    # Deactivate previous assignments for this bus
    conn.execute(
        "UPDATE driver_assignments SET is_active = 0 WHERE bus_id = ? AND is_active = 1",
        (bus_id,)
    )
    conn.execute(
        "INSERT INTO driver_assignments (driver_id, bus_id, route_id) VALUES (?, ?, ?)",
        (driver_id, bus_id, route_id)
    )
    conn.commit()
    conn.close()


# ── Telemetry Operations ──────────────────────────────────────────────────────

def store_telemetry(bus_id: str, route_id: str, latitude: float, longitude: float,
                    timestamp: str, driver_id: str = None, trip_id: str = None,
                    speed: float = None, accuracy: float = None,
                    heading: float = None,
                    is_valid: int = 1, validation_errors: str = None) -> int:
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO gps_telemetry
        (bus_id, driver_id, trip_id, route_id, latitude, longitude, timestamp,
         speed, accuracy, heading, is_valid, validation_errors)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (bus_id, driver_id, trip_id, route_id, latitude, longitude, timestamp,
          speed, accuracy, heading, is_valid, validation_errors))
    row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return row_id


def get_latest_valid_telemetry(bus_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("""
        SELECT * FROM gps_telemetry
        WHERE bus_id = ? AND is_valid = 1
        ORDER BY timestamp DESC LIMIT 1
    """, (bus_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_telemetry_history(bus_id: str, limit: int = 20) -> list:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT * FROM gps_telemetry
        WHERE bus_id = ?
        ORDER BY timestamp DESC LIMIT ?
    """, (bus_id, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_route_telemetry(route_id: str, limit: int = 100) -> list:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT * FROM gps_telemetry
        WHERE route_id = ? AND is_valid = 1
        ORDER BY timestamp DESC LIMIT ?
    """, (route_id, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Bus Status Operations ─────────────────────────────────────────────────────

def update_bus_status(bus_id: str, route_id: str, latitude: float, longitude: float,
                      mode: str, last_gps_timestamp: str = None,
                      trip_id: str = None, driver_id: str = None,
                      speed: float = None, accuracy: float = None, heading: float = None):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    cursor = conn.cursor()

    existing = cursor.execute(
        "SELECT total_observations FROM bus_status WHERE bus_id = ?", (bus_id,)
    ).fetchone()

    total = (existing["total_observations"] + 1) if existing else 1

    cursor.execute("""
        INSERT INTO bus_status
        (bus_id, trip_id, route_id, driver_id, latitude, longitude, mode,
         last_gps_timestamp, last_update, total_observations, speed, accuracy, heading)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(bus_id) DO UPDATE SET
            trip_id = excluded.trip_id,
            route_id = excluded.route_id,
            driver_id = excluded.driver_id,
            latitude = excluded.latitude,
            longitude = excluded.longitude,
            mode = excluded.mode,
            last_gps_timestamp = excluded.last_gps_timestamp,
            last_update = excluded.last_update,
            total_observations = excluded.total_observations,
            speed = excluded.speed,
            accuracy = excluded.accuracy,
            heading = excluded.heading
    """, (bus_id, trip_id, route_id, driver_id, latitude, longitude, mode,
          last_gps_timestamp or now, now, total,
          speed, accuracy, heading))
    conn.commit()
    conn.close()


def update_bus_status_mode(bus_id: str, mode: str, latitude: float = None,
                           longitude: float = None):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    if latitude is not None and longitude is not None:
        conn.execute("""
            UPDATE bus_status
            SET mode = ?, latitude = ?, longitude = ?, last_update = ?
            WHERE bus_id = ?
        """, (mode, latitude, longitude, now, bus_id))
    else:
        conn.execute("""
            UPDATE bus_status SET mode = ?, last_update = ? WHERE bus_id = ?
        """, (mode, now, bus_id))
    conn.commit()
    conn.close()


def get_all_bus_statuses() -> list:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM bus_status ORDER BY bus_id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_bus_status(bus_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM bus_status WHERE bus_id = ?", (bus_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ── Speed Stats Operations ────────────────────────────────────────────────────

def save_speed_stats(segment_id: str, route_id: str, avg_speed: float,
                     median_speed: float, min_speed: float, max_speed: float,
                     observation_count: int, avg_travel_time_s: float):
    now = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    conn.execute("""
        INSERT INTO speed_stats
        (segment_id, route_id, avg_speed, median_speed, min_speed, max_speed,
         observation_count, avg_travel_time_s, last_updated)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(segment_id, route_id) DO UPDATE SET
            avg_speed = excluded.avg_speed,
            median_speed = excluded.median_speed,
            min_speed = excluded.min_speed,
            max_speed = excluded.max_speed,
            observation_count = excluded.observation_count,
            avg_travel_time_s = excluded.avg_travel_time_s,
            last_updated = excluded.last_updated
    """, (segment_id, route_id, avg_speed, median_speed, min_speed, max_speed,
          observation_count, avg_travel_time_s, now))
    conn.commit()
    conn.close()


def get_speed_stats_for_route(route_id: str) -> list:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM speed_stats WHERE route_id = ? ORDER BY segment_id",
        (route_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── Seed Data ────────────────────────────────────────────────────────────────

def seed_demo_data():
    """Create demo users, buses, routes, and driver assignments."""
    from config import DEMO_BUSES
    from routes import ROUTES, get_route_total_distance

    # Seed routes
    for route_id, route in ROUTES.items():
        conn = _get_conn()
        conn.execute(
            "INSERT OR IGNORE INTO routes (route_id, name, origin, destination, total_distance_m) "
            "VALUES (?, ?, ?, ?, ?)",
            (route_id, route["name"], route["origin"], route["destination"],
             get_route_total_distance(route_id))
        )
        # Seed stops
        for i, stop in enumerate(route["stops"]):
            conn.execute(
                "INSERT OR IGNORE INTO bus_stops (stop_id, route_id, name, latitude, longitude, stop_order) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (stop["id"], route_id, stop["name"], stop["lat"], stop["lng"], i + 1)
            )
        conn.commit()
        conn.close()

    # Seed buses and drivers
    drivers = [
        ("driver_1", "Rajesh Kumar", "9876543210"),
        ("driver_2", "Suresh Nair", "9876543211"),
        ("driver_3", "Mohammed Ali", "9876543212"),
    ]
    for driver_id, name, phone in drivers:
        create_user(driver_id, name, "driver", phone)

    # Create a demo passenger
    create_user("passenger_1", "Priya Sharma", "passenger", "9876543220")

    # Seed buses and assign drivers
    for bus_info in DEMO_BUSES:
        create_bus(bus_info["bus_id"], bus_info["route_id"])
        assign_driver(bus_info["driver_id"], bus_info["bus_id"], bus_info["route_id"])

    print("Demo data seeded: 3 drivers, 3 buses, 3 routes, 1 passenger")


if __name__ == "__main__":
    init_database()
    seed_demo_data()
