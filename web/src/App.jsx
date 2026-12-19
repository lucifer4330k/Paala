import { useEffect, useState } from 'react'
import { CircleMarker, MapContainer, TileLayer, Tooltip } from 'react-leaflet'

const API = import.meta.env.VITE_API_URL || ''

// Safe is mustard-flower yellow; danger runs cold toward frost-white. Radius also encodes risk.
const LEVELS = {
  none: { color: '#E8B923', r: 7, en: 'No frost', hi: 'खतरा नहीं' },
  moderate: { color: '#9FD3E6', r: 10, en: 'Moderate', hi: 'मध्यम' },
  high: { color: '#5FA8E8', r: 13, en: 'High', hi: 'ज़्यादा' },
  severe: { color: '#F2FAFF', r: 16, en: 'Severe', hi: 'बहुत ज़्यादा' },
  unknown: { color: '#5B6785', r: 6, en: 'No data', hi: '—' },
}
const lv = (l) => LEVELS[l] || LEVELS.unknown

function timeAgo(ts) {
  const m = Math.round((Date.now() / 1000 - ts) / 60)
  if (m < 1) return 'just now'
  if (m < 60) return `${m} min ago`
  const h = Math.round(m / 60)
  return h < 24 ? `${h} h ago` : `${Math.round(h / 24)} d ago`
}

