import { useState, useEffect, useRef, useCallback } from 'react';
import {
  Bus, MapPin, Clock, Navigation, Search, RefreshCw,
  Wifi, WifiOff, ChevronRight, AlertTriangle
} from 'lucide-react';
import { io } from 'socket.io-client';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Fix Leaflet default marker icons in Vite/Webpack
delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});

const API_URL = window.location.hostname === 'localhost'
  ? 'http://127.0.0.1:5001'
  : window.location.origin;

// ── Route definitions for map ──────────────────────────────────────────────
const ROUTE_STOPS = {
  'KCH-ALV': [
    [9.9312, 76.2673], [9.9470, 76.2730], [9.9628, 76.2850],
    [9.9820, 76.3012], [10.0048, 76.3080], [10.0335, 76.3110], [10.1070, 76.3520],
  ],
  'KCH-ERN': [
    [9.9646, 76.2335], [9.9580, 76.2588], [9.9690, 76.2750],
    [9.9470, 76.2730], [9.9628, 76.2850], [9.9380, 76.2980],
  ],
  'KCH-KKD': [
    [9.9690, 76.2750], [9.9820, 76.3012], [9.9890, 76.3200],
    [9.9960, 76.3390], [10.0120, 76.3500], [10.0200, 76.3620],
  ],
};

const ROUTE_COLORS = { 'KCH-ALV': '#3b82f6', 'KCH-ERN': '#8b5cf6', 'KCH-KKD': '#ef4444' };

function createBusIcon(mode) {
  const color = mode === 'GPS_ACTIVE' ? '#10b981' : mode === 'GPS_STALE' ? '#f59e0b' : '#ef4444';
  return L.divIcon({
    className: 'bus-marker',
    html: `
      <div style="
        background: ${color};
        color: white;
        width: 36px;
        height: 36px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 16px;
        border: 3px solid white;
        box-shadow: 0 2px 8px rgba(0,0,0,0.3);
      ">🚌</div>
    `,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
  });
}

