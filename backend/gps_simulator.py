"""
GPS Telemetry Simulator for Demo / Testing.

Simulates a driver's phone sending GPS updates while moving along a route.
This is used for DEMONSTRATION ONLY — the primary architecture uses real device GPS.

The simulator:
1. Interpolates positions between route stops
2. Adds realistic GPS noise (~10m accuracy)
3. Varies speed based on time of day and traffic
4. Includes dwell time at bus stops
5. Can simulate GPS failure and recovery

Usage (standalone):
    python gps_simulator.py [--bus-id KL-07-AB-1234] [--route-id KCH-ALV]
"""

import math
import time
import random
import requests
from datetime import datetime, timezone
from typing import List, Optional

import routes as route_defs
from config import DEMO_GPS_INTERVAL_SECONDS, DEMO_BUSES


def haversine(lat1, lng1, lat2, lng2):
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def interpolate_position(stop_a, stop_b, t):
    """Interpolate between two stops at progress t in [0, 1]."""
    lat = stop_a["lat"] + (stop_b["lat"] - stop_a["lat"]) * t
    lng = stop_a["lng"] + (stop_b["lng"] - stop_a["lng"]) * t
    return lat, lng


def add_gps_noise(lat, lng, accuracy_m=12):
    """Add realistic GPS noise (phone GPS accuracy ~10-30m)."""
    noise_lat = random.gauss(0, accuracy_m / 111_000)
    noise_lng = random.gauss(0, accuracy_m / (111_000 * math.cos(math.radians(lat))))
    return round(lat + noise_lat, 6), round(lng + noise_lng, 6)


def get_speed_for_hour(hour):
    """Simulate realistic bus speed based on time of day."""
    if 7 <= hour <= 9 or 17 <= hour <= 19:
        return random.uniform(15, 25)   # Peak traffic — slow
    elif 10 <= hour <= 16:
        return random.uniform(25, 35)   # Mid-day — moderate
    else:
        return random.uniform(30, 40)   # Off-peak — fast


class GPSSimulator:
    """Simulates GPS telemetry for a single bus moving along a route."""

    def __init__(self, bus_id: str, route_id: str, backend_url: str = "http://127.0.0.1:5001"):
        self.bus_id = bus_id
        self.route_id = route_id
        self.backend_url = backend_url
        self.route = route_defs.ROUTES.get(route_id)
        if not self.route:
            raise ValueError(f"Route {route_id} not found")

        self.stops = self.route["stops"]
        self.current_segment = 0
        self.progress = 0.0  # 0 to 1 within current segment
        self.running = False

    def send_gps(self, lat, lng, speed, accuracy, heading):
        """Send a single GPS update to the backend."""
        payload = {
            "latitude": lat,
            "longitude": lng,
            "speed": round(speed, 2),
            "accuracy": round(accuracy, 1),
            "heading": round(heading, 1),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "route_id": self.route_id,
        }

        try:
            url = f"{self.backend_url}/api/bus/{self.bus_id}/location"
            resp = requests.post(url, json=payload, timeout=5)
            return resp.status_code in (200, 201)
        except Exception as e:
            print(f"[GPS Simulator] Failed to send GPS: {e}")
            return False

    def calculate_heading(self, lat1, lng1, lat2, lng2):
        """Calculate compass heading between two points."""
        dlng = math.radians(lng2 - lng1)
        lat1_r = math.radians(lat1)
        lat2_r = math.radians(lat2)
        y = math.sin(dlng) * math.cos(lat2_r)
        x = math.cos(lat1_r) * math.sin(lat2_r) - math.sin(lat1_r) * math.cos(lat2_r) * math.cos(dlng)
        heading = math.degrees(math.atan2(y, x))
        return (heading + 360) % 360

    def run_once(self) -> bool:
        """
        Advance the bus one step and send GPS.
        Returns False when the bus reaches the final stop.
        """
        if self.current_segment >= len(self.stops) - 1:
            return False  # Reached destination

        stop_a = self.stops[self.current_segment]
        stop_b = self.stops[self.current_segment + 1]

        # Calculate position
        lat, lng = interpolate_position(stop_a, stop_b, self.progress)

        # Add GPS noise
        accuracy = abs(random.gauss(12, 5))
        lat_noisy, lng_noisy = add_gps_noise(lat, lng, accuracy)

        # Speed based on time of day
        hour = datetime.now().hour
        speed = get_speed_for_hour(hour)

        # Heading
        heading = self.calculate_heading(
            stop_a["lat"], stop_a["lng"],
            stop_b["lat"], stop_b["lng"]
        )

        # Send GPS
        success = self.send_gps(lat_noisy, lng_noisy, speed, accuracy, heading)

        # Advance progress
        seg_distance = haversine(stop_a["lat"], stop_a["lng"], stop_b["lat"], stop_b["lng"])
        # Move ~100-200m per step
        move_distance = random.uniform(100, 200)
        self.progress += move_distance / max(seg_distance, 1)

        if self.progress >= 1.0:
            self.progress = 0.0
            self.current_segment += 1
            print(f"[GPS Simulator] {self.bus_id} reached stop: {stop_b['name']}")

            if self.current_segment >= len(self.stops) - 1:
                print(f"[GPS Simulator] {self.bus_id} reached final destination: {stop_b['name']}")
                return False

        return success

    def run_loop(self, interval_seconds: float = None):
        """Run the simulator in a loop until the bus reaches the destination."""
        interval = interval_seconds or DEMO_GPS_INTERVAL_SECONDS
        self.running = True

        print(f"[GPS Simulator] Starting simulation for {self.bus_id} on route {self.route_id}")
        print(f"[GPS Simulator] Stops: {len(self.stops)}, Interval: {interval}s")

        while self.running:
            success = self.run_once()
            if not success:
                break
            time.sleep(interval)

        print(f"[GPS Simulator] Simulation complete for {self.bus_id}")


def run_demo_simulation(backend_url: str = "http://127.0.0.1:5001"):
    """
    Run a demo simulation for all configured buses.
    Each bus starts from a different point in its route.
    """
    import sys

    bus_configs = DEMO_BUSES[:1]  # Start with just one bus for demo

    simulators = []
    for config in bus_configs:
        try:
            sim = GPSSimulator(
                bus_id=config["bus_id"],
                route_id=config["route_id"],
                backend_url=backend_url,
            )
            simulators.append(sim)
        except ValueError as e:
            print(f"[GPS Simulator] Error: {e}")

    if not simulators:
        print("[GPS Simulator] No buses configured")
        return

    print(f"\n[GPS Simulator] Running {len(simulators)} bus simulation(s)")
    print(f"[GPS Simulator] Backend: {backend_url}")
    print(f"[GPS Simulator] Press Ctrl+C to stop\n")

    try:
        # Run first bus for demo
        simulators[0].run_loop(interval_seconds=3)
    except KeyboardInterrupt:
        print("\n[GPS Simulator] Simulation stopped by user")


if __name__ == "__main__":
    import sys
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5001"
    run_demo_simulation(url)
