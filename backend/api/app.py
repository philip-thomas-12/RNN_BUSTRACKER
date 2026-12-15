"""
Flask REST API + WebSocket Server for Private Bus Tracking + ETA System.

ARCHITECTURE:
    Driver Phone (Geolocation API)
        → POST /api/telemetry
        → Validation
        → Database
        → WebSocket broadcast
        → Passenger Map

ENDPOINTS:

    DRIVER APIs:
        POST /api/driver/login            — Driver login
        POST /api/trip/start              — Start a trip
        POST /api/trip/end                — End a trip
        POST /api/telemetry               — Send GPS telemetry (driver phone)

    PASSENGER APIs:
        GET  /api/buses                   — All active buses with status
        GET  /api/buses/<bus_id>          — Single bus details
        GET  /api/buses/<bus_id>/position — Hybrid position (GPS or predicted)
        GET  /api/buses/<bus_id>/eta      — ETA calculation
        GET  /api/routes                  — All routes
        GET  /api/routes/<route_id>       — Route details with stops

    SIMULATION (demo only):
        POST /api/simulate/gps-failure    — Simulate GPS loss
        POST /api/simulate/gps-recovery   — Restore GPS
        POST /api/simulate/run            — Run GPS simulator

    SYSTEM:
        GET  /health                      — Health check
        GET  /api/config                  — System configuration

    WEBSOCKET:
        'connect'             — Client connects
        'telemetry_update'    — New GPS from any bus
        'bus_status_update'   — Bus mode change
        'position_update'     — Position broadcast to passengers
"""

import os
import sys
import json
import time as time_module
from datetime import datetime, timezone

from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO, emit

import numpy as np

# ── Add backend root to path for module imports ────────────────────────────────
BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

import db
import routes as route_defs
from data_validation import validate_gps_point
from speed_analyzer import calculate_segment_speeds, get_segment_prediction_context
from eta_calculator import calculate_eta, calculate_all_bus_etas
import trip_manager
import prediction_model
from bus_cache import bus_cache
from gps_monitor import GPSStalenessMonitor
from config import (
    GPS_TIMEOUT_SECONDS, GPS_STALE_THRESHOLD_SECONDS,
    MODE_GPS_ACTIVE, MODE_GPS_STALE, MODE_PREDICTED,
    DEFAULT_PORT, SEQ_LENGTH, FEATURES,
    ETA_DEFAULT_SPEED_KMH
)

# ── Flask + SocketIO Setup ─────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# ── Background GPS Staleness Monitor ─────────────────────────────────────────
gps_monitor = GPSStalenessMonitor(bus_cache, socketio, check_interval=5)

# ── Original Predictions DB (preserved) ────────────────────────────────────────
PRED_DB_PATH = os.path.join(BACKEND_ROOT, 'predictions.db')


def init_predictions_db():
    """Initialize the original predictions database table (backward compat)."""
    import sqlite3
    conn = sqlite3.connect(PRED_DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            input_data TEXT NOT NULL,
            predicted_minutes REAL NOT NULL,
            traffic_index REAL,
            weather_condition INTEGER,
            processing_time_ms REAL
        )
    ''')
    conn.commit()
    conn.close()


def log_prediction(input_data, predicted_minutes, traffic_index, weather_condition, processing_time_ms):
    import sqlite3
    conn = sqlite3.connect(PRED_DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO predictions
        (timestamp, input_data, predicted_minutes, traffic_index, weather_condition, processing_time_ms)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        datetime.utcnow().isoformat(),
        json.dumps(input_data),
        predicted_minutes,
        traffic_index,
        weather_condition,
        processing_time_ms
    ))
    conn.commit()
    pred_id = cursor.lastrowid
    conn.close()
    return pred_id


def get_predictions(limit=20):
    import sqlite3
    conn = sqlite3.connect(PRED_DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, timestamp, predicted_minutes, traffic_index,
               weather_condition, processing_time_ms
        FROM predictions ORDER BY id DESC LIMIT ?
    ''', (limit,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


# ── Original LSTM Model Loading ────────────────────────────────────────────────
orig_model = None
orig_scaler_X = None
orig_scaler_y = None
orig_model_loaded = False


def load_original_model():
    global orig_model, orig_scaler_X, orig_scaler_y, orig_model_loaded
    import joblib
    import sys
    model_code_dir = os.path.join(BACKEND_ROOT, 'model')
    if model_code_dir not in sys.path:
        sys.path.insert(0, model_code_dir)
    from torch_model import load_model as load_torch_model
    model_path = os.path.join(BACKEND_ROOT, 'model', 'weights', 'bus_lstm_model.pt')
    scaler_X_path = os.path.join(BACKEND_ROOT, 'model', 'weights', 'scaler_X.save')
    scaler_y_path = os.path.join(BACKEND_ROOT, 'model', 'weights', 'scaler_y.save')
    try:
        orig_model = load_torch_model(model_path)
        orig_scaler_X = joblib.load(scaler_X_path)
        orig_scaler_y = joblib.load(scaler_y_path)
        orig_model_loaded = True
        print(f"[Original Model] Loaded: {model_path}")
    except Exception as e:
        print(f"[Original Model] Could not load: {e}")
        orig_model_loaded = False


def run_prediction(history):
    import time
    start = time.time()
    input_data = [[step.get(f, 0.0) for f in FEATURES] for step in history]
    import torch
    input_scaled = orig_scaler_X.transform(input_data)
    input_tensor = torch.from_numpy(np.array([input_scaled], dtype=np.float32))
    orig_model.eval()
    with torch.no_grad():
        prediction_scaled = orig_model(input_tensor).numpy().reshape(-1, 1)
    prediction = orig_scaler_y.inverse_transform(prediction_scaled)[0][0]
    elapsed_ms = round((time.time() - start) * 1000, 2)
    return {
        'predicted_arrival_minutes': round(float(prediction), 2),
        'processing_time_ms': elapsed_ms,
    }


# ══════════════════════════════════════════════════════════════════════════════
# SYSTEM ENDPOINTS
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'healthy',
        'model_loaded': orig_model_loaded,
        'fallback_model_loaded': prediction_model.is_model_available(),
        'database': os.path.exists(db.DB_PATH),
        'timestamp': datetime.utcnow().isoformat(),
    })


