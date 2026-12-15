"""
LSTM Fallback Prediction Model for GPS Stale Mode.

When GPS data stops arriving, this module uses the existing trained
PyTorch LSTM model to predict the next bus position.

Pipeline:
1. Collect last N valid GPS observations for the bus
2. Extract features (lat, lng, speed, traffic, weather, delay)
3. Scale through the trained scalers
4. Run LSTM inference
5. Inverse-scale to get predicted next observation

If the LSTM model is not available, falls back to a simple
speed-based prediction using historical segment speeds.
"""

import os
import sys
import numpy as np
import joblib
from datetime import datetime, timezone

import torch

import db
import routes as route_defs
from config import SEQ_LENGTH, FEATURES, MODE_PREDICTED

# The model class lives next to the training script
_MODEL_CODE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model")
if _MODEL_CODE_DIR not in sys.path:
    sys.path.insert(0, _MODEL_CODE_DIR)
from torch_model import load_model as load_torch_model

# ── Model Paths ───────────────────────────────────────────────────────────────
MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model", "weights")
MODEL_PATH = os.path.join(MODEL_DIR, "bus_lstm_model.pt")
SCALER_X_PATH = os.path.join(MODEL_DIR, "scaler_X.save")
SCALER_Y_PATH = os.path.join(MODEL_DIR, "scaler_y.save")

# ── Global State ──────────────────────────────────────────────────────────────
model = None
scaler_X = None
scaler_y = None
model_loaded = False


def load_prediction_model():
    """Load the trained LSTM model and scalers."""
    global model, scaler_X, scaler_y, model_loaded

    try:
        model = load_torch_model(MODEL_PATH)
        scaler_X = joblib.load(SCALER_X_PATH)
        scaler_y = joblib.load(SCALER_Y_PATH)
        model_loaded = True
        print(f"[PredictionModel] Loaded PyTorch LSTM model from {MODEL_PATH}")
        print(f"[PredictionModel] Sequence length: {SEQ_LENGTH}, features: {len(FEATURES)}")
    except Exception as e:
        print(f"[PredictionModel] WARNING: Could not load model: {e}")
        model_loaded = False


def predict_next_position(bus_id: str, route_id: str = None) -> dict:
    """
    Predict the next bus position using LSTM or speed-based fallback.

    Returns:
        {
            "latitude": float,
            "longitude": float,
            "mode": "PREDICTED",
            "prediction_method": "lstm" | "speed_based",
            "confidence": float | None
        }
    """
    # ── Step 1: Get recent GPS observations ────────────────────────────────────
    history = db.get_telemetry_history(bus_id, limit=SEQ_LENGTH + 5)

    valid_history = [
        h for h in history
        if h.get("is_valid", 1) == 1
        and h.get("latitude") is not None
        and h.get("longitude") is not None
    ]

    if len(valid_history) < 3:
        return _fallback_last_known(bus_id)

    # Take the most recent observations, oldest first
    recent = valid_history[:SEQ_LENGTH]

    # Pad if not enough
    while len(recent) < SEQ_LENGTH:
        recent.insert(0, recent[0])

    # ── Step 2: Try LSTM Prediction ────────────────────────────────────────────
    if model_loaded:
        try:
            return _predict_with_lstm(recent)
        except Exception as e:
            print(f"[PredictionModel] LSTM prediction failed: {e}")

    # ── Step 3: Fallback to speed-based prediction ─────────────────────────────
    return _predict_with_speed(recent, route_id)


def _predict_with_lstm(history: list) -> dict:
    """Use the trained LSTM model to predict next observation."""
    global model, scaler_X, scaler_y

    input_data = []
    for step in history:
        row = [step.get(f, 0.0) for f in FEATURES]
        input_data.append(row)

    input_scaled = scaler_X.transform(input_data)
    input_tensor = torch.from_numpy(np.array([input_scaled], dtype=np.float32))

    model.eval()
    with torch.no_grad():
        prediction_scaled = model(input_tensor).numpy().reshape(-1, 1)
    prediction = scaler_y.inverse_transform(prediction_scaled)[0][0]

    # The model predicts "minutes to next stop"
    # Use last known position + direction to estimate new position
    last = history[-1]
    lat, lng = last["latitude"], last["longitude"]
    speed = last.get("speed", 0) or 0

    # Simple linear extrapolation based on prediction
    # prediction is in minutes, convert to approximate displacement
    if speed > 0:
        dist_km = (speed / 60) * abs(prediction)
    else:
        dist_km = 2.0  # Default 2km assumption

    # Direction from last two points
    if len(history) >= 2:
        dlat = float(history[-1]["latitude"]) - float(history[-2]["latitude"])
        dlng = float(history[-1]["longitude"]) - float(history[-2]["longitude"])
        mag = max(0.0001, (dlat**2 + dlng**2) ** 0.5)
        dlat, dlng = dlat / mag, dlng / mag
    else:
        dlat, dlng = 0.001, 0.0

    # Scale displacement to ~dist_km
    displacement = dist_km * 0.009  # ~1 degree ≈ 111km
    pred_lat = lat + dlat * displacement
    pred_lng = lng + dlng * displacement

    return {
        "latitude": round(float(pred_lat), 6),
        "longitude": round(float(pred_lng), 6),
        "mode": MODE_PREDICTED,
        "prediction_method": "lstm",
        "prediction_minutes": round(float(prediction), 2),
    }


def _predict_with_speed(history: list, route_id: str = None) -> dict:
    """Simple speed-based prediction when LSTM is unavailable."""
    last = history[-1]
    lat, lng = last["latitude"], last["longitude"]
    speed = last.get("speed", 0) or 0
    accuracy = last.get("accuracy", 15)

    # Estimate 30 seconds ahead (between GPS updates)
    dt_seconds = 30
    dist_km = (speed / 3600) * dt_seconds

    if dist_km < 0.01:
        dist_km = 0.05  # Minimum movement

    # Direction from last two points
    if len(history) >= 2:
        dlat = float(history[-1]["latitude"]) - float(history[-2]["latitude"])
        dlng = float(history[-1]["longitude"]) - float(history[-2]["longitude"])
        mag = max(0.0001, (dlat**2 + dlng**2) ** 0.5)
        dlat, dlng = dlat / mag, dlng / mag
    else:
        dlat, dlng = 0.001, 0.0

    displacement = dist_km * 0.009
    pred_lat = lat + dlat * displacement
    pred_lng = lng + dlng * displacement

    return {
        "latitude": round(float(pred_lat), 6),
        "longitude": round(float(pred_lng), 6),
        "mode": MODE_PREDICTED,
        "prediction_method": "speed_based",
        "prediction_minutes": None,
    }


def _fallback_last_known(bus_id: str) -> dict:
    """If no history available, return last known position with uncertainty."""
    latest = db.get_latest_valid_telemetry(bus_id)
    if not latest:
        return None

    return {
        "latitude": float(latest["latitude"]),
        "longitude": float(latest["longitude"]),
        "mode": MODE_PREDICTED,
        "prediction_method": "last_known",
        "prediction_minutes": None,
    }


def is_model_available() -> bool:
    """Check if LSTM model is loaded and ready."""
    return model_loaded
