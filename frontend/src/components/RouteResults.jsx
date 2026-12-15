import { Clock, MapPin, Bus, ChevronUp, ChevronDown, Route, ArrowRight } from 'lucide-react';
import { useState } from 'react';

export default function RouteResults({ results, selectedRoute, onSelectRoute, startPoint, endPoint }) {
  const [expanded, setExpanded] = useState(true);

  if (!results || (!results.routes || results.routes.length === 0)) {
    if (results && results.total_found === 0) {
      return (
        <div className="route-results-panel">
          <div className="results-header" onClick={() => setExpanded(!expanded)}>
            <div className="results-title">
              <Route size={16} />
              <span>No routes found between these points</span>
            </div>
          </div>
          <div className="results-empty">
            <p>Try selecting locations closer to bus stops.</p>
            <p className="hint">Available areas: Kochi Town, Ernakulam, Palarivattom, Aluva, Kakkanad</p>
          </div>
        </div>
      );
    }
    return null;
  }

  return (
    <div className={`route-results-panel ${expanded ? 'expanded' : 'collapsed'}`}>
      {/* Header */}
      <div className="results-header" onClick={() => setExpanded(!expanded)}>
        <div className="results-title">
          <Route size={16} />
          <span>{results.total_found} route{results.total_found !== 1 ? 's' : ''} found</span>
        </div>
        <div className="results-toggle">
          {expanded ? <ChevronDown size={16} /> : <ChevronUp size={16} />}
        </div>
      </div>

      {/* Route list */}
      {expanded && (
        <div className="results-list">
          {results.routes.map((route, idx) => (
            <div
              key={route.route_id}
              className={`route-card ${selectedRoute?.route_id === route.route_id ? 'selected' : ''}`}
              onClick={() => onSelectRoute(
                selectedRoute?.route_id === route.route_id ? null : route
              )}
            >
              {/* Route header */}
              <div className="route-card-header">
                <div className="route-badge" style={{ background: _routeColor(route.route_id) }}>
                  {route.route_id}
                </div>
                <div className="route-info">
                  <div className="route-name">{route.route_name}</div>
                  <div className="route-endpoints">
                    {route.start_stop.name} <ArrowRight size={10} /> {route.end_stop.name}
                  </div>
                </div>
                <div className="route-time">
                  <div className="time-value">{route.total_travel_time_min} min</div>
                  <div className="time-label">travel time</div>
                </div>
              </div>

              {/* Walk distances */}
              <div className="route-walk-info">
                <span className="walk-badge">🚶 {Math.round(route.start_stop.walk_distance_m)}m walk to {route.start_stop.name}</span>
                <span className="walk-badge">🚶 {Math.round(route.end_stop.walk_distance_m)}m walk from {route.end_stop.name}</span>
              </div>

              {/* Active buses */}
              {route.active_buses.length > 0 ? (
                <div className="route-buses">
                  {route.active_buses.map((bus) => (
                    <div key={bus.bus_id} className="route-bus-item">
                      <div className="bus-id-badge">🚌 {bus.bus_id}</div>
                      <div className={`bus-mode mode-${bus.mode.toLowerCase().replace('_', '-')}`}>
                        {bus.mode === 'GPS_ACTIVE' ? '🟢 Live' :
                         bus.mode === 'GPS_STALE' ? '🟠 Stale' : '🟡 Predicted'}
                      </div>
                      {bus.eta && (
                        <div className="bus-eta">
                          <Clock size={11} />
                          ETA {bus.eta.eta_to_destination_min} min
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="route-no-buses">No active buses on this route right now</div>
              )}

              {/* Segment details (when expanded/selected) */}
              {selectedRoute?.route_id === route.route_id && (
                <div className="route-segments">
                  <div className="segments-title">Route Stops</div>
                  {route.intermediate_stops.map((stop, i) => (
                    <div key={i} className="segment-stop">
                      <div className="segment-dot" />
                      <div className="segment-info">
                        <span className="segment-name">{stop.name}</span>
                        {route.segment_etas[i - 1] && i > 0 && (
                          <span className="segment-time">
                            {route.segment_etas[i - 1].travel_time_min} min • {Math.round(route.segment_etas[i - 1].distance_m)}m
                          </span>
                        )}
                        {i === 0 && <span className="segment-time start-stop">Start here</span>}
                      </div>
                    </div>
                  ))}
                  {/* Total */}
                  <div className="segment-total">
                    <span>Total: {Math.round(route.travel_distance_m / 1000 * 10) / 10} km</span>
                    <span>• {route.total_travel_time_min} min</span>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function _routeColor(routeId) {
  const colors = {
    'KCH-ALV': '#3b82f6',
    'KCH-ERN': '#8b5cf6',
    'KCH-KKD': '#ef4444',
  };
  return colors[routeId] || '#6b7280';
}
