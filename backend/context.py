# perception + prompt building.
# model never sees raw coords - everything rendered to compass dirs + plain text
from collections import defaultdict

import config as C

SYSTEM_PROMPT = (
    "You are a character in a simulated village. You act only through the JSON "
    "schema given. You never break character. You never invent objects, agents, "
    "or abilities not present in what you see. Choose exactly one action per "
    "turn. Valid actions: move (with direction), trade (with target, item, "
    "amount), talk (with target and dialogue), attack (with target), gather, "
    "rest, wait. Keep dialogue under 25 words. Keep reasoning to one sentence."
)


# rebuilt every tick, O(agents)
def build_spatial_index(agents) -> dict:
    index = defaultdict(list)
    for a in agents:
        if a.alive:
            index[(a.position[0] // C.SPATIAL_CELL,
                   a.position[1] // C.SPATIAL_CELL)].append(a.id)
    return index


def _nearby_ids(agent, index) -> list[str]:
    cx, cy = agent.position[0] // C.SPATIAL_CELL, agent.position[1] // C.SPATIAL_CELL
    ids = []  # 3x3 buckets around me
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            ids.extend(index.get((cx + dx, cy + dy), []))
    return [i for i in ids if i != agent.id]


def vision_radius(agent, world) -> int:
    r = C.VISION_RADIUS
    if world.time_of_day == "night":
        r -= C.NIGHT_VISION_PENALTY
    if world.weather == "storm":
        r -= 1
    tile = world.tile(*agent.position)
    if tile.terrain == "forest":
        r -= C.FOREST_VISION_PENALTY
    elif tile.terrain == "mountain":
        r += C.MOUNTAIN_VISION_BONUS
    return max(C.VISION_MIN, min(C.VISION_MAX, r))


def chebyshev(a, b) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def compass(frm, to) -> str:
    dx, dy = to[0] - frm[0], to[1] - frm[1]
    ns = "N" if dy < 0 else "S" if dy > 0 else ""
    ew = "E" if dx > 0 else "W" if dx < 0 else ""
    return (ns + ew) or "here"


# everything the agent can see right now, structured
def perceive(agent, world, sim) -> dict:
    radius = vision_radius(agent, world)
    seen_agents = []
    for oid in _nearby_ids(agent, sim.spatial):
        other = sim.agents.get(oid)
        if not other or not other.alive:
            continue
        d = chebyshev(agent.position, other.position)
        if d <= radius:
            seen_agents.append((other, d))
    seen_agents.sort(key=lambda t: t[1])

    seen_tiles = []
    x0, y0 = agent.position
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            x, y = x0 + dx, y0 + dy
            if not world.in_bounds(x, y) or (dx == 0 and dy == 0):
                continue
            t = world.tile(x, y)
            if t.resource or t.structure:
                seen_tiles.append(((x, y), t, max(abs(dx), abs(dy))))
    seen_tiles.sort(key=lambda t: t[2])
    here = world.tile(x0, y0)
    return {"radius": radius, "agents": seen_agents,
            "tiles": seen_tiles[:8], "here": here}


def render_view(agent, world, percept) -> str:
    lines = []
    here = percept["here"]
    here_bits = [f"You stand on {here.terrain}"]
    if here.structure:
        here_bits.append(f"at the {here.structure}")
    if here.resource and here.resource["qty"] > 0:
        here_bits.append(f"on a {here.resource['type']} spot "
                         f"(~{here.resource['qty']} left)")
    lines.append(" ".join(here_bits) + ".")

    memory_text = " ".join(agent.short_term).lower()
    for other, d in percept["agents"][:6]:
        note = other.public_notes()
        rel = agent.relationships.get(other.id)
        bits = [f"- {other.name} ({other.role}, {d} tiles "
                f"{compass(agent.position, other.position)})"]
        if note:
            bits.append(f"- {note}")
        if rel is not None and abs(rel) >= 0.2:
            bits.append(f"[{agent.rel_word(rel)}]")
        lines.append(" ".join(bits))
        if other.name.lower() in memory_text:
            recall = next((m for m in reversed(agent.short_term)
                           if other.name.lower() in m.lower()), None)
            if recall:
                lines.append(f"  (you recall: {recall})")

    for (x, y), t, d in percept["tiles"]:
        dirn = compass(agent.position, (x, y))
        if t.structure:
            lines.append(f"- The {t.structure} ({d} tiles {dirn})")
        elif t.resource and t.resource["qty"] > 0:
            lines.append(f"- {t.resource['type'].capitalize()} "
                         f"({d} tiles {dirn}, ~{t.resource['qty']} left)")
    if len(lines) == 1:
        lines.append("- Nothing and no one of note nearby.")
    return "\n".join(lines)


# assemble the full per-agent prompt
def build_prompt(agent, world, sim) -> str:
    percept = perceive(agent, world, sim)
    inv = " | ".join(f"{k}\u00d7{v}" for k, v in agent.inventory.items()
                     if k != "gold" and v > 0) or "nothing"
    rels = " | ".join(
        f"{sim.agents[i].name}: {agent.rel_word(s)} ({s:+.1f})"
        for i, s in sorted(agent.relationships.items(), key=lambda kv: -abs(kv[1]))
        if i in sim.agents and abs(s) >= 0.15)[:400] or "no strong ties"
    recent = "\n".join(f"- {m}" for m in list(agent.short_term)[-6:]) \
        or "- Nothing notable yet."
    faction_block = ""
    if agent.faction and agent.faction in sim.factions:
        mates = [sim.agents[m].name for m in sim.factions[agent.faction]
                 if m != agent.id and m in sim.agents]
        if mates:
            faction_block = ("\n# Your circle\nYou belong to a group also "
                             f"containing {', '.join(mates[:5])}.\n")

    return f"""# Who you are
Name: {agent.name} | Role: {agent.role}
Personality: {agent.personality}
Current goals: {'; '.join(agent.goals)}

# Your state
Health: {agent.stats['health']} | Energy: {agent.stats['energy']} | Gold: {agent.inventory.get('gold', 0)} | Inventory: {inv}
Time: {world.time_of_day}, day {world.day}, {world.season}. Weather: {world.weather}.
{('Ongoing: ' + ', '.join(e.replace('_', ' ') for e in world.active_events) + chr(10)) if world.active_events else ''}
# What you remember
Long-term: {agent.long_term_memory or 'You are new here.'}
Recent:
{recent}

# Relationships
{rels}
{faction_block}
# What you see
{render_view(agent, world, percept)}

# Your move
Respond with one action in the required JSON schema."""