@app.route('/api/config', methods=['GET'])
def get_config():
    return jsonify({
        'gps_timeout_seconds': GPS_TIMEOUT_SECONDS,
        'gps_stale_threshold_seconds': GPS_STALE_THRESHOLD_SECONDS,
        'seq_length': SEQ_LENGTH,
        'features': FEATURES,
        'routes': {k: v['name'] for k, v in route_defs.ROUTES.items()},
        'mode_labels': {
            MODE_GPS_ACTIVE: '🟢 GPS Active',
            MODE_GPS_STALE: '🟠 GPS Stale',
            MODE_PREDICTED: '🔴 Predicted',
        },
    })


# ══════════════════════════════════════════════════════════════════════════════
# DRIVER APIs
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/driver/login', methods=['POST'])
def driver_login():
    """
    POST /api/driver/login
    Body: { "driver_id": "driver_1" }
    """
    data = request.json
    if not data or 'driver_id' not in data:
        return jsonify({'error': 'driver_id required'}), 400

    driver = db.get_user(data['driver_id'])
    if not driver:
        return jsonify({'error': 'Driver not found'}), 404

    if driver['role'] != 'driver':
        return jsonify({'error': 'Not a driver account'}), 403

    buses = db.get_driver_buses(data['driver_id'])
    active_trip = db.get_active_trip_for_driver(data['driver_id'])

    return jsonify({
        'driver': driver,
        'assigned_buses': buses,
        'active_trip': active_trip,
    })


@app.route('/api/trip/start', methods=['POST'])
def start_trip():
    """
    POST /api/trip/start
    Body: { "bus_id": "KL-07-AB-1234", "driver_id": "driver_1", "route_id": "KCH-ALV" }
    """
    data = request.json
    if not data:
        return jsonify({'error': 'Request body required'}), 400

    required = ['bus_id', 'driver_id', 'route_id']
    for field in required:
        if field not in data:
            return jsonify({'error': f'Missing required field: {field}'}), 400

    result = trip_manager.create_and_start_trip(
        bus_id=data['bus_id'],
        driver_id=data['driver_id'],
        route_id=data['route_id'],
    )

    if result['success']:
        socketio.emit('trip_started', {
            'bus_id': data['bus_id'],
            'driver_id': data['driver_id'],
            'route_id': data['route_id'],
            'trip': result['trip'],
        })
        return jsonify(result), 201
    else:
        return jsonify(result), 400


@app.route('/api/trip/end', methods=['POST'])
def end_trip():
    """
    POST /api/trip/end
    Body: { "bus_id": "KL-07-AB-1234", "driver_id": "driver_1" }
    """
    data = request.json
    if not data or 'bus_id' not in data:
        return jsonify({'error': 'bus_id required'}), 400

    result = trip_manager.end_active_trip(
        bus_id=data['bus_id'],
        driver_id=data.get('driver_id'),
    )

    if result['success']:
        # Update bus status to offline
        db.update_bus_status_mode(data['bus_id'], "OFFLINE")

        socketio.emit('trip_ended', {
            'bus_id': data['bus_id'],
            'trip': result['trip'],
        })
        return jsonify(result)
    else:
        return jsonify(result), 400