export default function App() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [scan, setScan] = useState('idle') // idle | running | sent | busy | failed
  const [key, setKey] = useState(() => localStorage.getItem('paala-demo-key') || '')
  const [keyInput, setKeyInput] = useState('')
  const [alerts, setAlerts] = useState(null) // null until unlocked with the demo key

  const load = () =>
    fetch(`${API}/risk`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`API returned ${r.status}`))))
      .then((d) => { setData(d); setError('') })
      .catch((e) => setError(`Could not load tonight's forecast: ${e.message}. Check VITE_API_URL.`))

  // Alert history holds farmers' names and messages, so the API only returns it with the demo key.
  const loadAlerts = (k = key) => {
    if (!k) return
    fetch(`${API}/alerts`, { headers: { 'x-demo-key': k } })
      .then((r) => {
        if (r.status === 401) { localStorage.removeItem('paala-demo-key'); setKey(''); setAlerts(null); return null }
        return r.ok ? r.json() : null
      })
      .then((d) => d && setAlerts(d.alerts))
      .catch(() => {})
  }

  useEffect(() => { load(); loadAlerts() }, [])

  function unlock(e) {
    e.preventDefault()
    const k = keyInput.trim()
    if (!k) return
    localStorage.setItem('paala-demo-key', k)
    setKey(k)
    setKeyInput('')
    loadAlerts(k)
  }

  async function runScan() {
    setScan('running')
    const r = await fetch(`${API}/scan-now`, { method: 'POST', headers: { 'x-demo-key': key } }).catch(() => null)
    if (r && r.status === 401) { localStorage.removeItem('paala-demo-key'); setKey('') }
    setScan(r && r.ok ? 'sent' : r && r.status === 429 ? 'busy' : 'failed')
    if (r && r.ok) setTimeout(() => { load(); loadAlerts() }, 20000) // voice notes take a few seconds each
  }

  const points = data ? [...data.villages, ...(data.farmer_areas || []).map((f) => ({ ...f, farmer: true }))] : []
  const coldest = [...(data?.villages || [])].filter((v) => v.tmin != null).sort((a, b) => a.tmin - b.tmin).slice(0, 6)

  return (
    <div className="shell">
      <main className="map" aria-label="Frost risk map for tonight">
        <MapContainer center={[29.8, 76.5]} zoom={6} scrollWheelZoom className="leaflet">
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {points.map((p, i) => (
            <CircleMarker key={i} center={[p.lat, p.lon]} radius={lv(p.level).r}
              pathOptions={{ color: p.farmer ? '#FFFFFF' : p.fog ? '#C9D3E6' : lv(p.level).color,
                weight: p.farmer || p.fog ? 3 : 1, dashArray: p.fog ? '3 4' : null,
                fillColor: lv(p.level).color, fillOpacity: 0.85 }}>
              <Tooltip>
                <strong>{p.farmer ? `${p.count} registered ${p.count === 1 ? 'farmer' : 'farmers'} in this area` : p.name}</strong><br />
                {lv(p.level).en} · min {p.tmin}°C at {p.coldest_at}<br />
                soil {p.soil_min}°C{p.clear ? ', clear sky' : ''}{p.calm ? ', calm wind' : ''}
                {p.fog && <><br />Dense fog at dawn: {p.visibility_m} m at {p.fog_at}</>}
                {p.cold_wave && <><br />Cold wave: protect livestock</>}
                {p.bias ? <><br />Forecast corrected by {p.bias > 0 ? '+' : ''}{p.bias}°C from past nights</> : null}
              </Tooltip>
            </CircleMarker>
          ))}
        </MapContainer>
        <ul className="legend" aria-label="Legend">
          {['none', 'moderate', 'high', 'severe'].map((l) => (
            <li key={l}><span className="dot" style={{ background: LEVELS[l].color, width: LEVELS[l].r, height: LEVELS[l].r }} />{LEVELS[l].en}</li>
          ))}
          <li><span className="dot ring fog" />Dense fog at dawn</li>
          <li><span className="dot ring" />Registered farmers (about 10 km area)</li>
        </ul>
      </main>

      <aside className="rail">
        <header>
          <h1 lang="hi">पाला</h1>
          <p className="tag">Tonight's frost forecast for farm fields, sent to farmers at 5 PM as a voice note in their own language.</p>
        </header>

        {error && <p className="error" role="alert">{error}</p>}

        <section>
          <h2>Coldest tonight</h2>
          {!data && !error && <p className="muted">Reading tonight's forecast…</p>}
          <ol className="coldest">
            {coldest.map((v) => (
              <li key={v.name}>
                <span className="place">{v.name}</span>
                <span className="temp">{v.tmin}°</span>
                <span className="lvl" style={{ color: lv(v.level).color }}>{lv(v.level).en}</span>
              </li>
            ))}
          </ol>
          {data && <p className="muted small">{data.stats.farmers} {data.stats.farmers === 1 ? 'farmer' : 'farmers'} registered · updated {timeAgo(data.generated)}</p>}
        </section>

        {data?.stats && (
          <section aria-label="Impact so far">
            <dl className="stats">
              <div><dt>Frost nights confirmed by farmers</dt><dd>{data.stats.frost_confirmed}</dd></div>
              <div><dt>Villagers warned through leaders</dt><dd>{data.stats.village_members}</dd></div>
              <div><dt>Places with a corrected forecast</dt><dd>{data.stats.places_calibrated}</dd></div>
            </dl>
          </section>
        )}

        {!key ? (
          <section>
            <form className="unlock" onSubmit={unlock}>
              <label htmlFor="demo-key">Demo key</label>
              <p className="muted small" id="demo-key-help">Unlocks the scan button and the alerts sent to farmers. It's the DemoKey set at deploy time.</p>
              <div className="unlock-row">
                <input id="demo-key" type="password" autoComplete="off" aria-describedby="demo-key-help"
                  value={keyInput} onChange={(e) => setKeyInput(e.target.value)} />
                <button type="submit">Unlock</button>
              </div>
            </form>
          </section>
        ) : (
          <section>
            <button className="scan" onClick={runScan} disabled={scan === 'running'}>
              {scan === 'running' ? 'Starting scan…' : "Run tonight's scan"}
            </button>
            <p className="muted small" aria-live="polite">
              {scan === 'idle' && 'Checks every registered field now and sends each farmer their voice note.'}
              {scan === 'running' && 'Starting…'}
              {scan === 'sent' && 'Scan started. Voice notes arrive on Telegram within a minute.'}
              {scan === 'busy' && 'A scan already ran in the last 2 minutes. Wait a moment, then try again.'}
              {scan === 'failed' && 'Scan did not start. Check the demo key and try again.'}
            </p>
          </section>
        )}

        <section>
          <h2>Voice alerts sent</h2>
          {!key && <p className="muted">Enter the demo key to see the alerts sent to farmers.</p>}
          {alerts && alerts.length === 0 && <p className="muted">No alerts yet. Run tonight's scan to send the first one.</p>}
          <ul className="alerts">
            {alerts?.map((a) => (
              <li key={a.ts + a.name}>
                <div className="who">
                  <span>{a.name} · {a.crop}</span>
                  <span className="muted small">{timeAgo(a.ts)}</span>
                </div>
                <div className="small"><span style={{ color: lv(a.level).color }}>{lv(a.level).en}</span> · min {a.tmin}°C at {a.coldest_at}{a.fog ? ' · dense fog at dawn' : ''}</div>
                {a.feedback && <p className={`feedback ${a.feedback}`}>{a.feedback === 'yes' ? 'Farmer confirmed frost the next morning' : 'Farmer saw no frost the next morning'}</p>}
                <p lang="hi" className="said">{a.text}</p>
                <audio controls preload="none" src={a.audio} aria-label={`Voice alert for ${a.name}`} />
              </li>
            ))}
          </ul>
        </section>
      </aside>
    </div>
  )
}
