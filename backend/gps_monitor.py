"""
Background GPS Staleness Monitor.

Runs as a daemon thread alongside the Flask server. Periodically checks
all active buses and automatically switches tracking mode when GPS data
becomes stale.

This is the ENTERPRISE-GRADE fallback engine — it ensures GPS failure
is detected proactively, not just when a client requests a position.

Flow:
    Every GPS_CHECK_INTERVAL seconds:
        1. Query all bus statuses from cache (not DB)
        2. For each GPS_ACTIVE bus:
           a. Calculate GPS data age
           b. If age > GPS_TIMEOUT → switch to GPS_STALE
           c. If age > GPS_STALE_THRESHOLD → switch to PREDICTED
              and run prediction engine
        3. Broadcast mode changes via WebSocket
        4. Log all transitions for audit trail

Designed for IBM enterprise fault-tolerance standards:
- Proactive detection (not reactive)
- Graceful degradation (multi-tier fallback)
- Audit trail (every state transition logged)
- Configurable thresholds (no hardcoding)
"""

import time
import threading
from datetime import datetime, timezone

from config import (
    GPS_TIMEOUT_SECONDS,
    GPS_STALE_THRESHOLD_SECONDS,
    MODE_GPS_ACTIVE,
    MODE_GPS_STALE,
    MODE_PREDICTED,
)