# ══════════════════════════════════════════════════════════════════════════════
# GPS TELEMETRY API (DRIVER PHONE → BACKEND)
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/telemetry', methods=['POST'])
def receive_telemetry():
    """
    POST /api/telemetry
    Receive GPS telemetry from driver phone.

    Body: {
        "bus_id": "...",
        "driver_id": "...",
        "latitude": ...,
        "longitude": ...,
        "timestamp": "...",
        "speed": ...,
        "accuracy": ...,
        "heading": ...
    }
    """
    data = request.json
    if not data:
        return jsonify({'error': 'Request body required'}), 400

    # Validate required fields
    for field in ['bus_id', 'latitude', 'longitude', 'timestamp']:
        if field not in data:
            return jsonify({'error': f'Missing required field: {field}'}), 400

    bus_id = data['bus_id']
    driver_id = data.get('driver_id')

    # ── Validate driver-bus-trip relationship ──────────────────────────────────
    if driver_id:
        # Check if driver is assigned to this bus
        driver_buses = db.get_driver_buses(driver_id)
        assigned_bus_ids = [b['bus_id'] for b in driver_buses]
        if assigned_bus_ids and bus_id not in assigned_bus_ids:
            return jsonify({
                'error': f'Driver {driver_id} is not assigned to bus {bus_id}',
                'accepted': False,
            }), 403

    # Get active trip
    active_trip = db.get_active_trip_for_bus(bus_id)
    trip_id = active_trip['trip_id'] if active_trip else None
    route_id = data.get('route_id') or (active_trip['route_id'] if active_trip else None)

    # ── Get previous point for jump detection ──────────────────────────────────
    prev_point = db.get_latest_valid_telemetry(bus_id)

    # ── Validate ───────────────────────────────────────────────────────────────
    errors = validate_gps_point(data, prev_point)
    is_valid = len(errors) == 0

    if not is_valid:
        row_id = db.store_telemetry(
            bus_id=bus_id, route_id=route_id or '',
            latitude=data.get('latitude', 0),
            longitude=data.get('longitude', 0),
            timestamp=data.get('timestamp', datetime.now(timezone.utc).isoformat()),
            driver_id=driver_id, trip_id=trip_id,
            speed=data.get('speed'), accuracy=data.get('accuracy'),
            heading=data.get('heading'),
            is_valid=0, validation_errors=json.dumps(errors),
        )
        return jsonify({'accepted': False, 'errors': errors, 'row_id': row_id}), 400

    # ── Store valid observation ────────────────────────────────────────────────
    ts_str = data.get('timestamp', datetime.now(timezone.utc).isoformat())
    if isinstance(ts_str, datetime):
        ts_str = ts_str.isoformat()

    row_id = db.store_telemetry(
        bus_id=bus_id, route_id=route_id or '',
        latitude=data['latitude'], longitude=data['longitude'],
        timestamp=ts_str, driver_id=driver_id, trip_id=trip_id,
        speed=data.get('speed'), accuracy=data.get('accuracy'),
        heading=data.get('heading'), is_valid=1,
    )

    # ── Update bus status → GPS_ACTIVE ─────────────────────────────────────────
    db.update_bus_status(
        bus_id=bus_id, route_id=route_id or '',
        latitude=data['latitude'], longitude=data['longitude'],
        mode=MODE_GPS_ACTIVE, last_gps_timestamp=ts_str,
        trip_id=trip_id, driver_id=driver_id,
        speed=data.get('speed'), accuracy=data.get('accuracy'),
        heading=data.get('heading'),
    )

    # ── Broadcast via WebSocket ────────────────────────────────────────────────
    position_data = {
        'bus_id': bus_id,
        'latitude': data['latitude'],
        'longitude': data['longitude'],
        'speed': data.get('speed'),
        'accuracy': data.get('accuracy'),
        'heading': data.get('heading'),
        'timestamp': ts_str,
        'mode': MODE_GPS_ACTIVE,
        'route_id': route_id,
        'driver_id': driver_id,
    }
    socketio.emit('telemetry_update', position_data)
    socketio.emit('position_update', position_data, namespace='/')

    return jsonify({
        'accepted': True,
        'row_id': row_id,
        'bus_id': bus_id,
        'mode': MODE_GPS_ACTIVE,
    }), 201


