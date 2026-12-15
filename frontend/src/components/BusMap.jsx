import { useEffect, useRef, useCallback } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Fix Leaflet default marker icons in Vite/Webpack
delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
  iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
  shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});

// ── Kochi Route stops (from backend/routes.py) ────────────────────────────
const ROUTE_STOPS = {
  'KCH-ALV': [
    { lat: 9.9312, lng: 76.2673, name: 'Kochi Town Bus Stand' },
    { lat: 9.9470, lng: 76.2730, name: 'Ernakulam South' },
    { lat: 9.9628, lng: 76.2850, name: 'Vytilla' },
    { lat: 9.9820, lng: 76.3012, name: 'Palarivattom' },
    { lat: 10.0048, lng: 76.3080, name: 'Edappally' },
    { lat: 10.0335, lng: 76.3110, name: 'Kalamassery' },
    { lat: 10.1070, lng: 76.3520, name: 'Aluva' },
  ],
  'KCH-ERN': [
    { lat: 9.9646, lng: 76.2335, name: 'Fort Kochi' },
    { lat: 9.9580, lng: 76.2588, name: 'Mattancherry' },
    { lat: 9.9690, lng: 76.2750, name: 'Ernakulam Town' },
    { lat: 9.9470, lng: 76.2730, name: 'South Railway Station' },
    { lat: 9.9628, lng: 76.2850, name: 'Vytilla Junction' },
    { lat: 9.9380, lng: 76.2980, name: 'Pettah' },
  ],
  'KCH-KKD': [
    { lat: 9.9690, lng: 76.2750, name: 'Ernakulam Town' },
    { lat: 9.9820, lng: 76.3012, name: 'Palarivattom' },
    { lat: 9.9890, lng: 76.3200, name: 'Puthiyaplackam' },
    { lat: 9.9960, lng: 76.3390, name: 'Thrikkakkara' },
    { lat: 10.0120, lng: 76.3500, name: 'Kakkanad' },
    { lat: 10.0200, lng: 76.3620, name: 'Infopark' },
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

function createSelectIcon(color) {
  return L.divIcon({
    className: 'select-marker',
    html: `
      <div style="
        background: ${color};
        color: white;
        width: 28px;
        height: 28px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 14px;
        border: 3px solid white;
        box-shadow: 0 2px 8px rgba(0,0,0,0.3);
        font-weight: bold;
      ">●</div>
    `,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

export default function BusMap({
  buses, busHistory, startPoint, endPoint,
  selectedRoute, onMapClick, selectingMode, allRoutes
}) {
  const mapRef = useRef(null);
  const mapInstance = useRef(null);
  const markersRef = useRef({});
  const trailsRef = useRef({});
  const routeLinesRef = useRef({});
  const selectMarkersRef = useRef({ start: null, end: null });
  const selectedRouteLineRef = useRef(null);

  // ── Initialize Map ────────────────────────────────────────────────────────
  useEffect(() => {
    if (mapInstance.current) return;

    const map = L.map(mapRef.current, {
      center: [9.96, 76.30],
      zoom: 12,
      zoomControl: false,
      attributionControl: false,
    });

    // Dark-themed tile layer
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
    }).addTo(map);

    // Zoom control on bottom right
    L.control.zoom({ position: 'bottomright' }).addTo(map);

    // Draw all route polylines (dimmed by default)
    Object.entries(ROUTE_STOPS).forEach(([routeId, stops]) => {
      const latlngs = stops.map(s => [s.lat, s.lng]);
      const line = L.polyline(latlngs, {
        color: ROUTE_COLORS[routeId] || '#888',
        weight: 3,
        opacity: 0.35,
        dashArray: '8, 6',
      }).addTo(map);

      routeLinesRef.current[routeId] = line;

      // Stop markers (small circles)
      stops.forEach((stop, idx) => {
        const circle = L.circleMarker([stop.lat, stop.lng], {
          radius: 4,
          fillColor: ROUTE_COLORS[routeId] || '#888',
          color: '#fff',
          weight: 1,
          opacity: 0.7,
          fillOpacity: 0.7,
        }).addTo(map);

        circle.bindTooltip(stop.name, {
          permanent: false,
          direction: 'top',
          offset: [0, -6],
          className: 'stop-tooltip',
        });
      });
    });

    // Click handler for map
    map.on('click', (e) => {
      if (selectingMode) {
        onMapClick(e.latlng.lat, e.latlng.lng);
      }
    });

    mapInstance.current = map;

    return () => {
      map.remove();
      mapInstance.current = null;
    };
  }, []);

  // ── Update map click handler when selectingMode changes ─────────────────
  useEffect(() => {
    const map = mapInstance.current;
    if (!map) return;

    // Remove old handler and add new one
    map.off('click');
    map.on('click', (e) => {
      if (selectingMode) {
        onMapClick(e.latlng.lat, e.latlng.lng);
      }
    });

    // Change cursor when in selecting mode
    const container = map.getContainer();
    if (selectingMode) {
      container.style.cursor = 'crosshair';
    } else {
      container.style.cursor = '';
    }
  }, [selectingMode, onMapClick]);

  // ── Update Bus Markers ────────────────────────────────────────────────────
  useEffect(() => {
    if (!mapInstance.current || !buses) return;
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
          .bindPopup(_popupContent(bus), { className: 'bus-popup' });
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

  // ── Update GPS Trails ─────────────────────────────────────────────────────
  useEffect(() => {
    if (!mapInstance.current || !busHistory) return;
    const map = mapInstance.current;

    Object.entries(busHistory).forEach(([busId, points]) => {
      if (!points || points.length < 2) return;
      const validPoints = points
        .filter(p => p.latitude && p.longitude)
        .map(p => [p.latitude, p.longitude]);

      if (validPoints.length < 2) return;

      if (trailsRef.current[busId]) {
        trailsRef.current[busId].setLatLngs(validPoints);
      } else {
        trailsRef.current[busId] = L.polyline(validPoints, {
          color: '#10b981',
          weight: 2,
          opacity: 0.5,
        }).addTo(map);
      }
    });
  }, [busHistory]);

  // ── Update Start/End markers ──────────────────────────────────────────────
  useEffect(() => {
    const map = mapInstance.current;
    if (!map) return;

    // Start marker
    if (startPoint) {
      const pos = [startPoint.lat, startPoint.lng];
      if (selectMarkersRef.current.start) {
        selectMarkersRef.current.start.setLatLng(pos);
      } else {
        selectMarkersRef.current.start = L.marker(pos, {
          icon: createSelectIcon('#10b981'),
          zIndexOffset: 1000,
        }).addTo(map).bindPopup('Start');
      }
    } else if (selectMarkersRef.current.start) {
      map.removeLayer(selectMarkersRef.current.start);
      selectMarkersRef.current.start = null;
    }

    // End marker
    if (endPoint) {
      const pos = [endPoint.lat, endPoint.lng];
      if (selectMarkersRef.current.end) {
        selectMarkersRef.current.end.setLatLng(pos);
      } else {
        selectMarkersRef.current.end = L.marker(pos, {
          icon: createSelectIcon('#ef4444'),
          zIndexOffset: 1000,
        }).addTo(map).bindPopup('Destination');
      }
    } else if (selectMarkersRef.current.end) {
      map.removeLayer(selectMarkersRef.current.end);
      selectMarkersRef.current.end = null;
    }

    // Fit bounds if both points exist
    if (startPoint && endPoint) {
      const bounds = L.latLngBounds([
        [startPoint.lat, startPoint.lng],
        [endPoint.lat, endPoint.lng],
      ]);
      map.fitBounds(bounds, { padding: [50, 50] });
    }
  }, [startPoint, endPoint]);

  // ── Highlight selected route ──────────────────────────────────────────────
  useEffect(() => {
    const map = mapInstance.current;
    if (!map) return;

    // Remove previous selection highlight
    if (selectedRouteLineRef.current) {
      map.removeLayer(selectedRouteLineRef.current);
      selectedRouteLineRef.current = null;
    }

    // Reset all routes to dimmed
    Object.values(routeLinesRef.current).forEach(line => {
      line.setStyle({ opacity: 0.35, weight: 3 });
    });

    // Highlight selected route
    if (selectedRoute) {
      const stops = ROUTE_STOPS[selectedRoute];
      if (stops) {
        const latlngs = stops.map(s => [s.lat, s.lng]);
        selectedRouteLineRef.current = L.polyline(latlngs, {
          color: ROUTE_COLORS[selectedRoute] || '#3b82f6',
          weight: 5,
          opacity: 0.9,
        }).addTo(map);

        // Brighten the base route line too
        if (routeLinesRef.current[selectedRoute]) {
          routeLinesRef.current[selectedRoute].setStyle({ opacity: 0.8, weight: 4 });
        }
      }
    }
  }, [selectedRoute]);

  return (
    <div className="map-container" ref={mapRef} />
  );
}

function _popupContent(bus) {
  const modeLabel = bus.mode === 'GPS_ACTIVE' ? '🟢 GPS Active' :
                   bus.mode === 'GPS_STALE' ? '🟠 GPS Stale' : '🟡 Predicted';
  const speed = bus.speed != null ? `${bus.speed.toFixed(1)} km/h` : 'N/A';

  return `
    <div class="bus-popup-content">
      <div class="popup-bus-id">🚌 ${bus.bus_id}</div>
      <div class="popup-route">${bus.route_name || bus.route_id || 'N/A'}</div>
      <div class="popup-mode">${modeLabel}</div>
      <div class="popup-speed">Speed: ${speed}</div>
      ${bus.last_gps_timestamp ? `<div class="popup-time">Last update: ${new Date(bus.last_gps_timestamp).toLocaleTimeString()}</div>` : ''}
    </div>
  `;
}
