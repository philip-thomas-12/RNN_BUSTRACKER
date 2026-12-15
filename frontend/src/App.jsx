import { useState, useEffect, useRef, useCallback } from 'react';
import { io } from 'socket.io-client';
import BusMap from './components/BusMap';
import SearchPanel from './components/SearchPanel';
import RouteResults from './components/RouteResults';
import './index.css';

const API_URL = window.location.hostname === 'localhost'
  ? 'http://127.0.0.1:5001'
  : window.location.origin;

function App() {
  const [buses, setBuses] = useState([]);
  const [routes, setRoutes] = useState([]);
  const [connected, setConnected] = useState(false);
  const [busHistory, setBusHistory] = useState({});

  // Search state
  const [startPoint, setStartPoint] = useState(null); // {lat, lng, name}
  const [endPoint, setEndPoint] = useState(null);
  const [searchResults, setSearchResults] = useState(null);
  const [searching, setSearching] = useState(false);
  const [selectingMode, setSelectingMode] = useState(null); // 'start' | 'end' | null
  const [selectedRoute, setSelectedRoute] = useState(null);

  const socketRef = useRef(null);

  // ── WebSocket ───────────────────────────────────────────────────────────
  useEffect(() => {
    const socket = io(API_URL, {
      transports: ['websocket', 'polling'],
      reconnection: true,
    });
    socketRef.current = socket;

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

  // ── Fetch initial data ──────────────────────────────────────────────────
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

  // ── Route search ────────────────────────────────────────────────────────
  const searchRoutes = useCallback(async () => {
    if (!startPoint || !endPoint) return;
    setSearching(true);
    try {
      const params = new URLSearchParams({
        start_lat: startPoint.lat,
        start_lng: startPoint.lng,
        end_lat: endPoint.lat,
        end_lng: endPoint.lng,
      });
      const res = await fetch(`${API_URL}/api/routes/search?${params}`);
      const data = await res.json();
      setSearchResults(data);
    } catch (err) {
      console.error('Search failed:', err);
    } finally {
      setSearching(false);
    }
  }, [startPoint, endPoint]);

  // Auto-search when both points are set
  useEffect(() => {
    if (startPoint && endPoint) {
      searchRoutes();
    }
  }, [startPoint, endPoint, searchRoutes]);

  // ── Map click handler ───────────────────────────────────────────────────
  const handleMapClick = useCallback((lat, lng) => {
    if (selectingMode === 'start') {
      setStartPoint({ lat, lng, name: 'Selected point' });
      setSelectingMode(null);
    } else if (selectingMode === 'end') {
      setEndPoint({ lat, lng, name: 'Selected point' });
      setSelectingMode(null);
    }
  }, [selectingMode]);

  // ── Clear search ────────────────────────────────────────────────────────
  const clearSearch = useCallback(() => {
    setStartPoint(null);
    setEndPoint(null);
    setSearchResults(null);
    setSelectedRoute(null);
    setSelectingMode(null);
  }, []);

  return (
    <div className="app-container">
      {/* Map takes full screen */}
      <BusMap
        buses={buses}
        busHistory={busHistory}
        startPoint={startPoint}
        endPoint={endPoint}
        selectedRoute={selectedRoute}
        onMapClick={handleMapClick}
        selectingMode={selectingMode}
        allRoutes={routes}
      />

      {/* Floating search panel — top left */}
      <SearchPanel
        startPoint={startPoint}
        endPoint={endPoint}
        onStartChange={setStartPoint}
        onEndPointChange={setEndPoint}
        selectingMode={selectingMode}
        onSelectingMode={setSelectingMode}
        onSearch={searchRoutes}
        searching={searching}
        onClear={clearSearch}
        connected={connected}
      />

      {/* Route results — bottom sheet */}
      <RouteResults
        results={searchResults}
        selectedRoute={selectedRoute}
        onSelectRoute={setSelectedRoute}
        startPoint={startPoint}
        endPoint={endPoint}
      />
    </div>
  );
}

export default App;