# ── Legacy endpoint (backward compat) ─────────────────────────────────────────

@app.route('/api/bus/<bus_id>/location', methods=['POST'])
def receive_gps_location(bus_id):
    """Legacy endpoint — wraps /api/telemetry with bus_id in URL."""
    data = request.json
    if not data:
        return jsonify({'error': 'Request body required'}), 400
    data['bus_id'] = bus_id

    # Forward to telemetry endpoint logic
    with app.test_request_context(json=data):
        request._cached_json = (data, data)
        return receive_telemetry()


# ══════════════════════════════════════════════════════════════════════════════
# PASSENGER APIs
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/buses', methods=['GET'])
def get_all_buses():
    """GET /api/buses — All active bus statuses with route info."""
    statuses = db.get_all_bus_statuses()
    enriched = []
    for status in statuses:
        bus_info = db.get_bus(status['bus_id'])
        route_info = route_defs.ROUTES.get(status.get('route_id', ''), {})
        eta = calculate_eta(status['bus_id']) if status.get('latitude') else None

        enriched.append({
            **status,
            'route_name': route_info.get('name', 'Unknown'),
            'origin': route_info.get('origin', 'Unknown'),
            'destination': route_info.get('destination', 'Unknown'),
            'eta': eta if eta and 'error' not in eta else None,
            'plate_number': bus_info.get('plate_number') if bus_info else None,
        })

    return jsonify({'buses': enriched})


@app.route('/api/buses/<bus_id>', methods=['GET'])
def get_bus(bus_id):
    """GET /api/buses/<bus_id> — Single bus with full details."""
    status = db.get_bus_status(bus_id)
    if not status:
        return jsonify({'error': f'Bus {bus_id} not found'}), 404

    bus_info = db.get_bus(bus_id)
    route_info = route_defs.ROUTES.get(status.get('route_id', ''), {})
    history = db.get_telemetry_history(bus_id, limit=30)
    eta = calculate_eta(bus_id) if status.get('latitude') else None
    active_trip = db.get_active_trip_for_bus(bus_id)

    return jsonify({
        'status': status,
        'bus': bus_info,
        'route_name': route_info.get('name', 'Unknown'),
        'origin': route_info.get('origin', 'Unknown'),
        'destination': route_info.get('destination', 'Unknown'),
        'history': history,
        'eta': eta if eta and 'error' not in eta else None,
        'active_trip': active_trip,
    })


@app.route('/api/buses/<bus_id>/position', methods=['GET'])
def get_bus_position(bus_id):
    """
    GET /api/buses/<bus_id>/position — Hybrid GPS/predicted position.
    """
    status = db.get_bus_status(bus_id)

    if status and status.get("mode") == MODE_GPS_ACTIVE:
        return jsonify({
            'bus_id': bus_id,
            'latitude': status['latitude'],
            'longitude': status['longitude'],
            'mode': MODE_GPS_ACTIVE,
            'last_gps_timestamp': status.get('last_gps_timestamp'),
            'speed': status.get('speed'),
            'accuracy': status.get('accuracy'),
        })

    # GPS is stale → run prediction
    route_id = status.get('route_id', '') if status else ''
    predicted = prediction_model.predict_next_position(bus_id, route_id)

    if predicted:
        return jsonify({
            'bus_id': bus_id,
            'latitude': predicted['latitude'],
            'longitude': predicted['longitude'],
            'mode': MODE_PREDICTED,
            'prediction_method': predicted.get('prediction_method', 'unknown'),
            'last_gps_timestamp': status.get('last_gps_timestamp') if status else None,
        })

    return jsonify({'error': f'No data for bus {bus_id}'}), 404


@app.route('/api/buses/<bus_id>/eta', methods=['GET'])
def get_bus_eta(bus_id):
    """GET /api/buses/<bus_id>/eta — ETA to next stop and destination."""
    eta = calculate_eta(bus_id)
    if 'error' in eta:
        return jsonify(eta), 404
    return jsonify(eta)


@app.route('/api/etas', methods=['GET'])
def get_all_etas():
    """GET /api/etas — ETAs for all active buses."""
    etas = calculate_all_bus_etas()
    return jsonify({'etas': etas})


# ── Routes API ────────────────────────────────────────────────────────────────

@app.route('/api/routes', methods=['GET'])
def get_all_routes():
    """GET /api/routes — All available routes with stop counts."""
    routes_list = []
    for route_id, route in route_defs.ROUTES.items():
        segments = route_defs.get_route_segments(route_id)
        total_dist = route_defs.get_route_total_distance(route_id)
        routes_list.append({
            'route_id': route_id,
            'name': route['name'],
            'origin': route['origin'],
            'destination': route['destination'],
            'stops': route['stops'],
            'total_stops': len(route['stops']),
            'total_distance_m': round(total_dist, 1),
            'total_segments': len(segments),
        })
    return jsonify({'routes': routes_list})