class GPSStalenessMonitor:
    """
    Background monitor that checks GPS freshness for all active buses.

    Usage:
        monitor = GPSStalenessMonitor(bus_cache, socketio_instance)
        monitor.start()  # Starts daemon thread
        monitor.stop()   # Signals thread to exit
    """

    def __init__(self, bus_cache, socketio, check_interval=5):
        """
        Args:
            bus_cache: InMemoryBusCache instance for reading bus state
            socketio: Flask-SocketIO instance for broadcasting
            check_interval: Seconds between staleness checks (default: 5)
        """
        self.bus_cache = bus_cache
        self.socketio = socketio
        self.check_interval = check_interval
        self._thread = None
        self._stop_event = threading.Event()
        self._transition_log = []  # Audit trail

    def start(self):
        """Start the background monitor thread."""
        if self._thread and self._thread.is_alive():
            print("[GPSMonitor] Already running")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._monitor_loop,
            daemon=True,
            name="GPS-Staleness-Monitor",
        )
        self._thread.start()
        print(f"[GPSMonitor] Started (interval={self.check_interval}s, "
              f"timeout={GPS_TIMEOUT_SECONDS}s, stale={GPS_STALE_THRESHOLD_SECONDS}s)")

    def stop(self):
        """Signal the monitor to stop."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        print("[GPSMonitor] Stopped")

    def get_transition_log(self, limit=50):
        """Return recent mode transitions for audit/debugging."""
        return self._transition_log[-limit:]

    def _monitor_loop(self):
        """Main monitoring loop — runs until stopped."""
        while not self._stop_event.is_set():
            try:
                self._check_all_buses()
            except Exception as e:
                print(f"[GPSMonitor] Error during check: {e}")

            # Sleep in small increments so stop() is responsive
            self._stop_event.wait(timeout=self.check_interval)

    def _check_all_buses(self):
        """Check GPS freshness for every active bus."""
        now = datetime.now(timezone.utc)
        bus_statuses = self.bus_cache.get_all()

        for bus_id, status in bus_statuses.items():
            mode = status.get("mode")
            last_gps_ts = status.get("last_gps_timestamp")

            # Only check buses that are supposed to be GPS-active
            if mode not in (MODE_GPS_ACTIVE, MODE_GPS_STALE):
                continue

            if not last_gps_ts:
                continue

            # Calculate GPS data age
            try:
                last_gps_dt = datetime.fromisoformat(
                    last_gps_ts.replace("Z", "+00:00")
                )
                if last_gps_dt.tzinfo is None:
                    last_gps_dt = last_gps_dt.replace(tzinfo=timezone.utc)
                age_seconds = (now - last_gps_dt).total_seconds()
            except (ValueError, TypeError):
                continue

            # ── Tier 1: GPS → STALE ───────────────────────────────────────
            if mode == MODE_GPS_ACTIVE and age_seconds > GPS_TIMEOUT_SECONDS:
                self._transition(
                    bus_id=bus_id,
                    from_mode=MODE_GPS_ACTIVE,
                    to_mode=MODE_GPS_STALE,
                    reason=f"GPS data stale for {age_seconds:.0f}s (threshold: {GPS_TIMEOUT_SECONDS}s)",
                    age_seconds=age_seconds,
                )

            # ── Tier 2: STALE → PREDICTED ─────────────────────────────────
            elif mode == MODE_GPS_STALE and age_seconds > GPS_STALE_THRESHOLD_SECONDS:
                # Run prediction before switching
                predicted_position = self._run_prediction(bus_id, status)

                self._transition(
                    bus_id=bus_id,
                    from_mode=MODE_GPS_STALE,
                    to_mode=MODE_PREDICTED,
                    reason=f"GPS stale for {age_seconds:.0f}s — prediction activated",
                    age_seconds=age_seconds,
                    predicted_position=predicted_position,
                )

            # ── Still GPS_ACTIVE but approaching timeout ───────────────────
            elif mode == MODE_GPS_ACTIVE and age_seconds > (GPS_TIMEOUT_SECONDS * 0.8):
                # Warning — send advisory (not a mode change)
                self.socketio.emit("bus_status_update", {
                    "bus_id": bus_id,
                    "mode": MODE_GPS_ACTIVE,
                    "warning": f"GPS data aging: {age_seconds:.0f}s old",
                    "timeout_in": max(0, GPS_TIMEOUT_SECONDS - age_seconds),
                })

    def _transition(self, bus_id, from_mode, to_mode, reason,
                    age_seconds=None, predicted_position=None):
        """Execute a mode transition: update cache, DB, and broadcast."""
        now = datetime.now(timezone.utc).isoformat()

        # Update in-memory cache
        self.bus_cache.update_mode(bus_id, to_mode)

        # Update database
        import db
        if predicted_position:
            db.update_bus_status_mode(
                bus_id, to_mode,
                latitude=predicted_position.get("latitude"),
                longitude=predicted_position.get("longitude"),
            )
        else:
            db.update_bus_status_mode(bus_id, to_mode)

        # Build transition event
        transition = {
            "bus_id": bus_id,
            "from_mode": from_mode,
            "to_mode": to_mode,
            "reason": reason,
            "timestamp": now,
            "age_seconds": age_seconds,
        }
        if predicted_position:
            transition["predicted_position"] = predicted_position

        # Audit log
        self._transition_log.append(transition)
        if len(self._transition_log) > 1000:
            self._transition_log = self._transition_log[-500:]

        # Broadcast via WebSocket
        self.socketio.emit("bus_status_update", {
            "bus_id": bus_id,
            "mode": to_mode,
            "reason": reason,
            "timestamp": now,
        })

        # Also emit position update if prediction is available
        if predicted_position:
            self.socketio.emit("position_update", {
                "bus_id": bus_id,
                "latitude": predicted_position["latitude"],
                "longitude": predicted_position["longitude"],
                "mode": to_mode,
                "prediction_method": predicted_position.get("prediction_method"),
                "timestamp": now,
            })

        print(f"[GPSMonitor] {bus_id}: {from_mode} → {to_mode} ({reason})")

    def _run_prediction(self, bus_id, status):
        """Run the prediction engine for a stale bus."""
        try:
            import prediction_model
            route_id = status.get("route_id", "")
            predicted = prediction_model.predict_next_position(bus_id, route_id)
            return predicted
        except Exception as e:
            print(f"[GPSMonitor] Prediction failed for {bus_id}: {e}")
            return None
