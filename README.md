# Private Bus Tracking + ETA System with ML Fallback

A real-time GPS bus tracking application that uses the driver's smartphone as the telemetry device. When GPS signals fail, the system automatically switches to ML-predicted positions using a trained LSTM model and historical speed data.

## Problem

Private bus passengers often don't know:
- Where the bus currently is
- Whether the bus is operating
- When it will reach their stop
- Whether GPS data is live or estimated

Installing dedicated GPS hardware in every private bus is expensive. This system uses the driver's smartphone as a low-cost alternative.

## Solution

The driver's phone uses the browser **Geolocation API** (`navigator.geolocation.watchPosition()`) to continuously send GPS coordinates to the backend. Passengers see live positions on an interactive map. If GPS fails (tunnel, dead zone, app backgrounded), the system automatically switches to **prediction mode** using historical speed data and a trained PyTorch LSTM model.

## Architecture

```
┌─────────────────┐
│   Driver Phone   │  Browser Geolocation API
│  (GPS Device)    │  navigator.geolocation.watchPosition()
└────────┬────────┘
         │ POST /api/telemetry
         ▼
┌─────────────────┐
│  GPS Validation  │  Coordinate range, speed, accuracy, jump detection
│  & Storage       │
└────────┬────────┘
         │
         ▼
┌─────────────────┐      ┌─────────────────┐
│  SQLite Database │◄────►│  WebSocket       │
│  (telemetry +    │      │  Broadcast       │
│   bus_status)    │      │  (Socket.IO)     │
└────────┬────────┘      └────────┬────────┘
         │                        │
         ▼                        ▼
┌─────────────────┐      ┌─────────────────┐
│  GPS Failure     │      │  Passenger Map   │
│  Detection       │      │  (React + Leaflet)│
│  (30s timeout)   │      │                  │
└────────┬────────┘      └─────────────────┘
         │
    ┌────┴────┐
    │         │
    ▼         ▼
 GPS OK   GPS LOST
    │         │
    ▼         ▼
 GPS Mode  Predicted Mode
             │
             ▼
┌─────────────────┐
│  LSTM Model /    │
│  Speed Stats     │
│  Fallback        │
└─────────────────┘
```

## GPS Data Flow

```
1. Driver opens app → selects bus → starts trip
2. App requests GPS permission → navigator.geolocation.watchPosition()
3. Every 3 seconds: app sends {lat, lng, speed, accuracy, heading, timestamp}
4. Backend validates: coordinate range, impossible speed, GPS jumps
5. Valid GPS → stored in SQLite → bus status = GPS_ACTIVE
6. WebSocket broadcasts position to all connected passengers
7. Passenger map updates bus marker in real-time
8. If no GPS for 30 seconds → bus status = PREDICTED
9. LSTM model predicts position using last 10 observations
10. When GPS resumes → automatic recovery to GPS_ACTIVE
```

## User Roles

### Driver
- Logs in with driver ID
- Sees assigned buses
- Selects bus and route
- Starts trip → GPS tracking begins automatically
- Sees GPS status (Active, Weak, Denied)
- Ends trip when reaching destination

### Passenger
- Views all active buses on a live map
- Searches by bus ID or route
- Sees real-time position, speed, and tracking mode
- Selects a bus to see detailed ETA
- Clearly sees whether ETA is from **Live GPS** or **Prediction**

## Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **ML Framework** | PyTorch | 2-layer LSTM for arrival time prediction |
| **Backend API** | Flask + Flask-SocketIO | REST API + WebSocket real-time |
| **Database** | SQLite | GPS telemetry + bus status + trips |
| **Frontend** | React 19 + Vite | Driver dashboard + passenger view |
| **Map** | Leaflet + OpenStreetMap | Interactive bus tracking map |
| **Real-time** | Socket.IO | WebSocket position broadcasting |
| **GPS** | Browser Geolocation API | Real device GPS from driver's phone |
| **Data Pipeline** | Pandas + NumPy + scikit-learn | Preprocessing, scaling, sequences |

## Database Schema

```sql
-- Users (drivers and passengers)
users (id, name, role, phone, created_at)

-- Buses
buses (bus_id, route_id, plate_number, capacity, is_active)

-- Routes with stops
routes (route_id, name, origin, destination, total_distance_m)
bus_stops (stop_id, route_id, name, latitude, longitude, stop_order)

-- Trip management
trips (trip_id, bus_id, driver_id, route_id, state, started_at, ended_at)
driver_assignments (driver_id, bus_id, route_id, assigned_at, is_active)

-- GPS telemetry
gps_telemetry (id, bus_id, driver_id, trip_id, route_id, latitude, longitude,
               timestamp, speed, accuracy, heading, is_valid, validation_errors)

-- Real-time bus status
bus_status (bus_id, trip_id, route_id, driver_id, latitude, longitude,
            mode, last_gps_timestamp, speed, accuracy, heading)

-- Historical speed statistics
speed_stats (segment_id, route_id, avg_speed, median_speed, observation_count)
```

