"""
Trip Lifecycle Manager.

Handles trip creation, starting, ending, and state transitions.
A trip represents a single journey from origin to destination.
"""

import uuid
from datetime import datetime, timezone

import db
from config import TRIP_STATE_ACTIVE, TRIP_STATE_COMPLETED, TRIP_STATE_CANCELLED


def create_and_start_trip(bus_id: str, driver_id: str, route_id: str) -> dict:
    """
    Create a new trip and immediately start it.
    Validates that the bus isn't already on an active trip.
    Returns trip details or error.
    """
    # Check if bus already has an active trip
    existing = db.get_active_trip_for_bus(bus_id)
    if existing:
        return {
            "success": False,
            "error": f"Bus {bus_id} already has active trip {existing['trip_id']}",
            "trip": existing,
        }

    # Check if driver already has an active trip
    driver_trip = db.get_active_trip_for_driver(driver_id)
    if driver_trip:
        return {
            "success": False,
            "error": f"Driver {driver_id} already has active trip {driver_trip['trip_id']}",
            "trip": driver_trip,
        }

    trip_id = f"TRIP-{uuid.uuid4().hex[:8].upper()}"
    db.create_trip(trip_id, bus_id, driver_id, route_id)
    db.start_trip(trip_id)

    trip = db.get_trip(trip_id)
    return {"success": True, "trip": trip}


def end_active_trip(bus_id: str, driver_id: str = None) -> dict:
    """
    End the active trip for a bus.
    Validates that the driver owns the trip if driver_id is provided.
    """
    trip = db.get_active_trip_for_bus(bus_id)
    if not trip:
        return {"success": False, "error": f"No active trip for bus {bus_id}"}

    if driver_id and trip["driver_id"] != driver_id:
        return {"success": False, "error": "Driver does not own this trip"}

    db.end_trip(trip["trip_id"])
    updated = db.get_trip(trip["trip_id"])
    return {"success": True, "trip": updated}


def cancel_active_trip(bus_id: str, driver_id: str = None) -> dict:
    trip = db.get_active_trip_for_bus(bus_id)
    if not trip:
        return {"success": False, "error": f"No active trip for bus {bus_id}"}

    if driver_id and trip["driver_id"] != driver_id:
        return {"success": False, "error": "Driver does not own this trip"}

    db.cancel_trip(trip["trip_id"])
    updated = db.get_trip(trip["trip_id"])
    return {"success": True, "trip": updated}


def get_trip_info(trip_id: str) -> dict | None:
    """Get full trip info with bus and route details."""
    trip = db.get_trip(trip_id)
    if not trip:
        return None

    bus = db.get_bus(trip["bus_id"])
    from routes import ROUTES
    route = ROUTES.get(trip["route_id"], {})

    return {
        **trip,
        "bus": bus,
        "route_name": route.get("name", "Unknown"),
        "origin": route.get("origin", "Unknown"),
        "destination": route.get("destination", "Unknown"),
    }