@app.route('/api/routes/<route_id>', methods=['GET'])
def get_route_detail(route_id):
    """GET /api/routes/<route_id> — Route details with segments and speed stats."""
    route = route_defs.ROUTES.get(route_id)
    if not route:
        return jsonify({'error': f'Route {route_id} not found'}), 404

    segments = route_defs.get_route_segments(route_id)
    total_dist = route_defs.get_route_total_distance(route_id)
    speed_stats = db.get_speed_stats_for_route(route_id)

    return jsonify({
        'route_id': route_id,
        'name': route['name'],
        'origin': route['origin'],
        'destination': route['destination'],
        'stops': route['stops'],
        'segments': segments,
        'total_distance_m': round(total_dist, 1),
        'speed_stats': speed_stats,
    })


# ── Speed Analysis ───────────────────────────────────────────────────────────

@app.route('/api/routes/<route_id>/speeds', methods=['GET'])
def get_route_speeds(route_id):
    """GET /api/routes/<route_id>/speeds — Historical speed statistics."""
    stats = calculate_segment_speeds(route_id)
    route_info = route_defs.ROUTES.get(route_id, {})
    return jsonify({
        'route_id': route_id,
        'route_name': route_info.get('name', 'Unknown'),
        'segments': stats,
        'total_segments': len(stats),
    })


# ══════════════════════════════════════════════════════════════════════════════
# GPS FAILURE SIMULATION
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/simulate/gps-failure', methods=['POST'])
def simulate_gps_failure():
    """POST /api/simulate/gps-failure — Simulate GPS signal loss."""
    data = request.json
    if not data or 'bus_id' not in data:
        return jsonify({'error': 'bus_id required'}), 400

    bus_id = data['bus_id']
    db.update_bus_status_mode(bus_id, MODE_GPS_STALE)

    socketio.emit('bus_status_update', {
        'bus_id': bus_id,
        'mode': MODE_GPS_STALE,
    })

    return jsonify({
        'message': f'GPS failure simulated for {bus_id}',
        'mode': MODE_GPS_STALE,
        'timeout_seconds': GPS_TIMEOUT_SECONDS,
    })


@app.route('/api/simulate/gps-recovery', methods=['POST'])
def simulate_gps_recovery():
    """POST /api/simulate/gps-recovery — Enable GPS recovery."""
    data = request.json
    if not data or 'bus_id' not in data:
        return jsonify({'error': 'bus_id required'}), 400

    return jsonify({
        'message': f'GPS recovery enabled for {data["bus_id"]}',
        'note': 'Send a new GPS update to restore GPS_ACTIVE',
    })


@app.route('/api/simulate/run', methods=['POST'])
def run_simulator():
    """POST /api/simulate/run — Start GPS simulator for demo."""
    data = request.json or {}
    bus_id = data.get('bus_id', DEMO_BUSES[0]['bus_id'] if DEMO_BUSES else None)

    if not bus_id:
        return jsonify({'error': 'bus_id required'}), 400

    # Find route for this bus
    bus_config = None
    for bc in DEMO_BUSES:
        if bc['bus_id'] == bus_id:
            bus_config = bc
            break

    if not bus_config:
        return jsonify({'error': f'No demo config for bus {bus_id}'}), 404

    from gps_simulator import GPSSimulator
    import threading

    sim = GPSSimulator(
        bus_id=bus_config['bus_id'],
        route_id=bus_config['route_id'],
    )

    def run_in_thread():
        sim.run_loop(interval_seconds=3)

    thread = threading.Thread(target=run_in_thread, daemon=True)
    thread.start()

    return jsonify({
        'message': f'Started simulation for {bus_id}',
        'route_id': bus_config['route_id'],
    })


from config import DEMO_BUSES


