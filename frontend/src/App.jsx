import { useEffect, useMemo, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import 'leaflet.heat'
import {
  CircleMarker,
  GeoJSON,
  MapContainer,
  TileLayer,
  useMap,
} from 'react-leaflet'
import './App.css'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const DEFAULT_FORM = {
  origin: 'Coimbatore, Tamil Nadu',
  destination: 'Tiruppur, Tamil Nadu',
  departure_time: toLocalDateTimeInput(new Date(Date.now() + 60 * 60 * 1000)),
  load_weight_lb: '25000',
  checkpoint_interval_miles: '25',
}

function toLocalDateTimeInput(date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000)
  return local.toISOString().slice(0, 16)
}

function formatDuration(seconds) {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.round((seconds % 3600) / 60)
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`
}

function formatTime(value) {
  if (!value) return '—'
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    day: 'numeric',
    month: 'short',
  }).format(new Date(value))
}

function titleCase(value = '') {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function riskTone(value = 'unknown') {
  return `risk-${value.replaceAll('_', '-')}`
}

function getForecastAt(checkpoint, offset) {
  const forecast = checkpoint?.forecast
  if (!forecast?.time?.length) return null
  const times = forecast.time
  // The slider represents an absolute hour in the stored 48-hour forecast.
  const index = Math.max(0, Math.min(times.length - 1, offset))
  return {
    time: times[index],
    wind: forecast.wind_speed_mph?.[index],
    rain: forecast.rain_in_per_hour?.[index],
    snow: forecast.snowfall_in_per_hour?.[index],
  }
}

function forecastRisk(weather, loadWeight = 0) {
  if (!weather || weather.wind == null || weather.rain == null || weather.snow == null) return 'unknown'
  const classify = (value, thresholds, inclusive = false) => {
    if (value < thresholds[0]) return 0
    if (value < thresholds[1]) return 1
    if (value < thresholds[2]) return 2
    if (value < thresholds[3] || (inclusive && value === thresholds[3])) return 3
    return 4
  }
  let windScore = classify(weather.wind, [25, 35, 45, 55])
  if (weather.wind >= 55) windScore = 4
  else if (weather.wind >= 45 && loadWeight > 30000) windScore = 4
  else if (weather.wind >= 35 && loadWeight > 40000) windScore = Math.max(windScore, 3)
  const score = Math.max(
    windScore,
    classify(weather.rain, [0.1, 0.25, 0.5, 1], true),
    classify(weather.snow, [0.5, 1, 2, 3], true),
  )
  return ['low', 'moderate', 'high', 'severe', 'no_travel'][score]
}

function FitRouteBounds({ geometry }) {
  const map = useMap()
  useEffect(() => {
    if (!geometry?.coordinates?.length) return
    const bounds = L.geoJSON(geometry).getBounds()
    if (bounds.isValid()) map.fitBounds(bounds, { padding: [28, 28] })
  }, [geometry, map])
  return null
}

function HeatLayer({ points }) {
  const map = useMap()
  useEffect(() => {
    if (!points.length || !L.heatLayer) return undefined
    const layer = L.heatLayer(points, {
      radius: 34,
      blur: 24,
      maxZoom: 10,
      minOpacity: 0.28,
    }).addTo(map)
    return () => map.removeLayer(layer)
  }, [map, points])
  return null
}

function RouteMap({ route, selectedHour, loadWeight }) {
  const checkpoints = useMemo(
    () => route?.checkpoints || [],
    [route?.checkpoints]
  )

  const heatPoints = useMemo(() => checkpoints.flatMap((checkpoint) => {
    const weather = getForecastAt(checkpoint, selectedHour)
    const risk = forecastRisk(weather, loadWeight)
    const intensity = {
      low: 0.18,
      moderate: 0.4,
      high: 0.65,
      severe: 0.85,
      no_travel: 1,
      unknown: 0.12,
    }[risk]
    return [[checkpoint.latitude, checkpoint.longitude, intensity]]
  }), [checkpoints, selectedHour, loadWeight])

  const center = checkpoints.length
    ? [checkpoints[0].latitude, checkpoints[0].longitude]
    : [11.0168, 76.9558]

  return (
    <MapContainer center={center} zoom={9} scrollWheelZoom className="route-map">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FitRouteBounds geometry={route?.geometry} />
      {route?.geometry && <GeoJSON key={route.route_id} data={route.geometry} style={{ color: '#38bdf8', weight: 5, opacity: 0.9 }} />}
      <HeatLayer points={heatPoints} />
      {checkpoints.map((checkpoint) => {
        const weather = getForecastAt(checkpoint, selectedHour)
        const risk = forecastRisk(weather, loadWeight)
        const colors = {
          low: '#22c55e',
          moderate: '#eab308',
          high: '#f97316',
          severe: '#ef4444',
          no_travel: '#991b1b',
          unknown: '#94a3b8',
        }
        return (
          <CircleMarker
            key={`${route.route_id}-${checkpoint.checkpoint_number}`}
            center={[checkpoint.latitude, checkpoint.longitude]}
            radius={6}
            pathOptions={{ color: '#fff', weight: 2, fillColor: colors[risk], fillOpacity: 1 }}
          >
          </CircleMarker>
        )
      })}
    </MapContainer>
  )
}

function RiskBadge({ risk }) {
  return <span className={`risk-badge ${riskTone(risk)}`}>{titleCase(risk || 'unknown')}</span>
}

function RouteCard({ route, recommended, selected, onClick }) {
  const summary = route.risk_summary || {}
  const miles = summary.miles_by_risk || {}
  const overallRisk = miles.no_travel > 0 ? 'no_travel'
    : miles.unknown > 0 && summary.weather_coverage_percent < 100 ? 'unknown'
      : miles.severe > 0 ? 'severe'
        : miles.high > 0 ? 'high'
          : miles.moderate > 0 ? 'moderate'
            : 'low'
  return (
    <button className={`route-card ${selected ? 'route-card-selected' : ''}`} onClick={onClick} type="button">
      <div className="route-card-top">
        <span className="route-name">{route.name || route.route_id}</span>
        {recommended && <span className="recommended-label">Recommended</span>}
        {route.rank && <span className="rank-label">#{route.rank}</span>}
      </div>
      <div className="route-metrics">
        <div><strong>{route.distance_miles?.toFixed(1)} mi</strong><small>Distance</small></div>
        <div><strong>{formatDuration(route.duration_seconds)}</strong><small>Drive time</small></div>
        <div><strong>{summary.weather_coverage_percent ?? 0}%</strong><small>Forecast coverage</small></div>
      </div>
      <div className="route-card-bottom">
        <RiskBadge risk={overallRisk} />
        <span className="muted">{summary.severe_miles ?? 0} severe mi · {summary.high_miles ?? 0} high mi</span>
      </div>
    </button>
  )
}

function CheckpointRow({ checkpoint, selectedHour, loadWeight, active, onClick }) {
  const weather = getForecastAt(checkpoint, selectedHour)
  const risk = forecastRisk(weather, loadWeight)
  return (
    <button type="button" className={`checkpoint-row ${active ? 'checkpoint-active' : ''}`} onClick={onClick}>
      <span className="checkpoint-mile">{checkpoint.distance_miles.toFixed(1)}<small>mi</small></span>
      <span className="checkpoint-main">
        <strong>{formatTime(checkpoint.eta)}</strong>
        <small>{weather ? `${weather.wind ?? '—'} mph wind · ${weather.rain ?? '—'} in rain` : 'Forecast unavailable'}</small>
      </span>
      <RiskBadge risk={risk} />
    </button>
  )
}

function App() {
  const [form, setForm] = useState(DEFAULT_FORM)
  const [result, setResult] = useState(null)
  const [selectedRouteId, setSelectedRouteId] = useState(null)
  const [selectedHour, setSelectedHour] = useState(0)
  const [selectedCheckpoint, setSelectedCheckpoint] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [apiStatus, setApiStatus] = useState('checking')

  useEffect(() => {
    fetch(`${API_BASE}/health/`)
      .then((response) => {
        if (!response.ok) throw new Error('API unavailable')
        return response.json()
      })
      .then(() => setApiStatus('online'))
      .catch(() => setApiStatus('offline'))
  }, [])

  const selectedRoute = result?.routes?.find((route) => route.route_id === selectedRouteId) || result?.routes?.[0]
  const checkpoints = selectedRoute?.checkpoints || []
  const selectedCheckpointData = checkpoints.find((point) => point.checkpoint_number === selectedCheckpoint) || null

  function updateField(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  async function analyzeTrip(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    setResult(null)
    setSelectedCheckpoint(null)
    try {
      const response = await fetch(`${API_BASE}/analyze/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...form,
          load_weight_lb: Number(form.load_weight_lb),
          checkpoint_interval_miles: Number(form.checkpoint_interval_miles),
          departure_time: new Date(form.departure_time).toISOString(),
        }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.detail || payload.error || 'Trip analysis failed.')
      setResult(payload)
      setSelectedRouteId(payload.routes?.[0]?.route_id || null)
      setSelectedHour(0)
    } catch (requestError) {
      setError(requestError.message || 'Unable to analyze this trip. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const departure = result?.departure_time ? new Date(result.departure_time) : null

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Spotter home">
          <span className="brand-mark">S</span>
          <span>Spotter</span>
        </a>
        <div className="topbar-right">
          <span className={`api-indicator api-${apiStatus}`}><i /> API {apiStatus === 'checking' ? 'checking' : apiStatus}</span>
          <span className="topbar-caption">Weather-aware truck routing</span>
        </div>
      </header>

      <section className="hero-section">
        <div>
          <span className="eyebrow">INTELLIGENCE FOR EVERY MILE</span>
          <h1>Make the safer<br /><em>route your first choice.</em></h1>
          <p>Compare truck routes with arrival-time weather forecasts, checkpoint risks and clear recommendations.</p>
        </div>
        <div className="hero-stat">
          <span className="hero-stat-icon">↗</span>
          <div><strong>48h</strong><small>Weather outlook</small></div>
        </div>
      </section>

      <section className="workspace">
        <aside className="control-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">NEW JOURNEY</span><h2>Plan your trip</h2></div>
            <span className="step-number">01</span>
          </div>
          <form onSubmit={analyzeTrip}>
            <label className="field-label" htmlFor="origin">Origin</label>
            <div className="input-with-icon"><span>⌖</span><input id="origin" name="origin" value={form.origin} onChange={updateField} placeholder="City, state or address" required /></div>
            <label className="field-label" htmlFor="destination">Destination</label>
            <div className="input-with-icon"><span>◎</span><input id="destination" name="destination" value={form.destination} onChange={updateField} placeholder="City, state or address" required /></div>
            <div className="form-divider" />
            <label className="field-label" htmlFor="departure_time">Departure date & time</label>
            <input className="field-input" id="departure_time" name="departure_time" type="datetime-local" value={form.departure_time} onChange={updateField} required />
            <label className="field-label" htmlFor="load_weight_lb">Cargo weight <span className="field-unit">LB</span></label>
            <input className="field-input" id="load_weight_lb" name="load_weight_lb" type="number" min="0" step="1" value={form.load_weight_lb} onChange={updateField} required />
            <label className="field-label" htmlFor="checkpoint_interval_miles">Weather checkpoint spacing</label>
            <div className="segmented">
              {[10, 25, 50].map((miles) => (
                <button key={miles} type="button" className={Number(form.checkpoint_interval_miles) === miles ? 'segment-active' : ''} onClick={() => setForm((current) => ({ ...current, checkpoint_interval_miles: String(miles) }))}>{miles} mi</button>
              ))}
            </div>
            <button className="submit-button" type="submit" disabled={loading}>
              {loading ? <><span className="spinner" /> Analyzing routes…</> : <>Analyze routes <span>↗</span></>}
            </button>
            <p className="form-note">Uses truck-compatible routing and hourly weather forecasts.</p>
          </form>
          {error && <div className="error-message" role="alert"><strong>Unable to analyze trip</strong><span>{error}</span></div>}
        </aside>

        <section className="results-panel">
          {!result && !loading && (
            <div className="empty-state">
              <div className="empty-illustration"><span className="empty-road">⌁</span><span className="empty-pin">●</span></div>
              <span className="eyebrow">YOUR ROUTE INTELLIGENCE</span>
              <h2>Your journey, with the<br />weather in view.</h2>
              <p>Enter your trip details to compare routes, inspect forecast checkpoints and find a safer way forward.</p>
              <div className="empty-features"><span>↗ Route alternatives</span><span>◉ Weather checkpoints</span><span>⌁ Risk insights</span></div>
            </div>
          )}

          {loading && <div className="loading-state"><span className="large-spinner" /><h2>Reading the road ahead</h2><p>Generating routes and aligning weather forecasts with checkpoint arrival times.</p></div>}

          {result && (
            <div className="analysis-results">
              <div className="results-heading">
                <div><span className="eyebrow">TRIP ANALYSIS</span><h2>{form.origin} <span>→</span> {form.destination}</h2><p>Departing {departure ? formatTime(departure.toISOString()) : '—'} · {Number(form.load_weight_lb).toLocaleString()} lb cargo</p></div>
                <span className="result-count">{result.routes.length} {result.routes.length === 1 ? 'route' : 'routes'}</span>
              </div>

              {result.routing_notice && <div className="notice-banner">ⓘ {result.routing_notice}</div>}
              <div className="recommendation-banner">
                <div className="recommendation-icon">✦</div>
                <div><span className="eyebrow">ROUTE RECOMMENDATION</span><strong>{result.recommended_route_id ? result.routes.find((route) => route.route_id === result.recommended_route_id)?.name : 'No clear safe route'}</strong><p>{result.recommendation_message}</p></div>
              </div>

              <div className="section-title"><div><span className="eyebrow">COMPARE OPTIONS</span><h3>Available routes</h3></div><span className="muted">{result.alternatives_available ? 'Alternative routes available' : 'Single route returned'}</span></div>
              <div className="route-list">
                {result.routes.map((route) => (
                  <RouteCard key={route.route_id} route={route} selected={selectedRoute?.route_id === route.route_id} recommended={route.route_id === result.recommended_route_id} onClick={() => { setSelectedRouteId(route.route_id); setSelectedCheckpoint(null) }} />
                ))}
              </div>

              {selectedRoute && (
                <>
                  <div className="section-title map-title"><div><span className="eyebrow">LIVE ROUTE VIEW</span><h3>{selectedRoute.name} map</h3></div><span className="map-legend"><i /> Low <i /> Moderate <i /> High+ </span></div>
                  <div className="map-wrap"><RouteMap route={selectedRoute} selectedHour={selectedHour} loadWeight={result.load_weight_lb} /></div>
                  <div className="forecast-control">
                    <div><strong>Weather timeline</strong><span>{selectedHour} hours from forecast start</span></div>
                    <input type="range" min="0" max="47" value={selectedHour} onChange={(event) => setSelectedHour(Number(event.target.value))} />
                    <div className="range-labels"><span>Now</span><span>+24 hours</span><span>+48 hours</span></div>
                  </div>

                  <div className="section-title checkpoint-heading"><div><span className="eyebrow">ROUTE CONDITIONS</span><h3>Weather checkpoints</h3></div><span className="muted">{checkpoints.length} points · every {result.checkpoint_interval_miles} mi</span></div>
                  <div className="checkpoint-list">
                    {checkpoints.map((checkpoint) => (
                      <CheckpointRow key={checkpoint.checkpoint_number} checkpoint={checkpoint} selectedHour={selectedHour} loadWeight={result.load_weight_lb} active={selectedCheckpoint === checkpoint.checkpoint_number} onClick={() => setSelectedCheckpoint(checkpoint.checkpoint_number)} />
                    ))}
                  </div>

                  {selectedCheckpointData && (
                    <div className="checkpoint-detail">
                      <div className="detail-heading"><div><span className="eyebrow">CHECKPOINT DETAIL</span><h3>Mile {selectedCheckpointData.distance_miles.toFixed(1)}</h3></div><RiskBadge risk={forecastRisk(getForecastAt(selectedCheckpointData, selectedHour), result.load_weight_lb)} /></div>
                      <div className="weather-metrics">
                        <div><span>Wind</span><strong>{getForecastAt(selectedCheckpointData, selectedHour)?.wind ?? '—'} <small>mph</small></strong></div>
                        <div><span>Rain</span><strong>{getForecastAt(selectedCheckpointData, selectedHour)?.rain ?? '—'} <small>in/hr</small></strong></div>
                        <div><span>Snow</span><strong>{getForecastAt(selectedCheckpointData, selectedHour)?.snow ?? '—'} <small>in/hr</small></strong></div>
                      </div>
                      <p className="detail-foot">Estimated arrival: {formatTime(selectedCheckpointData.eta)} · {selectedCheckpointData.latitude.toFixed(4)}, {selectedCheckpointData.longitude.toFixed(4)}</p>
                    </div>
                  )}

                  <div className="risk-summary">
                    <div className="section-title"><div><span className="eyebrow">DISTANCE BREAKDOWN</span><h3>Risk by route miles</h3></div></div>
                    <div className="risk-bars">
                      {['low', 'moderate', 'high', 'severe', 'no_travel', 'unknown'].map((risk) => {
                        const miles = selectedRoute.risk_summary?.miles_by_risk?.[risk] || 0
                        const total = selectedRoute.risk_summary?.total_miles || 1
                        return <div className="risk-bar-row" key={risk}><span>{titleCase(risk)}</span><div className="risk-bar-track"><i className={riskTone(risk)} style={{ width: `${miles / total * 100}%` }} /></div><strong>{miles.toFixed(1)} mi</strong></div>
                      })}
                    </div>
                  </div>
                </>
              )}
            </div>
          )}
        </section>
      </section>
      <footer className="footer"><span>SPOTTER <b>·</b> WEATHER-AWARE TRUCK ROUTING</span><span>Plan smarter. Drive safer.</span></footer>
    </main>
  )
}

export default App