## API Endpoints

### Driver APIs

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/driver/login` | Driver login |
| POST | `/api/trip/start` | Start a new trip |
| POST | `/api/trip/end` | End active trip |
| POST | `/api/telemetry` | Send GPS telemetry (from phone) |

### Passenger APIs

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/buses` | All active buses with status + ETA |
| GET | `/api/buses/<bus_id>` | Single bus with full details |
| GET | `/api/buses/<bus_id>/position` | Hybrid position (GPS or predicted) |
| GET | `/api/buses/<bus_id>/eta` | ETA to next stop and destination |
| GET | `/api/etas` | ETAs for all active buses |
| GET | `/api/routes` | All routes with stops |
| GET | `/api/routes/<route_id>` | Route detail with speed stats |

### Demo / Simulation

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/simulate/gps-failure` | Simulate GPS signal loss |
| POST | `/api/simulate/gps-recovery` | Enable GPS recovery |
| POST | `/api/simulate/run` | Run GPS simulator along route |

### System

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| GET | `/api/config` | System configuration |

### WebSocket Events

| Event | Direction | Description |
|-------|-----------|-------------|
| `telemetry_update` | Server → Client | New GPS from any bus |
| `bus_status_update` | Server → Client | Bus mode change |
| `position_update` | Server → Client | Position broadcast |
| `initial_bus_statuses` | Server → Client | All bus states on connect |

## GPS Failure Detection

Configurable timeout (default: 30 seconds):

```
if no GPS update for 30 seconds:
    mode = GPS_STALE → PREDICTED
    use LSTM or speed-based prediction
else:
    mode = GPS_ACTIVE
    use actual GPS position
```

The system explicitly exposes tracking state:
- **GPS_ACTIVE** — Live device GPS
- **GPS_STALE** — GPS timeout detected
- **PREDICTED** — Using ML/historical fallback
- **OFFLINE** — Trip ended

## LSTM Model Architecture

```
BusLSTM (PyTorch)
├── LSTM Layer 1: 64 units, return_sequences=True, dropout=0.2
├── LSTM Layer 2: 64 units, return_sequences=False, dropout=0.2
├── Dense Layer: 32 units, ReLU activation
└── Output Layer: 1 unit, Linear (regression)

Input:  (batch, 10 timesteps, 6 features)
Output: (batch, 1) predicted minutes to next stop
```

**Features:** latitude, longitude, speed, traffic_index, weather_condition, delay_minutes

**Training:** 2-layer LSTM with early stopping, trained on synthetic GPS data with R² ≈ 0.65

**Fallback:** When LSTM is unavailable, uses historical segment median speeds.

## How to Run

### 1. Backend Setup

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Generate Data & Train Model (optional — weights included)

```bash
python dataset/gps_simulator.py     # Generate GPS training data
python model/preprocess.py          # Create sequences + scalers
python model/train.py               # Train LSTM model
```

### 3. Start Backend

```bash
python api/app.py
# Runs on http://127.0.0.1:5001
```

### 4. Start Frontend

```bash
cd frontend
npm install
npm run dev
# Opens at http://localhost:5173
```

### 5. Docker

```bash
docker-compose up --build
```

## How to Test with Real Phone GPS

1. Start backend and frontend
2. Open `http://localhost:5173` on your phone's browser
3. Select **Driver** → choose a driver account
4. Select bus and route → tap **Start Trip**
5. Allow GPS permission when prompted
6. The app sends GPS coordinates every 3 seconds
7. Open `http://localhost:5173` on a laptop as passenger
8. See the bus moving on the map in real-time

**Note:** The browser Geolocation API requires HTTPS in production. For local development, `localhost` is treated as secure.

## How to Test with GPS Simulator (Demo)

```bash
# Option A: From the passenger UI, use "Demo Controls"
# Option B: Via API
curl -X POST http://localhost:5001/api/simulate/run \
  -H "Content-Type: application/json" \
  -d '{"bus_id": "KL-07-AB-1234"}'
```

## Demo: GPS → Prediction → Recovery

### Via API