# ══════════════════════════════════════════════════════════════════════════════
# ORIGINAL PREDICTION ENDPOINTS (preserved)
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/predict', methods=['POST'])
def predict():
    if not orig_model_loaded:
        return jsonify({'error': 'Model not loaded. Run train.py first.'}), 503
    try:
        data = request.json
        if not data or 'history' not in data:
            return jsonify({'error': 'Missing "history" key.'}), 400
        history = data['history']
        if len(history) != SEQ_LENGTH:
            return jsonify({'error': f'Expected {SEQ_LENGTH} steps, got {len(history)}.'}), 400
        traffic_index = history[-1].get('traffic_index', 0)
        weather_condition = history[-1].get('weather_condition', 0)
        result = run_prediction(history)
        pred_id = log_prediction(
            input_data=history, predicted_minutes=result['predicted_arrival_minutes'],
            traffic_index=traffic_index, weather_condition=weather_condition,
            processing_time_ms=result['processing_time_ms']
        )
        response = {
            'predicted_arrival_minutes': result['predicted_arrival_minutes'],
            'processing_time_ms': result['processing_time_ms'],
            'id': pred_id,
        }
        socketio.emit('new_prediction', response)
        return jsonify(response)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/predictions', methods=['GET'])
def predictions():
    limit = min(request.args.get('limit', 20, type=int), 100)
    return jsonify({'predictions': get_predictions(limit)})


