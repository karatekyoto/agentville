# factions = louvain communities on the rel graph. nothing scripted,
# they just fall out of who likes who
import networkx as nx

import config as C


def recompute_factions(sim):
    G = nx.Graph()
    for a in sim.agents.values():
        if not a.alive:
            continue
        for other_id, score in a.relationships.items():
            other = sim.agents.get(other_id)
            if other and other.alive and score >= C.FACTION_EDGE_THRESHOLD:
                # undirected, keep the stronger direction
                w = max(score, other.relationships.get(a.id, 0))
                G.add_edge(a.id, other_id, weight=w)
    try:
        communities = nx.community.louvain_communities(G, weight="weight", seed=7)
    except Exception:
        communities = list(nx.community.greedy_modularity_communities(G))

    old = {a.id: a.faction for a in sim.agents.values()}  # to detect changes
    sim.factions = {}
    assigned = set()
    for comm in communities:
        members = sorted(comm)
        if len(members) < 2:
            continue
        # name it after the most-connected member
        leader = max(members, key=lambda m: G.degree(m))
        fid = f"{leader}_circle"
        sim.factions[fid] = members
        for m in members:
            if m in sim.agents:
                sim.agents[m].faction = fid
                assigned.add(m)
    for a in sim.agents.values():
        if a.id not in assigned:
            a.faction = None
        if old.get(a.id) != a.faction:
            sim.mark_agent(a)
    if sim.factions:
        names = [", ".join(sim.agents[m].name for m in mm if m in sim.agents)
                 for mm in sim.factions.values()]
        sim.log("event", "Alliances settle: " + " / ".join(names))
