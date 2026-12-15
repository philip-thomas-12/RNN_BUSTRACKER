"""
Realistic GPS Telemetry Simulator.

Generates synthetic GPS observations that follow defined bus routes
with realistic speed variations, GPS noise, and timing.

Produces CSV with columns matching what a real phone GPS tracker would send:
  bus_id, route_id, latitude, longitude, timestamp, speed, accuracy,
  traffic_index, weather_condition, delay_minutes, heading

Usage:
    python gps_simulator.py              # Generate default dataset
    python gps_simulator.py --records 2000  # Custom record count
"""

import pandas as pd
import numpy as np
import random
import math
import os
import sys
from datetime import datetime, timedelta
from typing import List

# ── Route Definitions (compact inline for standalone use) ──────────────────────
ROUTES = {
    "R1": [
        {"lat": 40.7648, "lng": -73.9734},  # Central Park South
        {"lat": 40.7681, "lng": -73.9819},  # Columbus Circle
        {"lat": 40.7506, "lng": -73.9935},  # Penn Station
        {"lat": 40.7484, "lng": -73.9879},  # Herald Square
        {"lat": 40.7359, "lng": -73.9911},  # Union Square
        {"lat": 40.7265, "lng": -73.9815},  # East Village
        {"lat": 40.7150, "lng": -73.9843},  # Lower East Side
    ],
    "R2": [
        {"lat": 40.7580, "lng": -73.9855},  # Times Square
        {"lat": 40.7527, "lng": -73.9772},  # Grand Central
        {"lat": 40.7488, "lng": -73.9680},  # Tudor City
        {"lat": 40.7320, "lng": -73.9784},  # Stuyvesant Town
        {"lat": 40.7300, "lng": -73.9906},  # Astor Place
        {"lat": 40.7352, "lng": -74.0007},  # West Village
    ],
    "R3": [
        {"lat": 40.7128, "lng": -74.0060},  # City Hall
        {"lat": 40.7158, "lng": -73.9970},  # Chinatown
        {"lat": 40.7191, "lng": -73.9973},  # Little Italy
        {"lat": 40.7233, "lng": -73.9997},  # SoHo
        {"lat": 40.7465, "lng": -74.0014},  # Chelsea
        {"lat": 40.7638, "lng": -73.9918},  # Hell's Kitchen
        {"lat": 40.7725, "lng": -73.9835},  # Lincoln Center
    ],
}


def haversine(lat1, lng1, lat2, lng2):
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def interpolate_position(stop_a, stop_b, t):
    """Interpolate between two stops at progress t ∈ [0, 1]."""
    lat = stop_a["lat"] + (stop_b["lat"] - stop_a["lat"]) * t
    lng = stop_a["lng"] + (stop_b["lng"] - stop_a["lng"]) * t
    return lat, lng


def calculate_heading(lat1, lng1, lat2, lng2):
    """Calculate compass heading in degrees between two points."""
    dlng = math.radians(lng2 - lng1)
    lat1_r = math.radians(lat1)
    lat2_r = math.radians(lat2)
    y = math.sin(dlng) * math.cos(lat2_r)
    x = math.cos(lat1_r) * math.sin(lat2_r) - math.sin(lat1_r) * math.cos(lat2_r) * math.cos(dlng)
    heading = math.degrees(math.atan2(y, x))
    return (heading + 360) % 360


def get_traffic_index(hour):
    """Time-dependent traffic: 0 (none) to 10 (heavy)."""
    if 7 <= hour <= 9 or 17 <= hour <= 19:
        return np.random.uniform(7, 10)
    elif 10 <= hour <= 16:
        return np.random.uniform(3, 6)
    else:
        return np.random.uniform(0, 3)


def get_weather():
    return int(np.random.choice([0, 1, 2], p=[0.7, 0.2, 0.1]))


def calculate_delay(traffic, weather):
    return round(max(0, traffic * 1.5 + weather * 5 + np.random.normal(0, 2)), 2)