@app.route('/stats', methods=['GET'])
def stats():
    import sqlite3
    conn = sqlite3.connect(PRED_DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT COUNT(*), ROUND(AVG(predicted_minutes),2), ROUND(MIN(predicted_minutes),2),
               ROUND(MAX(predicted_minutes),2), ROUND(AVG(processing_time_ms),2),
               ROUND(AVG(traffic_index),2)
        FROM predictions
    ''')
    row = cursor.fetchone()
    conn.close()
    if row and row[0] > 0:
        return jsonify({
            'total_predictions': row[0],
            'avg_prediction_minutes': row[1],
            'min_prediction_minutes': row[2],
            'max_prediction_minutes': row[3],
            'avg_processing_time_ms': row[4],
            'avg_traffic_index': row[5],
        })
    return jsonify({'total_predictions': 0})


# ══════════════════════════════════════════════════════════════════════════════
# WEBSOCKET EVENT HANDLERS
# ══════════════════════════════════════════════════════════════════════════════

@socketio.on('connect')
def handle_connect():
    print("[WebSocket] Client connected")
    buses = db.get_all_bus_statuses()
    emit('initial_bus_statuses', {'buses': buses})


@socketio.on('disconnect')
def handle_disconnect():
    print("[WebSocket] Client disconnected")


@socketio.on('get_bus_position')
def handle_get_bus_position(data):
    """WebSocket: get hybrid position for a bus."""
    bus_id = data.get('bus_id')
    if not bus_id:
        emit('position_error', {'error': 'bus_id required'})
        return

    status = db.get_bus_status(bus_id)
    if not status:
        emit('position_error', {'error': f'Bus {bus_id} not found'})
        return

    # Check GPS staleness
    last_gps = status.get('last_gps_timestamp')
    is_stale = False
    if last_gps:
        try:
            last_gps_dt = datetime.fromisoformat(last_gps.replace('Z', '+00:00'))
            age_s = (datetime.now(timezone.utc) - last_gps_dt).total_seconds()
            is_stale = age_s > GPS_TIMEOUT_SECONDS
        except:
            pass

    if is_stale and status['mode'] != MODE_PREDICTED:
        db.update_bus_status_mode(bus_id, MODE_PREDICTED)

    mode = status['mode'] if not is_stale else MODE_PREDICTED

    if mode == MODE_GPS_ACTIVE:
        emit('bus_position', {
            'bus_id': bus_id,
            'latitude': status['latitude'],
            'longitude': status['longitude'],
            'mode': MODE_GPS_ACTIVE,
            'speed': status.get('speed'),
        })
    else:
        route_id = status.get('route_id', '')
        predicted = prediction_model.predict_next_position(bus_id, route_id)
        if predicted:
            emit('bus_position', {
                'bus_id': bus_id,
                'latitude': predicted['latitude'],
                'longitude': predicted['longitude'],
                'mode': MODE_PREDICTED,
                'prediction_method': predicted.get('prediction_method'),
            })


# ══════════════════════════════════════════════════════════════════════════════
# ROUTE SEARCH & NEAREST STOP
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/stops/nearest', methods=['GET'])
def nearest_stop():
    """GET /api/stops/nearest?lat=...&lng=...&limit=5 — Find nearest bus stops."""
    lat = request.args.get('lat', type=float)
    lng = request.args.get('lng', type=float)
    limit = request.args.get('limit', 5, type=int)

    if lat is None or lng is None:
        return jsonify({'error': 'lat and lng required'}), 400

    all_stops = []
    for route_id, route in route_defs.ROUTES.items():
        for stop in route['stops']:
            dist = route_defs.haversine_distance(lat, lng, stop['lat'], stop['lng'])
            all_stops.append({
                'stop_id': stop['id'],
                'name': stop['name'],
                'lat': stop['lat'],
                'lng': stop['lng'],
                'route_id': route_id,
                'route_name': route['name'],
                'distance_m': round(dist, 1),
            })

    all_stops.sort(key=lambda s: s['distance_m'])
    return jsonify({'stops': all_stops[:limit]})


@app.route('/api/routes/search', methods=['GET'])
def search_routes():
    """
    GET /api/routes/search?start_lat=...&start_lng=...&end_lat=...&end_lng=...

    Find bus routes between two points. Returns routes that have stops
    near both the start and end locations, ranked by total travel distance.
    """
    start_lat = request.args.get('start_lat', type=float)
    start_lng = request.args.get('start_lng', type=float)
    end_lat = request.args.get('end_lat', type=float)
    end_lng = request.args.get('end_lng', type=float)

    if None in (start_lat, start_lng, end_lat, end_lng):
        return jsonify({'error': 'start_lat, start_lng, end_lat, end_lng required'}), 400

    MATCH_RADIUS_M = 3000  # Max distance from point to nearest stop on route

    results = []
    for route_id, route in route_defs.ROUTES.items():
        stops = route['stops']

        # Find nearest stop to start
        start_stop = None
        start_dist = float('inf')
        start_idx = -1
        for i, stop in enumerate(stops):
            d = route_defs.haversine_distance(start_lat, start_lng, stop['lat'], stop['lng'])
            if d < start_dist:
                start_dist = d
                start_stop = stop
                start_idx = i

        # Find nearest stop to end
        end_stop = None
        end_dist = float('inf')
        end_idx = -1
        for i, stop in enumerate(stops):
            d = route_defs.haversine_distance(end_lat, end_lng, stop['lat'], stop['lng'])
            if d < end_dist:
                end_dist = d
                end_stop = stop
                end_idx = i

        # Both stops must be within match radius
        if start_dist > MATCH_RADIUS_M or end_dist > MATCH_RADIUS_M:
            continue

        # End stop must be after start stop on the route
        if end_idx <= start_idx:
            continue

        # Calculate travel distance between the two stops on this route
        travel_distance = 0
        for i in range(start_idx, end_idx):
            travel_distance += route_defs.haversine_distance(
                stops[i]['lat'], stops[i]['lng'],
                stops[i + 1]['lat'], stops[i + 1]['lng']
            )

        # Get active buses on this route
        all_statuses = db.get_all_bus_statuses()
        active_buses = []
        for status in all_statuses:
            if status.get('route_id') == route_id and status.get('latitude'):
                bus_eta = calculate_eta(status['bus_id'])
                active_buses.append({
                    'bus_id': status['bus_id'],
                    'mode': status.get('mode', 'GPS_ACTIVE'),
                    'latitude': status['latitude'],
                    'longitude': status['longitude'],
                    'speed': status.get('speed'),
                    'eta': bus_eta if bus_eta and 'error' not in bus_eta else None,
                })

        # Get intermediate stops
        intermediate_stops = []
        for i in range(start_idx, end_idx + 1):
            intermediate_stops.append({
                'name': stops[i]['name'],
                'lat': stops[i]['lat'],
                'lng': stops[i]['lng'],
                'order': i - start_idx,
            })

        # Calculate segment ETAs using speed stats
        segment_etas = []
        cumulative_min = 0
        for i in range(start_idx, end_idx):
            seg_dist = route_defs.haversine_distance(
                stops[i]['lat'], stops[i]['lng'],
                stops[i + 1]['lat'], stops[i + 1]['lng']
            )
            speed_kmh = _get_segment_speed(route_id, stops[i]['name'], stops[i + 1]['name'])
            if speed_kmh and speed_kmh > 0:
                seg_min = round((seg_dist / 1000) / speed_kmh * 60, 1)
            else:
                seg_min = round((seg_dist / 1000) / ETA_DEFAULT_SPEED_KMH * 60, 1)
            cumulative_min += seg_min
            segment_etas.append({
                'from': stops[i]['name'],
                'to': stops[i + 1]['name'],
                'distance_m': round(seg_dist, 1),
                'speed_kmh': round(speed_kmh, 1) if speed_kmh else ETA_DEFAULT_SPEED_KMH,
                'travel_time_min': seg_min,
                'cumulative_min': round(cumulative_min, 1),
            })

        total_travel_min = round(cumulative_min, 1)

        results.append({
            'route_id': route_id,
            'route_name': route['name'],
            'origin': route['origin'],
            'destination': route['destination'],
            'start_stop': {'name': start_stop['name'], 'lat': start_stop['lat'], 'lng': start_stop['lng'], 'walk_distance_m': round(start_dist, 1)},
            'end_stop': {'name': end_stop['name'], 'lat': end_stop['lat'], 'lng': end_stop['lng'], 'walk_distance_m': round(end_dist, 1)},
            'travel_distance_m': round(travel_distance, 1),
            'total_travel_time_min': total_travel_min,
            'segment_etas': segment_etas,
            'intermediate_stops': intermediate_stops,
            'active_buses': active_buses,
            'bus_count': len(active_buses),
        })

    # Sort by travel time
    results.sort(key=lambda r: r['total_travel_time_min'])

    return jsonify({
        'routes': results,
        'total_found': len(results),
        'start': {'lat': start_lat, 'lng': start_lng},
        'end': {'lat': end_lat, 'lng': end_lng},
    })


def _get_segment_speed(route_id, from_name, to_name):
    """Get historical speed for a segment between two named stops."""
    stats = db.get_speed_stats_for_route(route_id)
    for s in stats:
        if s.get('from_name') == from_name and s.get('to_name') == to_name:
            return s.get('median_speed') or s.get('avg_speed')
    return None


# ══════════════════════════════════════════════════════════════════════════════
# DEMO MODE — Auto-start simulator
# ══════════════════════════════════════════════════════════════════════════════

def _auto_start_demo():
    """Start GPS simulator for all demo buses automatically."""
    import threading
    import time
    from gps_simulator import GPSSimulator
    from config import DEMO_BUSES, DEMO_GPS_INTERVAL_SECONDS

    time.sleep(2)  # Wait for server to be ready

    for bus_config in DEMO_BUSES:
        bus_id = bus_config['bus_id']
        route_id = bus_config['route_id']

        # Create trip
        result = trip_manager.create_and_start_trip(
            bus_id=bus_id,
            driver_id=bus_config['driver_id'],
            route_id=route_id,
        )
        if result.get('success'):
            print(f"[Demo] Started trip for {bus_id} on {route_id}")

        # Start simulator in background
        def run_sim(bid, rid):
            try:
                sim = GPSSimulator(bus_id=bid, route_id=rid)
                sim.run_loop(interval_seconds=3)
                # When bus reaches end, restart after delay
                time.sleep(5)
                run_sim(bid, rid)
            except Exception as e:
                print(f"[Demo] Simulator error for {bid}: {e}")
                time.sleep(10)
                run_sim(bid, rid)

        thread = threading.Thread(target=run_sim, args=(bus_id, route_id), daemon=True)
        thread.start()
        print(f"[Demo] GPS simulator started for {bus_id}")


# ══════════════════════════════════════════════════════════════════════════════
# GPS STALENESS CHECK (called on position requests)
# ══════════════════════════════════════════════════════════════════════════════

def _check_and_update_staleness():
    """Check all buses and switch to PREDICTED if GPS is stale."""
    buses = db.get_all_bus_statuses()
    now = datetime.now(timezone.utc)

    for bus in buses:
        if bus['mode'] == MODE_GPS_ACTIVE and bus.get('last_gps_timestamp'):
            try:
                last_dt = datetime.fromisoformat(
                    bus['last_gps_timestamp'].replace('Z', '+00:00')
                )
                age = (now - last_dt).total_seconds()
                if age > GPS_TIMEOUT_SECONDS:
                    db.update_bus_status_mode(bus['bus_id'], MODE_PREDICTED)
                    socketio.emit('bus_status_update', {
                        'bus_id': bus['bus_id'],
                        'mode': MODE_PREDICTED,
                        'reason': f'GPS stale for {age:.0f}s',
                    })
            except:
                pass


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import threading

    # Initialize all databases
    db.init_database()
    db.seed_demo_data()
    init_predictions_db()

    # Load models
    load_original_model()
    prediction_model.load_prediction_model()

    # Initialize bus cache
    bus_cache.initialize()

    # Start GPS staleness monitor
    gps_monitor.start()

    port = int(os.environ.get('PORT', DEFAULT_PORT))
    print(f"\n{'='*60}")
    print(f"Private Bus Tracking + ETA System")
    print(f"{'='*60}")
    print(f"  REST API:     http://127.0.0.1:{port}")
    print(f"  WebSocket:    ws://127.0.0.1:{port}")
    print(f"  Route Search: GET  /api/routes/search")
    print(f"  Nearest Stop: GET  /api/stops/nearest")
    print(f"{'='*60}\n")

    # Auto-start demo simulator in background
    demo_thread = threading.Thread(target=_auto_start_demo, daemon=True)
    demo_thread.start()

    socketio.run(app, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True)
