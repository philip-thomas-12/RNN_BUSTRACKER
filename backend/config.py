"""
Central configuration for the Private Bus Tracking + ETA System.

All configurable constants are defined here. Do NOT hardcode values elsewhere.
"""

# ── GPS Tracking Configuration ────────────────────────────────────────────────
GPS_TIMEOUT_SECONDS = 30           # Seconds before GPS is considered stale
GPS_STALE_THRESHOLD_SECONDS = 60   # Seconds before marking as PREDICTED
GPS_MIN_ACCURACY_METERS = 50       # Ignore GPS points with accuracy > this
GPS_MAX_SPEED_KMH = 120            # Ignore GPS points implying impossible speed
GPS_MIN_INTERVAL_SECONDS = 2       # Minimum time between valid GPS points
GPS_MAX_JUMP_METERS = 5000         # Max distance between consecutive GPS points
GPS_VALID_LAT_RANGE = (-90, 90)
GPS_VALID_LON_RANGE = (-180, 180)

# ── Tracking Modes ────────────────────────────────────────────────────────────
MODE_GPS_ACTIVE = "GPS_ACTIVE"
MODE_GPS_STALE = "GPS_STALE"
MODE_PREDICTED = "PREDICTED"

# ── Trip States ───────────────────────────────────────────────────────────────
TRIP_STATE_SCHEDULED = "SCHEDULED"
TRIP_STATE_ACTIVE = "ACTIVE"
TRIP_STATE_COMPLETED = "COMPLETED"
TRIP_STATE_CANCELLED = "CANCELLED"

# ── User Roles ────────────────────────────────────────────────────────────────
ROLE_DRIVER = "driver"
ROLE_PASSENGER = "passenger"
ROLE_ADMIN = "admin"

# ── Database Configuration ────────────────────────────────────────────────────
DB_NAME = "gps_tracking.db"
PREDICTIONS_DB_NAME = "predictions.db"

# ── LSTM Model Configuration ──────────────────────────────────────────────────
SEQ_LENGTH = 10
FEATURES = [
    'latitude', 'longitude', 'speed',
    'traffic_index', 'weather_condition', 'delay_minutes'
]

# ── Speed Analysis Configuration ──────────────────────────────────────────────
SPEED_SEGMENT_SIZE_METERS = 200
SPEED_MIN_OBSERVATIONS = 3
SPEED_CACHE_TTL_SECONDS = 300

# ── ETA Configuration ────────────────────────────────────────────────────────
ETA_DEFAULT_SPEED_KMH = 25         # Default speed when no historical data
ETA_ARRIVAL_BUFFER_SECONDS = 30    # Buffer added to ETA
ETA_MAX_MINUTES = 120              # Cap ETA at 2 hours

# ── Server Configuration ──────────────────────────────────────────────────────
DEFAULT_PORT = 5001

# ── Demo / GPS Simulator Configuration ────────────────────────────────────────
DEMO_GPS_INTERVAL_SECONDS = 5      # How often simulator sends GPS points
DEMO_BUSES = [
    {"bus_id": "KL-07-AB-1234", "route_id": "KCH-ALV", "driver_id": "driver_1"},
    {"bus_id": "KL-07-CD-5678", "route_id": "KCH-ERN", "driver_id": "driver_2"},
    {"bus_id": "KL-07-EF-9012", "route_id": "KCH-KKD", "driver_id": "driver_3"},
]
