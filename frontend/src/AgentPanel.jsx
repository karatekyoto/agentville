export default function AgentPanel({ agent, agents }) {
  if (!agent) return <div className="empty">Click an agent on the map to inspect their state, memory, and relationships.</div>

  const hp = agent.stats.health, en = agent.stats.energy
  const rels = Object.entries(agent.relationships || {})
    .filter(([id]) => agents[id])
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .slice(0, 10)

  return (
    <div className="agent-card">
      <h2>{agent.name} {!agent.alive && <span className="dead-tag">{'\u271d'} dead</span>}</h2>
      <div className="role">{agent.role}{agent.faction ? ` \u00b7 ${agent.faction.replace('_circle', "'s circle")}` : ''}</div>
      <div className="persona">{agent.personality}</div>

      <div className="stat-block">
        <div className="kv"><span className="k">Health</span><span className="mono">{hp}</span></div>
        <div className="bar"><div style={{ width: `${hp}%`, background: hp > 50 ? 'var(--green)' : 'var(--red)' }} /></div>
      </div>
      <div className="stat-block">
        <div className="kv"><span className="k">Energy</span><span className="mono">{en}</span></div>
        <div className="bar"><div style={{ width: `${en}%`, background: 'var(--accent)' }} /></div>
      </div>

      <div className="section-label">Goals</div>
      {agent.goals.map((g, i) => <div className="goal" key={i}><span className="bullet" />{g}</div>)}

      <div className="section-label">Inventory</div>
      <div className="chips">
        <div className="chip" style={{ color: 'var(--amber)' }}>{agent.inventory.gold || 0} gold</div>
        {Object.entries(agent.inventory).filter(([k, v]) => k !== 'gold' && v > 0)
          .map(([k, v]) => <div className="chip" key={k}>{v} {k}</div>)}
      </div>

      {agent.last_action && (
        <>
          <div className="section-label">Doing now</div>
          <div className="mem">
            <b>{agent.last_action.action}</b>
            {agent.last_action.target && agents[agent.last_action.target]
              ? ` \u2192 ${agents[agent.last_action.target].name}` : ''}
            <div style={{ marginTop: 3, fontStyle: 'italic' }}>{agent.last_action.reasoning}</div>
          </div>
        </>
      )}

      <div className="section-label">Relationships</div>
      {rels.length ? (
        <div className="chips">
          {rels.map(([id, score]) => (
            <div className={`chip ${score > 0.15 ? 'pos' : score < -0.15 ? 'neg' : ''}`} key={id}>
              {agents[id].name} {score > 0 ? '+' : ''}{score.toFixed(2)}
            </div>
          ))}
        </div>
      ) : <div className="mem">No strong ties yet.</div>}

      <div className="section-label">Long-term memory</div>
      <div className="mem">{agent.long_term_memory || 'Nothing has crystallized yet.'}</div>

      <div className="section-label">Recent memory</div>
      {(agent.short_term_memory || []).slice().reverse().map((m, i) => (
        <div className="mem-item" key={i}>{m}</div>
      ))}
      {!(agent.short_term_memory || []).length && <div className="mem">Quiet so far.</div>}
    </div>
  )
}