```bash
# 1. Start trip
curl -X POST http://localhost:5001/api/trip/start \
  -H "Content-Type: application/json" \
  -d '{"bus_id":"KL-07-AB-1234","driver_id":"driver_1","route_id":"KCH-ALV"}'

# 2. Send GPS telemetry
curl -X POST http://localhost:5001/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{"bus_id":"KL-07-AB-1234","driver_id":"driver_1","latitude":9.9312,"longitude":76.2673,"timestamp":"2024-01-15T10:00:00Z","speed":25,"accuracy":12,"heading":45,"route_id":"KCH-ALV"}'

# 3. Check GPS_ACTIVE
curl http://localhost:5001/api/buses/KL-07-AB-1234/position

# 4. Simulate GPS failure
curl -X POST http://localhost:5001/api/simulate/gps-failure \
  -H "Content-Type: application/json" -d '{"bus_id":"KL-07-AB-1234"}'

# 5. Check PREDICTED mode
curl http://localhost:5001/api/buses/KL-07-AB-1234/position

# 6. Send new GPS → recovery
curl -X POST http://localhost:5001/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{"bus_id":"KL-07-AB-1234","driver_id":"driver_1","latitude":9.9320,"longitude":76.2680,"timestamp":"2024-01-15T10:05:00Z","speed":27,"accuracy":10,"heading":46,"route_id":"KCH-ALV"}'

# 7. Check back to GPS_ACTIVE
curl http://localhost:5001/api/buses/KL-07-AB-1234/position
```

## GPS Data Validation

Every incoming GPS point is validated against:

| Check | Description |
|-------|-------------|
| Coordinate range | Latitude (-90 to 90), Longitude (-180 to 180) |
| Timestamp format | Valid ISO 8601 with timezone support |
| Timestamp sanity | Not too far in future (>1hr) or past (>1yr) |
| Speed range | 0 to 120 km/h |
| Accuracy threshold | GPS accuracy ≤ 50m |
| Duplicate timestamps | Reject if same as previous observation |
| GPS jump detection | Max 5000m between consecutive points |
| Implied speed | Implied speed from GPS jump ≤ 120 km/h |

Invalid observations are stored with `is_valid=0` for audit trail.

## Route Definitions

Three routes in Kochi, Kerala:

| Route | Name | Stops | Distance |
|-------|------|-------|----------|
| KCH-ALV | Kochi → Aluva | 7 | ~22 km |
| KCH-ERN | Kochi → Ernakulam | 6 | ~13 km |
| KCH-KKD | Kochi → Kakkanad | 6 | ~11 km |

## Folder Structure

```
├── backend/
│   ├── api/app.py              # Flask API + WebSocket server
│   ├── model/
│   │   ├── train.py            # PyTorch LSTM training
│   │   ├── preprocess.py       # Data preprocessing pipeline
│   │   └── weights/            # Saved model, scalers
│   ├── dataset/
│   │   ├── gps_simulator.py    # Realistic GPS telemetry generator
│   │   └── bus_data_simulator.py
│   ├── config.py               # All configuration constants
│   ├── db.py                   # SQLite database layer
│   ├── routes.py               # Bus route definitions
│   ├── data_validation.py      # GPS data quality checks
│   ├── speed_analyzer.py       # Historical speed analysis
│   ├── prediction_model.py     # LSTM fallback prediction
│   ├── eta_calculator.py       # ETA calculation
│   ├── trip_manager.py         # Trip lifecycle management
│   ├── gps_simulator.py        # Demo GPS simulator
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.jsx             # Role selection + routing
│   │   ├── components/
│   │   │   ├── DriverDashboard.jsx  # Driver UI + geolocation
│   │   │   ├── PassengerView.jsx    # Passenger map + ETA
│   │   │   ├── BusMap.jsx           # Leaflet map
│   │   │   ├── BusPanel.jsx         # Bus status cards
│   │   │   └── SimulationControls.jsx
│   │   └── index.css
│   └── package.json
├── docker-compose.yml
└── README.md
```

## Limitations

- **GPS accuracy:** Phone GPS has ~10-30m error; urban canyons and indoor areas make it worse
- **Prediction accuracy:** LSTM trained on synthetic data; real-world accuracy depends on training data volume
- **Prediction horizon:** Best within 30-60 seconds of GPS loss; degrades over time
- **Browser GPS:** Requires HTTPS in production; may not work when app is backgrounded on some phones
- **Network:** Requires connectivity to send GPS data to backend
- **Synthetic data:** Training data is simulated; production use requires real bus telemetry collection

## Technologies Actually Used

- Python 3.12, Flask, Flask-SocketIO, Flask-CORS
- PyTorch 2.x
- SQLite3 (built-in)
- React 19, Vite 7, Leaflet, Socket.IO client
- Pandas, NumPy, scikit-learn, matplotlib
- Docker, Docker Compose
