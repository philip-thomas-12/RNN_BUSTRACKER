import { useState } from 'react';
import { AlertTriangle, CheckCircle, Settings, Play } from 'lucide-react';

const API_URL = window.location.hostname === 'localhost'
  ? 'http://127.0.0.1:5001'
  : window.location.origin;

export default function SimulationControls({ buses, onAction }) {
  const [selectedBus, setSelectedBus] = useState('');
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const simulateFailure = async () => {
    if (!selectedBus) return;
    setLoading(true);
    setError('');
    setMessage('');

    try {
      const res = await fetch(`${API_URL}/api/simulate/gps-failure`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bus_id: selectedBus }),
      });
      const data = await res.json();
      setMessage(data.message + ' — ' + (data.note || ''));
      onAction?.();
    } catch {
      setError('Failed to simulate GPS failure');
    } finally {
      setLoading(false);
    }
  };

  const simulateRecovery = async () => {
    if (!selectedBus) return;
    setLoading(true);
    setError('');
    setMessage('');

    try {
      const res = await fetch(`${API_URL}/api/simulate/gps-recovery`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bus_id: selectedBus }),
      });
      const data = await res.json();
      setMessage(data.message + ' — ' + (data.note || ''));
      onAction?.();
    } catch {
      setError('Failed to simulate GPS recovery');
    } finally {
      setLoading(false);
    }
  };

  const runSimulator = async () => {
    if (!selectedBus) return;
    setLoading(true);
    setError('');
    setMessage('');

    try {
      const res = await fetch(`${API_URL}/api/simulate/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bus_id: selectedBus }),
      });
      const data = await res.json();
      setMessage(data.message || 'Simulation started');
      onAction?.();
    } catch {
      setError('Failed to start simulator');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="sim-controls">
      <div className="sim-header">
        <Settings size={16} />
        <span>Demo Controls</span>
      </div>

      <div className="sim-form">
        <select
          className="sim-select"
          value={selectedBus}
          onChange={(e) => setSelectedBus(e.target.value)}
        >
          <option value="">Select a bus...</option>
          {buses?.map((b) => (
            <option key={b.bus_id} value={b.bus_id}>
              {b.bus_id} — {b.mode === 'GPS_ACTIVE' ? '🟢' : '🟠'} {b.mode}
            </option>
          ))}
        </select>

        <div className="sim-buttons">
          <button
            className="sim-btn sim-btn-fail"
            onClick={simulateFailure}
            disabled={loading || !selectedBus}
          >
            <AlertTriangle size={14} />
            GPS Failure
          </button>
          <button
            className="sim-btn sim-btn-recover"
            onClick={simulateRecovery}
            disabled={loading || !selectedBus}
          >
            <CheckCircle size={14} />
            Restore GPS
          </button>
        </div>

        <button
          className="sim-btn sim-btn-run"
          onClick={runSimulator}
          disabled={loading || !selectedBus}
        >
          <Play size={14} />
          Run GPS Simulator
        </button>
      </div>

      {message && <div className="sim-message sim-info">{message}</div>}
      {error && <div className="sim-message sim-error">{error}</div>}

      <div className="sim-hint">
        <strong>How to demo:</strong> Click "Run GPS Simulator" to see a bus move along the route.
        Then click "GPS Failure" to see it switch to prediction mode.
      </div>
    </div>
  );
}
