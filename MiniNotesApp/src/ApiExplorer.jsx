import React, { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import './ApiExplorer.css';

function ApiExplorer() {
  const storedUser = JSON.parse(localStorage.getItem('user') || 'null');
  const [email, setEmail] = useState(storedUser?.email || '');
  const [password, setPassword] = useState('');
  const [token, setToken] = useState('');
  const [notesJson, setNotesJson] = useState(null);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  if (!storedUser) {
    return <Navigate to="/Login" replace />;
  }

  if (!storedUser.isAdmin) {
    return <Navigate to="/Dashboard" replace />;
  }

  const handleGetTokenAndFetch = async (e) => {
    e.preventDefault();
    setErrorMessage('');
    setStatusMessage('Requesting JWT token...');

    try {
      const authRes = await fetch('http://127.0.0.1:5000/api/auth/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      const authData = await authRes.json();

      if (!authRes.ok) {
        setStatusMessage('');
        setErrorMessage(authData.error || 'Authentication failed.');
        return;
      }

      setToken(authData.token);
      setStatusMessage('Token issued (200 OK). Fetching /api/notes with Bearer token...');

      const notesRes = await fetch('http://127.0.0.1:5000/api/notes', {
        method: 'GET',
        headers: {
          Authorization: `Bearer ${authData.token}`,
        },
      });
      const notesData = await notesRes.json();

      if (!notesRes.ok) {
        setStatusMessage('');
        setErrorMessage(notesData.error || 'Failed to fetch notes.');
        return;
      }

      setNotesJson(notesData);
      setStatusMessage(`Loaded ${notesData.length} note(s) via REST API (200 OK).`);
    } catch (err) {
      setStatusMessage('');
      setErrorMessage('Cannot connect to Flask server on http://127.0.0.1:5000.');
    }
  };

  return (
    <div className="api-explorer-page">
      <div className="api-explorer-container">
        <header className="api-explorer-header">
          <div>
            <h1 className="api-explorer-title">Mini Notes App with REST API Client (fetch)</h1>
            <p className="api-explorer-subtitle">
              Loads notes via <code className="api-inline-code">GET /api/notes</code> using an{' '}
              <code className="api-inline-code">Authorization: Bearer</code> JWT header.
            </p>
          </div>

          <Link to="/Dashboard" className="api-back-btn">
            ← Back to Web UI
          </Link>
        </header>

        <form onSubmit={handleGetTokenAndFetch} className="api-card">
          <div className="api-form-row">
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="api-input"
            />
            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              className="api-input"
            />
            <button type="submit" className="api-submit-btn">
              Fetch Notes via API
            </button>
          </div>

          {statusMessage && <div className="api-banner success">{statusMessage}</div>}
          {errorMessage && <div className="api-banner error">{errorMessage}</div>}
        </form>

        {token && (
          <section className="api-card">
            <h3 className="api-card-title">Bearer Token</h3>
            <pre className="api-code-block token">Authorization: Bearer {token}</pre>
          </section>
        )}

        {notesJson && (
          <section className="api-card">
            <h3 className="api-card-title">
              JSON Response from <code className="api-inline-code">GET /api/notes</code>
            </h3>
            <pre className="api-code-block">{JSON.stringify(notesJson, null, 2)}</pre>
          </section>
        )}
      </div>
    </div>
  );
}

export default ApiExplorer;