import { useState, useEffect, useRef, useCallback } from 'react'
import WorldCanvas from './WorldCanvas.jsx'
import AgentPanel from './AgentPanel.jsx'

const EVENTS = [
  { id: 'drought', label: 'Drought' },
  { id: 'bandit_raid', label: 'Bandit raid' },
  { id: 'festival', label: 'Festival' },
  { id: 'gold_rush', label: 'Gold rush' },
]

export default function App() {
  const [world, setWorld] = useState(null)
  const [agents, setAgents] = useState({})
  const [factions, setFactions] = useState({})
  const [meta, setMeta] = useState(null)
  const [log, setLog] = useState([])
  const [running, setRunning] = useState(true)
  const [speed, setSpeed] = useState(2)
  const [brain, setBrain] = useState('rule')
  const [inferMs, setInferMs] = useState(0)
  const [selected, setSelected] = useState(null)
  const [tab, setTab] = useState('log')
  const [connected, setConnected] = useState(false)
  const [evt, setEvt] = useState('drought')
  const wsRef = useRef(null)
  const logRef = useRef(null)

  const connect = useCallback(() => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/ws`)
    wsRef.current = ws
    ws.onopen = () => setConnected(true)
    ws.onclose = () => { setConnected(false); setTimeout(connect, 1500) }
    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data)
      if (msg.type === 'snapshot') {
        setWorld(msg.world)
        setMeta(msg.world.meta)
        setAgents(msg.agents)
        setFactions(msg.factions || {})
        setLog(msg.log || [])
        if (msg.control) {
          setRunning(msg.control.running); setSpeed(msg.control.speed)
          setBrain(msg.control.brain)
        }
      } else if (msg.type === 'diff') {
        setMeta(msg.meta)
        setFactions(msg.factions || {})
        setInferMs(msg.inference_ms || 0)
        setWorld((w) => w ? { ...w, meta: msg.meta, tiles: { ...w.tiles, ...msg.tiles } } : w)
        setAgents((prev) => {
          const next = { ...prev }
          for (const [id, a] of Object.entries(msg.agents)) next[id] = a
          return next
        })
        if (msg.log?.length) setLog((l) => [...l, ...msg.log].slice(-300))
      } else if (msg.type === 'control') {
        setRunning(msg.running); setSpeed(msg.speed)
      }
    }
  }, [])

  useEffect(() => { connect(); return () => wsRef.current?.close() }, [connect])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [log, tab])

  const post = (path, body) => fetch(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  }).then((r) => r.json())

  const toggleRun = () => post('/api/control', { action: running ? 'pause' : 'play' })
  const changeSpeed = (v) => { setSpeed(v); post('/api/control', { action: 'speed', value: v }) }
  const selAgent = selected ? agents[selected] : null

  return (
    <div className="app">
      <header className="header">
        <div className="brand-row">
          <div className="brand">
            <h1>Agent<em>ville</em></h1>
            <p className="tagline">a little village that runs itself</p>
          </div>
          <div className="header-right">
            {meta && (
              <div className="world-clock">
                <span className="wc-primary">Day {meta.day}</span>
                <span className="wc-sep">{'\u00b7'}</span>
                <span className="wc-secondary">{meta.time_of_day}, {meta.season}</span>
                <span className="wc-sep">{'\u00b7'}</span>
                <span className="wc-secondary">{meta.weather}</span>
              </div>
            )}
            <div className={`conn-status ${connected ? 'live' : ''}`}>
              <span className="conn-dot" />{connected ? 'Live' : 'Reconnecting\u2026'}
            </div>
          </div>
        </div>

        <div className="toolbar-row">
          <div className="cluster">
            <button className="primary" onClick={toggleRun}>
              {running ? '\u2759\u2759 Pause' : '\u25b6 Play'}
            </button>
            <div className="speed-control">
              <span className="stat">Speed</span>
              <input type="range" min="0.3" max="5" step="0.1" value={speed}
                onChange={(e) => changeSpeed(parseFloat(e.target.value))} />
              <span className="stat mono">{speed.toFixed(1)}s</span>
            </div>
          </div>

          <div className="divider" />

          <div className="cluster">
            <select value={evt} onChange={(e) => setEvt(e.target.value)}>
              {EVENTS.map((ev) => <option key={ev.id} value={ev.id}>{ev.label}</option>)}
            </select>
            <button onClick={() => post('/api/event', { name: evt })}>Inject</button>
          </div>

          <div className="divider" />

          <button onClick={() => post('/api/save')}>Save world</button>

          <div className="spacer" />

          <span className="stat mono tick-count">tick {meta?.tick ?? 0}</span>
          <span className={`badge ${brain !== 'rule' ? 'on' : ''}`}>
            <span className="badge-dot" />{brain}{inferMs ? ` \u00b7 ${inferMs}ms` : ''}
          </span>
          {meta?.active_events?.map((e) => (
            <span className="badge event" key={e}>{e.replace('_', ' ')}</span>
          ))}
        </div>
      </header>

      <div className="main">
        <div className="stage">
          <div className="map-frame">
            {world ? (
              <WorldCanvas world={world} agents={agents} factions={factions}
                selected={selected} onSelect={setSelected} />
            ) : <div className="empty">Connecting to the simulation{'\u2026'}</div>}
          </div>
          {!connected && <div className="disconnected">Reconnecting to backend{'\u2026'}</div>}
        </div>

        <div className="sidebar">
          <div className="tabs">
            <button className={tab === 'log' ? 'active' : ''} onClick={() => setTab('log')}>Event log</button>
            <button className={tab === 'agent' ? 'active' : ''} onClick={() => setTab('agent')}>
              {selAgent ? selAgent.name : 'Agent'}
            </button>
            <button className={tab === 'factions' ? 'active' : ''} onClick={() => setTab('factions')}>Factions</button>
          </div>
          <div className="content" ref={tab === 'log' ? logRef : null}>
            {tab === 'log' && (log.length ? log.map((e, i) => (
              <div className={`log-line ${e.type}`} key={i}>
                <span className="tk">{e.tick}</span>
                <span className="dot" />
                <span className="log-text">{e.text}</span>
              </div>
            )) : <div className="empty">No events yet.</div>)}

            {tab === 'agent' && <AgentPanel agent={selAgent} agents={agents} />}

            {tab === 'factions' && (
              Object.keys(factions).length ? Object.entries(factions).map(([fid, members]) => (
                <div className="faction-item" key={fid}>
                  <div className="faction-head">
                    <b>{fid.replace('_circle', "'s circle")}</b>
                    <span className="faction-count">{members.length}</span>
                  </div>
                  <div className="members">{members.map((m) => agents[m]?.name).filter(Boolean).join(', ')}</div>
                </div>
              )) : <div className="empty">No factions have formed yet. They precipitate out of the relationship graph every 50 ticks.</div>
            )}
          </div>
        </div>
      </div>

      <div className="legend">
        <div className="item"><span className="dot" style={{ background: '#8faa63' }} />Producers/artisans</div>
        <div className="item"><span className="dot" style={{ background: '#6f93ad' }} />Traders</div>
        <div className="item"><span className="dot" style={{ background: '#c98a3f' }} />Enforcers</div>
        <div className="item"><span className="dot" style={{ background: '#c06a53' }} />Predators</div>
        <div className="item"><span className="dot" style={{ background: '#937aa6' }} />Wildcards</div>
        <div className="item legend-note">Rings mark factions {'\u00b7'} red pip means wounded</div>
      </div>
    </div>
  )
}
