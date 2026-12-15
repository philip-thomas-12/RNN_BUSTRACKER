import { useState, useRef } from 'react';
import { Search, MapPin, Navigation, X, Wifi, WifiOff, Locate } from 'lucide-react';

const API_URL = window.location.hostname === 'localhost'
  ? 'http://127.0.0.1:5001'
  : window.location.origin;

// Popular Kochi locations for quick select
const QUICK_LOCATIONS = [
  { name: 'Kochi Town Bus Stand', lat: 9.9312, lng: 76.2673 },
  { name: 'Ernakulam Town', lat: 9.9690, lng: 76.2750 },
  { name: 'Palarivattom', lat: 9.9820, lng: 76.3012 },
  { name: 'Aluva', lat: 10.1070, lng: 76.3520 },
  { name: 'Kakkanad', lat: 10.0120, lng: 76.3500 },
  { name: 'Fort Kochi', lat: 9.9646, lng: 76.2335 },
  { name: 'Vytilla', lat: 9.9628, lng: 76.2850 },
  { name: 'Edappally', lat: 10.0048, lng: 76.3080 },
  { name: 'Kalamassery', lat: 10.0335, lng: 76.3110 },
  { name: 'Infopark', lat: 10.0200, lng: 76.3620 },
  { name: 'Mattancherry', lat: 9.9580, lng: 76.2588 },
  { name: 'Pettah', lat: 9.9380, lng: 76.2980 },
];

export default function SearchPanel({
  startPoint, endPoint, onStartChange, onEndPointChange,
  selectingMode, onSelectingMode, onSearch, searching, onClear, connected
}) {
  const [startQuery, setStartQuery] = useState('');
  const [endQuery, setEndQuery] = useState('');
  const [showStartSuggestions, setShowStartSuggestions] = useState(false);
  const [showEndSuggestions, setShowEndSuggestions] = useState(false);

  const filterSuggestions = (query) => {
    if (!query) return QUICK_LOCATIONS;
    return QUICK_LOCATIONS.filter(loc =>
      loc.name.toLowerCase().includes(query.toLowerCase())
    );
  };

  const selectLocation = (loc, which) => {
    const point = { lat: loc.lat, lng: loc.lng, name: loc.name };
    if (which === 'start') {
      onStartChange(point);
      setStartQuery(loc.name);
      setShowStartSuggestions(false);
    } else {
      onEndPointChange(point);
      setEndQuery(loc.name);
      setShowEndSuggestions(false);
    }
  };

  const useMyLocation = (which) => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const point = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          name: 'My Location',
        };
        if (which === 'start') {
          onStartChange(point);
          setStartQuery('My Location');
        } else {
          onEndPointChange(point);
          setEndQuery('My Location');
        }
      },
      () => alert('Could not get your location. Please enable GPS.'),
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  return (
    <div className="search-panel">
      {/* Connection status */}
      <div className="search-panel-header">
        <div className="app-brand">
          <span className="brand-icon">🚌</span>
          <span className="brand-name">BusTracker</span>
        </div>
        <span className={`conn-badge ${connected ? 'live' : 'offline'}`}>
          {connected ? <><Wifi size={10} /> Live</> : <><WifiOff size={10} /> Offline</>}
        </span>
      </div>

      {/* Start point */}
      <div className={`search-input-group ${selectingMode === 'start' ? 'active' : ''}`}>
        <div className="input-icon start-icon">●</div>
        <div className="input-wrapper">
          <input
            type="text"
            placeholder={selectingMode === 'start' ? 'Tap on the map...' : 'Starting location'}
            value={startQuery}
            onChange={(e) => {
              setStartQuery(e.target.value);
              setShowStartSuggestions(true);
            }}
            onFocus={() => setShowStartSuggestions(true)}
            onBlur={() => setTimeout(() => setShowStartSuggestions(false), 200)}
            readOnly={selectingMode === 'start'}
          />
          {startPoint && (
            <button className="input-clear" onClick={() => {
              onStartChange(null);
              setStartQuery('');
            }}>
              <X size={14} />
            </button>
          )}
        </div>
        <div className="input-actions">
          <button
            className={`action-btn ${selectingMode === 'start' ? 'active' : ''}`}
            onClick={() => onSelectingMode(selectingMode === 'start' ? null : 'start')}
            title="Click on map to select"
          >
            <MapPin size={14} />
          </button>
          <button className="action-btn" onClick={() => useMyLocation('start')} title="Use my location">
            <Locate size={14} />
          </button>
        </div>
        {showStartSuggestions && !selectingMode && (
          <div className="suggestions-dropdown">
            {filterSuggestions(startQuery).map((loc, i) => (
              <div key={i} className="suggestion-item" onMouseDown={() => selectLocation(loc, 'start')}>
                <MapPin size={12} />
                <span>{loc.name}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Connecting line */}
      <div className="input-connector" />

      {/* End point */}
      <div className={`search-input-group ${selectingMode === 'end' ? 'active' : ''}`}>
        <div className="input-icon end-icon">●</div>
        <div className="input-wrapper">
          <input
            type="text"
            placeholder={selectingMode === 'end' ? 'Tap on the map...' : 'Destination'}
            value={endQuery}
            onChange={(e) => {
              setEndQuery(e.target.value);
              setShowEndSuggestions(true);
            }}
            onFocus={() => setShowEndSuggestions(true)}
            onBlur={() => setTimeout(() => setShowEndSuggestions(false), 200)}
            readOnly={selectingMode === 'end'}
          />
          {endPoint && (
            <button className="input-clear" onClick={() => {
              onEndPointChange(null);
              setEndQuery('');
            }}>
              <X size={14} />
            </button>
          )}
        </div>
        <div className="input-actions">
          <button
            className={`action-btn ${selectingMode === 'end' ? 'active' : ''}`}
            onClick={() => onSelectingMode(selectingMode === 'end' ? null : 'end')}
            title="Click on map to select"
          >
            <MapPin size={14} />
          </button>
          <button className="action-btn" onClick={() => useMyLocation('end')} title="Use my location">
            <Locate size={14} />
          </button>
        </div>
        {showEndSuggestions && !selectingMode && (
          <div className="suggestions-dropdown">
            {filterSuggestions(endQuery).map((loc, i) => (
              <div key={i} className="suggestion-item" onMouseDown={() => selectLocation(loc, 'end')}>
                <MapPin size={12} />
                <span>{loc.name}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Action buttons */}
      <div className="search-actions">
        {startPoint && endPoint && (
          <button className="clear-btn" onClick={onClear}>Clear</button>
        )}
      </div>

      {/* Quick hint */}
      {selectingMode && (
        <div className="selecting-hint">
          <Navigation size={12} />
          Tap anywhere on the map to select {selectingMode === 'start' ? 'starting point' : 'destination'}
        </div>
      )}
    </div>
  );
}
