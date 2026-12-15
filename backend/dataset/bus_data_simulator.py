import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta
import os

def generate_bus_data(num_records=5000):
    np.random.seed(42)
    random.seed(42)

    data = []
    
    # Define some routes and buses
    routes = ['R1', 'R2', 'R3']
    buses_per_route = 3
    buses = {route: [f"{route}_B{i}" for i in range(1, buses_per_route+1)] for route in routes}
    
    start_time = datetime(2024, 1, 1, 6, 0, 0) # Start at 6 AM
    
    # Helper functions
    def get_traffic_index(hour):
        # 0 (no traffic) to 10 (heavy traffic)
        if 7 <= hour <= 9 or 17 <= hour <= 19:
            return np.random.uniform(7, 10) # Peak hours
        elif 10 <= hour <= 16:
            return np.random.uniform(3, 6) # Mid-day
        else:
            return np.random.uniform(0, 3) # Off-peak
            
    def get_weather():
        # Clear(0), Rain(1), Heavy Rain / Snow (2)
        p = [0.7, 0.2, 0.1]
        return np.random.choice([0, 1, 2], p=p)

    def calculate_delay(traffic, weather):
        base_delay = traffic * 1.5
        weather_delay = weather * 5
        random_factor = np.random.normal(0, 2)
        total_delay = max(0, base_delay + weather_delay + random_factor)
        return round(total_delay, 2)

    print("Generating synthetic bus data...")
    for route in routes:
        for bus in buses[route]:
            current_time = start_time
            # Simulate a month of data for each bus
            for _ in range(num_records // (len(routes) * buses_per_route)):
                hour = current_time.hour
                
                # Advance time by 10 to 15 minutes between stops
                minutes_to_next_stop = random.randint(10, 15)
                current_time += timedelta(minutes=minutes_to_next_stop)
                
                traffic = get_traffic_index(current_time.hour)
                weather = get_weather()
                delay = calculate_delay(traffic, weather)
                
                # We need to simulate the arrival time to next stop
                # Actual time taken = base time + delay
                actual_minutes_taken = minutes_to_next_stop + delay
                
                data.append({
                    'timestamp': current_time.strftime('%Y-%m-%d %H:%M:%S'),
                    'bus_id': bus,
                    'route_id': route,
                    'latitude': round(np.random.uniform(40.7, 40.8), 6),
                    'longitude': round(np.random.uniform(-74.0, -73.9), 6),
                    'speed': round(max(0, 40 - traffic * 3 + np.random.normal(0, 5)), 2), # km/h
                    'traffic_index': round(traffic, 2),
                    'weather_condition': weather,
                    'delay_minutes': delay,
                    'actual_time_to_next_stop': round(actual_minutes_taken, 2) # Target variable
                })
                
                # Reset to next day 6 AM if past 10 PM
                if current_time.hour >= 22:
                    current_time = current_time.replace(hour=6, minute=0, second=0) + timedelta(days=1)
                    
    df = pd.DataFrame(data)
    
    # Sort by bus and timestamp
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.sort_values(by=['bus_id', 'timestamp']).reset_index(drop=True)
    
    # Save to CSV
    os.makedirs(os.path.dirname('dataset/'), exist_ok=True)
    output_path = 'dataset/bus_data.csv'
    df.to_csv(output_path, index=False)
    print(f"Dataset saved to {output_path} with {len(df)} records.")

if __name__ == "__main__":
    generate_bus_data()
