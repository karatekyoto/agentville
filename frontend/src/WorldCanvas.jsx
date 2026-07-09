import { useRef, useEffect, useState, useCallback } from 'react'

const TERRAIN_COLORS = {
  grass: '#202b1a', water: '#1a2e3c', forest: '#182417',
  mountain: '#2b2823', road: '#3a3327',
}
const RESOURCE_COLORS = {
  wheat: '#d8b24a', wood: '#8a9169', ore: '#9aa3b0', gold: '#e6c257',
  meat: '#b56a52', herbs: '#6fae74', stone: '#8a8477',
}
const ROLE_GLYPH = {
  farmer: 'F', miner: 'M', hunter: 'H', woodcutter: 'W', blacksmith: 'B',
  baker: 'K', healer: '+', merchant: '$', broker: '%', warrior: '\u2694',
  mercenary: '\u2695', bandit: '!', thief: '?', elder: 'E', 'tavern keeper': 'T',
}
const GLYPH_FONT = "'IBM Plex Mono', 'JetBrains Mono', Menlo, Consolas, monospace"
// faction rings use these, cycled by faction index
const FACTION_PALETTE = ['#6f93ad', '#8faa63', '#cf9d4f', '#937aa6', '#bd6552', '#4fa8a0', '#c98cae']

export default function WorldCanvas({ world, agents, factions, selected, onSelect }) {
  const canvasRef = useRef(null)
  const [hover, setHover] = useState(null)
  const size = 640
  const gridW = world?.terrain?.[0]?.length || 60
  const gridH = world?.terrain?.length || 60
  const cell = size / gridW

  const factionColor = useCallback((fid) => {
    if (!fid) return null
    const keys = Object.keys(factions || {})
    const idx = keys.indexOf(fid)
    return idx >= 0 ? FACTION_PALETTE[idx % FACTION_PALETTE.length] : null
  }, [factions])

  useEffect(() => {
    const cv = canvasRef.current
    if (!cv || !world?.terrain) return
    const ctx = cv.getContext('2d')

    // draw terrain
    for (let y = 0; y < gridH; y++) {
      for (let x = 0; x < gridW; x++) {
        ctx.fillStyle = TERRAIN_COLORS[world.terrain[y][x]] || '#111'
        ctx.fillRect(x * cell, y * cell, cell + 0.5, cell + 0.5)
      }
    }
    // resources + structures on top
    for (const [key, tile] of Object.entries(world.tiles || {})) {
      const [x, y] = key.split(',').map(Number)
      if (tile.structure) {
        ctx.fillStyle = '#332c22'
        ctx.fillRect(x * cell, y * cell, cell, cell)
        ctx.strokeStyle = '#5a4d38'
        ctx.lineWidth = 1
        ctx.strokeRect(x * cell + 0.5, y * cell + 0.5, cell - 1, cell - 1)
      } else if (tile.resource && tile.resource.qty > 0) {
        ctx.fillStyle = RESOURCE_COLORS[tile.resource.type] || '#888'
        const r = Math.max(1.5, cell * 0.28)
        ctx.globalAlpha = 0.35 + 0.5 * Math.min(1, tile.resource.qty / 8)
        ctx.beginPath()
        ctx.arc(x * cell + cell / 2, y * cell + cell / 2, r, 0, 7)
        ctx.fill()
        ctx.globalAlpha = 1
      }
    }
    // agents
    const list = Object.values(agents || {})
    for (const a of list) {
      if (!a.alive) continue
      const cx = a.position[0] * cell + cell / 2
      const cy = a.position[1] * cell + cell / 2
      const fc = factionColor(a.faction)
      const isSel = selected === a.id
      // ring = faction
      if (fc) {
        ctx.strokeStyle = fc
        ctx.lineWidth = 2
        ctx.beginPath(); ctx.arc(cx, cy, cell * 0.62, 0, 7); ctx.stroke()
      }
      // dot
      ctx.fillStyle = a.role === 'bandit' || a.role === 'thief' ? '#c06a53'
        : a.role === 'warrior' || a.role === 'mercenary' ? '#c98a3f'
        : a.role === 'merchant' || a.role === 'broker' ? '#6f93ad'
        : a.role === 'healer' || a.role === 'elder' ? '#937aa6'
        : '#8faa63'
      ctx.beginPath(); ctx.arc(cx, cy, cell * 0.42, 0, 7); ctx.fill()
      if (isSel) {
        ctx.strokeStyle = '#f4ecd8'; ctx.lineWidth = 2
        ctx.beginPath(); ctx.arc(cx, cy, cell * 0.62, 0, 7); ctx.stroke()
      }
      // role letter
      ctx.fillStyle = '#181209'
      ctx.font = `600 ${Math.floor(cell * 0.58)}px ${GLYPH_FONT}`
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
      ctx.fillText(ROLE_GLYPH[a.role] || '?', cx, cy + 0.5)
      // red pip if hurt
      if (a.stats.health < 50) {
        ctx.fillStyle = '#c06a53'
        ctx.beginPath(); ctx.arc(cx + cell * 0.4, cy - cell * 0.4, cell * 0.18, 0, 7); ctx.fill()
        ctx.strokeStyle = '#181209'; ctx.lineWidth = 1
        ctx.stroke()
      }
    }
  }, [world, agents, factions, selected, cell, gridW, gridH, factionColor])

  const pick = (e) => {
    const rect = canvasRef.current.getBoundingClientRect()
    const x = Math.floor((e.clientX - rect.left) / (rect.width / gridW))
    const y = Math.floor((e.clientY - rect.top) / (rect.height / gridH))
    let best = null, bestD = 2.2
    for (const a of Object.values(agents || {})) {
      if (!a.alive) continue
      const d = Math.hypot(a.position[0] - x, a.position[1] - y)
      if (d < bestD) { best = a; bestD = d }
    }
    return best
  }

  return (
    <div style={{ position: 'relative' }}>
      <canvas
        ref={canvasRef} width={size} height={size}
        style={{ width: size, height: size, cursor: 'pointer' }}
        onClick={(e) => { const a = pick(e); if (a) onSelect(a.id) }}
        onMouseMove={(e) => {
          const a = pick(e)
          setHover(a ? { a, x: e.nativeEvent.offsetX, y: e.nativeEvent.offsetY } : null)
        }}
        onMouseLeave={() => setHover(null)}
      />
      {hover && (
        <div className="hover-card" style={{
          left: Math.min(hover.x + 14, size - 200), top: hover.y + 14,
        }}>
          <div className="n">{hover.a.name}</div>
          <div className="r">{hover.a.role} {'\u00b7'} {hover.a.inventory.gold || 0}g {'\u00b7'} hp {hover.a.stats.health}</div>
          {hover.a.last_action && <div className="r">{hover.a.last_action.reasoning}</div>}
        </div>
      )}
    </div>
  )
}
