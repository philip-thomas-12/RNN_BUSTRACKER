import { MapPin, Clock, Wifi, WifiOff, Navigation, Gauge } from 'lucide-react';

export default function BusPanel({ buses }) {
  if (!buses || buses.length === 0) {
    return (
      <div className="bus-panel">
        <div className="bus-panel-empty">No buses tracked yet. Start sending GPS telemetry.</div>
      </div>
    );
  }

  return (
    <div className="bus-panel">
      <div className="bus-panel-header">
        <Navigation size={16} />
        <span>Tracked Buses ({buses.length})</span>
      </div>

      <div className="bus-list">
        {buses.map((bus) => {
          const isActive = bus.mode === 'GPS_ACTIVE';
          const modeClass = isActive ? 'bus-active' : bus.mode === 'GPS_STALE' ? 'bus-stale' : 'bus-predicted';

          return (
            <div key={bus.bus_id} className={`bus-card ${modeClass}`}>
              <div className="bus-card-header">
                <span className="bus-id">{bus.bus_id}</span>
                <span className={`bus-mode-badge ${modeClass}`}>
                  {isActive ? '🟢 GPS' : bus.mode === 'GPS_STALE' ? '🟠 Stale' : '🟡 Predicted'}
                </span>
              </div>

              <div className="bus-card-body">
                <div className="bus-detail">
                  <MapPin size={12} />
                  {bus.latitude?.toFixed(4)}, {bus.longitude?.toFixed(4)}
                </div>
                <div className="bus-detail">
                  <Gauge size={12} />
                  {bus.speed != null ? `${bus.speed.toFixed(1)} km/h` : 'N/A'}
                </div>
                <div className="bus-detail">
                  <Clock size={12} />
                  {bus.last_gps_timestamp
                    ? new Date(bus.last_gps_timestamp).toLocaleTimeString()
                    : 'No GPS'
                  }
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