def simulate_gps_movement(route_stops, num_points, start_time, gps_noise_meters=8):
    """
    Simulate realistic GPS observations along a route.

    The bus travels between stops, stopping ~30s at each one.
    GPS noise is added to simulate real phone GPS accuracy.
    """
    observations = []
    current_time = start_time
    segment_idx = 0

    while len(observations) < num_points and segment_idx < len(route_stops) - 1:
        stop_a = route_stops[segment_idx]
        stop_b = route_stops[segment_idx + 1]

        seg_distance = haversine(stop_a["lat"], stop_a["lng"], stop_b["lat"], stop_b["lng"])
        base_speed_kmh = np.random.uniform(15, 35)  # City bus speed
        seg_duration_s = (seg_distance / 1000) / base_speed_kmh * 3600

        # Generate 3-6 observations per segment
        obs_in_segment = np.random.randint(3, 7)
        for j in range(obs_in_segment):
            if len(observations) >= num_points:
                break

            t = j / obs_in_segment
            lat, lng = interpolate_position(stop_a, stop_b, t)

            # Add GPS noise (~8m standard deviation, typical for phones)
            lat += np.random.normal(0, gps_noise_meters / 111_000)
            lng += np.random.normal(0, gps_noise_meters / (111_000 * math.cos(math.radians(lat))))

            # Speed with some variation
            speed = max(0, base_speed_kmh + np.random.normal(0, 5))

            # Accuracy varies (phone GPS quality)
            accuracy = abs(np.random.normal(15, 8))

            observations.append({
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "speed": round(speed, 2),
                "accuracy": round(accuracy, 1),
                "timestamp": current_time,
            })

            # Advance time between observations (3-8 seconds)
            current_time += timedelta(seconds=np.random.uniform(3, 8))

        # Add dwell time at stop
        current_time += timedelta(seconds=np.random.uniform(20, 45))
        segment_idx += 1

    return observations


def generate_bus_data(num_records=3000):
    """Generate complete bus GPS telemetry dataset."""
    np.random.seed(42)
    random.seed(42)

    data = []
    buses_per_route = 3
    start_time = datetime(2024, 1, 1, 6, 0, 0)
    current_time = start_time

    for route_id, stops in ROUTES.items():
        for bus_num in range(1, buses_per_route + 1):
            bus_id = f"{route_id}_B{bus_num}"
            records_per_bus = num_records // (len(ROUTES) * buses_per_route)
            bus_records_collected = 0

            day_start = current_time

            while bus_records_collected < records_per_bus:
                hour = current_time.hour
                if hour >= 22 or hour < 6:
                    current_time = current_time.replace(hour=6, minute=0) + timedelta(days=1)
                    continue

                traffic = get_traffic_index(current_time.hour)
                weather = get_weather()
                delay = calculate_delay(traffic, weather)

                base_time = np.random.uniform(10, 15)
                actual_time_to_next_stop = round(base_time + delay, 2)

                trip_observations = simulate_gps_movement(
                    stops, 100, current_time
                )

                for obs in trip_observations:
                    if bus_records_collected >= records_per_bus:
                        break
                    data.append({
                        "bus_id": bus_id,
                        "route_id": route_id,
                        "latitude": obs["lat"],
                        "longitude": obs["lng"],
                        "timestamp": obs["timestamp"].strftime("%Y-%m-%d %H:%M:%S"),
                        "speed": obs["speed"],
                        "accuracy": obs["accuracy"],
                        "traffic_index": round(traffic, 2),
                        "weather_condition": weather,
                        "delay_minutes": delay,
                        "heading": round(random.uniform(0, 360), 1),
                        "actual_time_to_next_stop": actual_time_to_next_stop,
                    })
                    bus_records_collected += 1

                # Gap between trips
                current_time += timedelta(minutes=np.random.randint(20, 40))

            # After finishing this bus, advance to next bus
            current_time = day_start + timedelta(hours=1)

    df = pd.DataFrame(data[:num_records])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(["bus_id", "timestamp"]).reset_index(drop=True)
    return df


if __name__ == "__main__":
    num = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    output_path = os.path.join(os.path.dirname(__file__), "bus_data.csv")

    print(f"Generating {num} GPS telemetry records...")
    df = generate_bus_data(num)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    df.to_csv(output_path, index=False)
    print(f"Saved {len(df)} records to {output_path}")

    # Summary
    print(f"\nSummary:")
    print(f"  Buses: {df['bus_id'].nunique()}")
    print(f"  Routes: {df['route_id'].nunique()}")
    print(f"  Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")
    print(f"  Columns: {list(df.columns)}")
