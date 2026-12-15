import { useState, useEffect, useRef, useCallback } from 'react';
import {
  Navigation, Play, Square, MapPin, Clock, Gauge,
  Wifi, WifiOff, AlertTriangle, CheckCircle, Loader2
} from 'lucide-react';
import { io } from 'socket.io-client';

const API_URL = window.location.hostname === 'localhost'
  ? 'http://127.0.0.1:5001'
  : window.location.origin;

export default function DriverDashboard({ driverId, onBack }) {
  // ── State ─────────────────────────────────────────────────────────────────
  const [driver, setDriver] = useState(null);
  const [assignedBuses, setAssignedBuses] = useState([]);
  const [selectedBus, setSelectedBus] = useState('');
  const [selectedRoute, setSelectedRoute] = useState('');
  const [activeTrip, setActiveTrip] = useState(null);
  const [gpsStatus, setGpsStatus] = useState('INACTIVE');
  const [gpsPosition, setGpsPosition] = useState(null);
  const [gpsError, setGpsError] = useState('');
  const [telemetrySent, setTelemetrySent] = useState(0);
  const [telemetryErrors, setTelemetryErrors] = useState(0);
  const [loading, setLoading] = useState(false);
  const [connected, setConnected] = useState(false);

  const watchIdRef = useRef(null);
  const socketRef = useRef(null);
  const sendIntervalRef = useRef(null);
  const lastPositionRef = useRef(null);

  // ── WebSocket ─────────────────────────────────────────────────────────────
  useEffect(() => {
    const socket = io(API_URL, {
      transports: ['websocket', 'polling'],
      reconnection: true,
    });
    socketRef.current = socket;

    socket.on('connect', () => setConnected(true));
    socket.on('disconnect', () => setConnected(false));
    socket.on('bus_status_update', (data) => {
      if (activeTrip && data.bus_id === activeTrip.bus_id) {
        // Status updated from server
      }
    });

    return () => socket.disconnect();
  }, []);

  // ── Login ─────────────────────────────────────────────────────────────────
  useEffect(() => {
    login();
  }, []);

  const login = async () => {
    try {
      const res = await fetch(`${API_URL}/api/driver/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ driver_id: driverId }),
      });
      const data = await res.json();
      if (data.driver) {
        setDriver(data.driver);
        setAssignedBuses(data.assigned_buses || []);
        if (data.active_trip) {
          setActiveTrip(data.active_trip);
          setSelectedBus(data.active_trip.bus_id);
          setSelectedRoute(data.active_trip.route_id);
        }
      }
    } catch (err) {
      console.error('Login failed:', err);
    }
  };

  // ── Start Trip ────────────────────────────────────────────────────────────
  const startTrip = async () => {
    if (!selectedBus || !selectedRoute) return;
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/api/trip/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          bus_id: selectedBus,
          driver_id: driverId,
          route_id: selectedRoute,
        }),
      });
      const data = await res.json();
      if (data.success) {
        setActiveTrip(data.trip);
        startGPSTracking();
      } else {
        alert(data.error);
      }
    } catch (err) {
      alert('Failed to start trip');
    } finally {
      setLoading(false);
    }
  };

  // ── End Trip ──────────────────────────────────────────────────────────────
  const endTrip = async () => {
    setLoading(true);
    stopGPSTracking();

    try {
      await fetch(`${API_URL}/api/trip/end`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          bus_id: selectedBus,
          driver_id: driverId,
        }),
      });
      setActiveTrip(null);
    } catch (err) {
      alert('Failed to end trip');
    } finally {
      setLoading(false);
    }
  };

  // ── GPS Tracking ──────────────────────────────────────────────────────────
  const startGPSTracking = () => {
    if (!navigator.geolocation) {
      setGpsError('Geolocation not supported by this browser');
      setGpsStatus('UNAVAILABLE');
      return;
    }

    setGpsStatus('REQUESTING_PERMISSION');

    const options = {
      enableHighAccuracy: true,
      timeout: 15000,
      maximumAge: 5000,
    };

    // Watch position continuously
    watchIdRef.current = navigator.geolocation.watchPosition(
      (position) => {
        const { latitude, longitude, accuracy, speed, heading } = position.coords;

        setGpsPosition({
          latitude,
          longitude,
          accuracy: accuracy ? Math.round(accuracy) : null,
          speed: speed ? Math.round(speed * 3.6) : null, // m/s → km/h
          heading: heading ? Math.round(heading) : null,
          timestamp: new Date(position.timestamp).toISOString(),
        });

        // Determine GPS quality
        if (accuracy && accuracy > 50) {
          setGpsStatus('WEAK');
        } else {
          setGpsStatus('ACTIVE');
        }

        setGpsError('');
        lastPositionRef.current = {
          latitude, longitude, accuracy, speed, heading,
          timestamp: new Date(position.timestamp).toISOString(),
        };
      },
      (error) => {
        switch (error.code) {
          case error.PERMISSION_DENIED:
            setGpsError('GPS permission denied. Please enable location access.');
            setGpsStatus('DENIED');
            break;
          case error.POSITION_UNAVAILABLE:
            setGpsError('GPS position unavailable.');
            setGpsStatus('UNAVAILABLE');
            break;
          case error.TIMEOUT:
            setGpsError('GPS request timed out.');
            setGpsStatus('TIMEOUT');
            break;
          default:
            setGpsError('Unknown GPS error.');
            setGpsStatus('ERROR');
        }
      },
      options
    );

    // Send telemetry every 3 seconds
    sendIntervalRef.current = setInterval(() => {
      if (lastPositionRef.current) {
        sendTelemetry(lastPositionRef.current);
      }
    }, 3000);
  };

  const stopGPSTracking = () => {
    if (watchIdRef.current !== null) {
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
    if (sendIntervalRef.current) {
      clearInterval(sendIntervalRef.current);
      sendIntervalRef.current = null;
    }
    setGpsStatus('INACTIVE');
    setGpsPosition(null);
  };

  // ── Send Telemetry ────────────────────────────────────────────────────────
  const sendTelemetry = async (position) => {
    if (!activeTrip) return;

    const payload = {
      bus_id: activeTrip.bus_id,
      driver_id: driverId,
      latitude: position.latitude,
      longitude: position.longitude,
      speed: position.speed,
      accuracy: position.accuracy,
      heading: position.heading,
      timestamp: position.timestamp || new Date().toISOString(),
    };

    try {
      const res = await fetch(`${API_URL}/api/telemetry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        setTelemetrySent(prev => prev + 1);
      } else {
        setTelemetryErrors(prev => prev + 1);
      }
    } catch {
      setTelemetryErrors(prev => prev + 1);
    }
  };

  // ── GPS Status Display ────────────────────────────────────────────────────
  const gpsStatusConfig = {
    ACTIVE: { color: '#10b981', icon: <CheckCircle size={16} />, label: 'GPS ACTIVE' },
    WEAK: { color: '#f59e0b', icon: <AlertTriangle size={16} />, label: 'GPS WEAK' },
    INACTIVE: { color: '#6b7280', icon: <WifiOff size={16} />, label: 'GPS INACTIVE' },
    DENIED: { color: '#ef4444', icon: <AlertTriangle size={16} />, label: 'GPS DENIED' },
    UNAVAILABLE: { color: '#ef4444', icon: <WifiOff size={16} />, label: 'GPS UNAVAILABLE' },
    REQUESTING_PERMISSION: { color: '#3b82f6', icon: <Loader2 size={16} className="animate-spin" />, label: 'REQUESTING GPS...' },
    TIMEOUT: { color: '#ef4444', icon: <AlertTriangle size={16} />, label: 'GPS TIMEOUT' },
    ERROR: { color: '#ef4444', icon: <AlertTriangle size={16} />, label: 'GPS ERROR' },
  };

  const gpsInfo = gpsStatusConfig[gpsStatus] || gpsStatusConfig.INACTIVE;

  // ── Render ────────────────────────────────────────────────────────────────
  return (
    <div className="driver-dashboard">
      {/* Header */}
      <div className="driver-header">
        <button className="back-btn" onClick={onBack}>← Back</button>
        <div className="driver-info">
          <h2>Driver Dashboard</h2>
          <p>{driver?.name || driverId}</p>
        </div>
        <span className={`connection-badge ${connected ? 'connected' : 'disconnected'}`}>
          {connected ? '🟢 Connected' : '🔴 Offline'}
        </span>
      </div>

      {/* Bus Selection (when no active trip) */}
      {!activeTrip && (
        <div className="driver-card">
          <h3>🚌 Select Bus & Route</h3>
          <div className="driver-form">
            <label>Bus</label>
            <select value={selectedBus} onChange={(e) => setSelectedBus(e.target.value)}>
              <option value="">Select a bus...</option>
              {assignedBuses.map(b => (
                <option key={b.bus_id} value={b.bus_id}>
                  {b.bus_id} — {b.route_id}
                </option>
              ))}
            </select>

            <label>Route</label>
            <select value={selectedRoute} onChange={(e) => setSelectedRoute(e.target.value)}>
              <option value="">Select route...</option>
              {assignedBuses
                .filter(b => !selectedBus || b.bus_id === selectedBus)
                .map(b => (
                  <option key={b.route_id} value={b.route_id}>
                    {b.route_id}
                  </option>
                ))
              }
            </select>

            <button
              className="driver-btn start-btn"
              onClick={startTrip}
              disabled={loading || !selectedBus || !selectedRoute}
            >
              {loading ? <Loader2 className="animate-spin" size={16} /> : <Play size={16} />}
              Start Trip
            </button>
          </div>
        </div>
      )}

      {/* Active Trip Info */}
      {activeTrip && (
        <>
          <div className="driver-card trip-card">
            <h3>🚌 Active Trip</h3>
            <div className="trip-info">
              <div className="trip-detail">
                <span className="trip-label">Bus</span>
                <span className="trip-value">{activeTrip.bus_id}</span>
              </div>
              <div className="trip-detail">
                <span className="trip-label">Route</span>
                <span className="trip-value">{activeTrip.route_id}</span>
              </div>
              <div className="trip-detail">
                <span className="trip-label">Trip ID</span>
                <span className="trip-value">{activeTrip.trip_id}</span>
              </div>
              <div className="trip-detail">
                <span className="trip-label">Started</span>
                <span className="trip-value">
                  {activeTrip.started_at ? new Date(activeTrip.started_at).toLocaleTimeString() : 'N/A'}
                </span>
              </div>
            </div>
            <button
              className="driver-btn stop-btn"
              onClick={endTrip}
              disabled={loading}
            >
              {loading ? <Loader2 className="animate-spin" size={16} /> : <Square size={16} />}
              End Trip
            </button>
          </div>

          {/* GPS Status */}
          <div className="driver-card gps-card">
            <h3>📡 GPS Status</h3>
            <div className="gps-status-display" style={{ borderColor: gpsInfo.color }}>
              <div className="gps-status-badge" style={{ color: gpsInfo.color }}>
                {gpsInfo.icon}
                <span>{gpsInfo.label}</span>
              </div>

              {gpsError && (
                <p className="gps-error">{gpsError}</p>
              )}

              {gpsPosition && (
                <div className="gps-details">
                  <div className="gps-detail">
                    <MapPin size={14} />
                    <span>
                      {gpsPosition.latitude.toFixed(6)}, {gpsPosition.longitude.toFixed(6)}
                    </span>
                  </div>
                  {gpsPosition.accuracy && (
                    <div className="gps-detail">
                      <Navigation size={14} />
                      <span>Accuracy: ±{gpsPosition.accuracy}m</span>
                    </div>
                  )}
                  {gpsPosition.speed !== null && (
                    <div className="gps-detail">
                      <Gauge size={14} />
                      <span>Speed: {gpsPosition.speed} km/h</span>
                    </div>
                  )}
                  <div className="gps-detail">
                    <Clock size={14} />
                    <span>Last update: {new Date(gpsPosition.timestamp).toLocaleTimeString()}</span>
                  </div>
                </div>
              )}
            </div>

            <div className="telemetry-stats">
              <div className="stat">
                <span className="stat-num">{telemetrySent}</span>
                <span className="stat-label">Sent</span>
              </div>
              <div className="stat">
                <span className="stat-num" style={{ color: telemetryErrors > 0 ? '#ef4444' : undefined }}>
                  {telemetryErrors}
                </span>
                <span className="stat-label">Errors</span>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