export default function PassengerView({ onBack }) {
  const [buses, setBuses] = useState([]);
  const [selectedBus, setSelectedBus] = useState(null);
  const [routes, setRoutes] = useState([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [connected, setConnected] = useState(false);
  const [busHistory, setBusHistory] = useState({});

  const mapRef = useRef(null);
  const mapInstance = useRef(null);
  const markersRef = useRef({});
  const routeLinesRef = useRef({});

  // ── WebSocket ─────────────────────────────────────────────────────────────
  useEffect(() => {
    const socket = io(API_URL, {
      transports: ['websocket', 'polling'],
    });

    socket.on('connect', () => setConnected(true));
    socket.on('disconnect', () => setConnected(false));

    socket.on('initial_bus_statuses', (data) => {
      setBuses(data.buses || []);
    });

    socket.on('telemetry_update', (data) => {
      setBuses(prev => {
        const idx = prev.findIndex(b => b.bus_id === data.bus_id);
        const updated = {
          ...data,
          last_gps_timestamp: data.timestamp,
        };
        if (idx >= 0) {
          const copy = [...prev];
          copy[idx] = { ...copy[idx], ...updated };
          return copy;
        }
        return [...prev, updated];
      });

      setBusHistory(prev => {
        const existing = prev[data.bus_id] || [];
        return {
          ...prev,
          [data.bus_id]: [...existing.slice(-50), {
            latitude: data.latitude,
            longitude: data.longitude,
            mode: data.mode,
          }],
        };
      });
    });

    socket.on('bus_status_update', (data) => {
      setBuses(prev =>
        prev.map(b =>
          b.bus_id === data.bus_id
            ? { ...b, mode: data.mode }
            : b
        )
      );
    });

    return () => socket.disconnect();
  }, []);

  // ── Fetch Data ────────────────────────────────────────────────────────────
  const fetchData = useCallback(async () => {
    try {
      const [busesRes, routesRes] = await Promise.all([
        fetch(`${API_URL}/api/buses`).then(r => r.json()),
        fetch(`${API_URL}/api/routes`).then(r => r.json()),
      ]);
      setBuses(busesRes.buses || []);
      setRoutes(routesRes.routes || []);
    } catch (err) {
      console.error('Failed to fetch data:', err);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    return () => clearInterval(interval);
  }, [fetchData]);

  // ── Initialize Map ────────────────────────────────────────────────────────
  useEffect(() => {
    if (mapInstance.current) return;

    const map = L.map(mapRef.current, {
      center: [9.96, 76.30], // Kochi center
      zoom: 12,
      zoomControl: true,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    // Draw route polylines
    Object.entries(ROUTE_STOPS).forEach(([routeId, stops]) => {
      const line = L.polyline(stops, {
        color: ROUTE_COLORS[routeId] || '#888',
        weight: 3,
        opacity: 0.4,
        dashArray: '8, 6',
      }).addTo(map);

      routeLinesRef.current[routeId] = line;

      // Stop markers
      stops.forEach((pos, idx) => {
        L.circleMarker(pos, {
          radius: 4,
          fillColor: ROUTE_COLORS[routeId] || '#888',
          color: '#fff',
          weight: 1,
          opacity: 0.8,
        }).addTo(map).bindPopup(`Stop ${idx + 1}`);
      });
    });

    mapInstance.current = map;

    return () => {
      map.remove();
      mapInstance.current = null;
    };
  }, []);

  // ── Update Map Markers ────────────────────────────────────────────────────
  useEffect(() => {
    if (!mapInstance.current || !buses.length) return;
    const map = mapInstance.current;

    buses.forEach((bus) => {
      if (!bus.latitude || !bus.longitude) return;
      const pos = [bus.latitude, bus.longitude];

      if (markersRef.current[bus.bus_id]) {
        markersRef.current[bus.bus_id].setLatLng(pos);
        markersRef.current[bus.bus_id].setIcon(createBusIcon(bus.mode));
        markersRef.current[bus.bus_id].setPopupContent(_popupContent(bus));
      } else {
        const marker = L.marker(pos, { icon: createBusIcon(bus.mode) })
          .addTo(map)
          .bindPopup(_popupContent(bus));
        markersRef.current[bus.bus_id] = marker;
      }
    });

    // Remove markers for buses no longer present
    const currentBusIds = new Set(buses.map(b => b.bus_id));
    Object.keys(markersRef.current).forEach(id => {
      if (!currentBusIds.has(id)) {
        map.removeLayer(markersRef.current[id]);
        delete markersRef.current[id];
      }
    });
  }, [buses]);

  // ── Update Trails ─────────────────────────────────────────────────────────
  useEffect(() => {
    if (!mapInstance.current || !busHistory) return;
    const map = mapInstance.current;

    Object.entries(busHistory).forEach(([busId, points]) => {
      if (!points || points.length < 2) return;
      const validPoints = points
        .filter(p => p.latitude && p.longitude)
        .map(p => [p.latitude, p.longitude]);

      if (validPoints.length < 2) return;

      if (markersRef.current[`${busId}_trail`]) {
        markersRef.current[`${busId}_trail`].setLatLngs(validPoints);
      } else {
        markersRef.current[`${busId}_trail`] = L.polyline(validPoints, {
          color: '#10b981',
          weight: 2,
          opacity: 0.5,
        }).addTo(map);
      }
    });
  }, [busHistory]);

  // ── Filter Buses ──────────────────────────────────────────────────────────
  const filteredBuses = buses.filter(bus =>
    !searchQuery ||
    bus.bus_id.toLowerCase().includes(searchQuery.toLowerCase()) ||
    (bus.route_name || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
    (bus.route_id || '').toLowerCase().includes(searchQuery.toLowerCase())
  );

  // ── Render ────────────────────────────────────────────────────────────────
  return (
    <div className="passenger-container">
      {/* Header */}
      <div className="passenger-header">
        <div className="passenger-header-left">
          <button className="back-btn" onClick={onBack}>←</button>
          <div>
            <h1 className="passenger-title">🚌 Private Bus Tracker</h1>
            <p className="passenger-subtitle">Live GPS tracking with ML fallback</p>
          </div>
        </div>
        <div className="passenger-header-right">
          <span className={`connection-badge ${connected ? 'connected' : 'disconnected'}`}>
            {connected ? <Wifi size={12} /> : <WifiOff size={12} />}
            {connected ? 'Live' : 'Offline'}
          </span>
          <button className="refresh-btn" onClick={fetchData}>
            <RefreshCw size={16} />
          </button>
        </div>
      </div>

      {/* Main Layout */}
      <div className="passenger-layout">
        {/* Sidebar */}
        <div className="passenger-sidebar">
          {/* Search */}
          <div className="search-box">
            <Search size={16} />
            <input
              type="text"
              placeholder="Search bus or route..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          {/* Bus List */}
          <div className="bus-list-section">
            <h3>Active Buses ({filteredBuses.length})</h3>
            {filteredBuses.length === 0 ? (
              <p className="no-buses">No buses currently tracked. Start GPS telemetry from a driver's phone.</p>
            ) : (
              filteredBuses.map(bus => (
                <div
                  key={bus.bus_id}
                  className={`bus-card ${selectedBus?.bus_id === bus.bus_id ? 'selected' : ''}`}
                  onClick={() => setSelectedBus(bus)}
                >
                  <div className="bus-card-header">
                    <span className="bus-id">🚌 {bus.bus_id}</span>
                    <span className={`mode-badge mode-${(bus.mode || 'GPS_ACTIVE').toLowerCase().replace('_', '-')}`}>
                      {bus.mode === 'GPS_ACTIVE' ? '🟢 LIVE' :
                       bus.mode === 'GPS_STALE' ? '🟠 STALE' :
                       bus.mode === 'PREDICTED' ? '🟡 PREDICTED' : '⚪ OFFLINE'}
                    </span>
                  </div>
                  <div className="bus-card-route">
                    {bus.route_name || bus.route_id}
                  </div>
                  <div className="bus-card-eta">
                    {bus.eta && bus.eta.eta_to_destination_min ? (
                      <div className="eta-display">
                        <Clock size={14} />
                        <span>ETA: {bus.eta.eta_to_destination_min} min</span>
                        <span className="eta-dest">to {bus.eta.destination}</span>
                      </div>
                    ) : (
                      <span className="no-eta">ETA unavailable</span>
                    )}
                  </div>
                  {bus.eta && (
                    <div className="eta-source">
                      Source: {bus.eta.eta_source === 'live_gps' ? '📡 Live GPS' :
                               bus.eta.eta_source === 'historical_speed' ? '📊 Historical' : '🤖 Prediction'}
                      {' • '}Confidence: {bus.eta.confidence}
                    </div>
                  )}
                  <div className="bus-card-details">
                    {bus.speed != null && <span>⚡ {bus.speed.toFixed(1)} km/h</span>}
                    {bus.last_gps_timestamp && (
                      <span>🕐 {new Date(bus.last_gps_timestamp).toLocaleTimeString()}</span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Legend */}
          <div className="passenger-legend">
            <div className="legend-item">
              <span className="legend-dot" style={{ background: '#10b981' }} />
              GPS Active
            </div>
            <div className="legend-item">
              <span className="legend-dot" style={{ background: '#f59e0b' }} />
              GPS Stale
            </div>
            <div className="legend-item">
              <span className="legend-dot" style={{ background: '#ef4444' }} />
              Predicted
            </div>
          </div>
        </div>

        {/* Map */}
        <div className="passenger-map-area">
          <div ref={mapRef} style={{ width: '100%', height: '100%' }} />
        </div>
      </div>

      {/* Selected Bus Detail */}
      {selectedBus && selectedBus.eta && (
        <div className="bus-detail-panel">
          <h3>🚌 {selectedBus.bus_id} — {selectedBus.route_name}</h3>
          <div className="detail-grid">
            <div className="detail-item">
              <span className="detail-label">Status</span>
              <span className="detail-value">
                {selectedBus.mode === 'GPS_ACTIVE' ? '🟢 LIVE GPS' :
                 selectedBus.mode === 'GPS_STALE' ? '🟠 GPS STALE' :
                 selectedBus.mode === 'PREDICTED' ? '🟡 PREDICTED' : '⚪ OFFLINE'}
              </span>
            </div>
            <div className="detail-item">
              <span className="detail-label">Speed</span>
              <span className="detail-value">
                {selectedBus.eta.current_speed_kmh ? `${selectedBus.eta.current_speed_kmh} km/h` : 'N/A'}
              </span>
            </div>
            <div className="detail-item">
              <span className="detail-label">Remaining</span>
              <span className="detail-value">
                {selectedBus.eta.remaining_distance_m
                  ? `${(selectedBus.eta.remaining_distance_m / 1000).toFixed(1)} km`
                  : 'N/A'}
              </span>
            </div>
            <div className="detail-item">
              <span className="detail-label">Next Stop</span>
              <span className="detail-value">{selectedBus.eta.next_stop || 'N/A'}</span>
            </div>
            <div className="detail-item highlight">
              <span className="detail-label">ETA to {selectedBus.eta.destination}</span>
              <span className="detail-value eta-big">
                {selectedBus.eta.eta_to_destination_min} min
                <span className="eta-time">({selectedBus.eta.arrival_time_local})</span>
              </span>
            </div>
            <div className="detail-item">
              <span className="detail-label">ETA Source</span>
              <span className="detail-value">
                {selectedBus.eta.eta_source === 'live_gps' ? '📡 Live GPS Data' :
                 selectedBus.eta.eta_source === 'historical_speed' ? '📊 Historical Speed Data' :
                 '🤖 ML Prediction'}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function _popupContent(bus) {
  const modeLabel = bus.mode === 'GPS_ACTIVE' ? '🟢 GPS Active' :
                   bus.mode === 'GPS_STALE' ? '🟠 GPS Stale' : '🟡 Predicted';
  const speed = bus.speed != null ? `${bus.speed.toFixed(1)} km/h` : 'N/A';

  return `
    <div style="font-family: sans-serif; font-size: 13px;">
      <strong>🚌 ${bus.bus_id}</strong><br/>
      ${bus.route_name || bus.route_id || 'N/A'}<br/>
      ${modeLabel}<br/>
      Speed: ${speed}<br/>
      ${bus.last_gps_timestamp ? `Last GPS: ${new Date(bus.last_gps_timestamp).toLocaleTimeString()}` : ''}
    </div>
  `;
}
