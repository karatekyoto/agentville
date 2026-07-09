# headless checks: run the sim rule-based, make sure every subsystem fires.
# plus the parse path with hand-written json
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["SIM_AUTOSTART"] = "0"

import pytest

import config as C
from actions import AgentAction, validate, wait
from llm_client import RuleBasedBrain
from sim import Sim

SEEDS = Path(__file__).parent.parent / "seeds" / "agents.json"


def make_sim():
    return Sim(RuleBasedBrain(), SEEDS)


def run_ticks(sim, n):
    async def go():
        for _ in range(n):
            await sim.tick()
    asyncio.run(go())


def test_full_run_exercises_all_systems():
    sim = make_sim()
    run_ticks(sim, 160)
    types = {e["type"] for e in sim.log_history}
    texts = " ".join(e["text"] for e in sim.log_history)
    assert sim.world.tick == 160
    assert "trade" in types, f"no trades happened; log types={types}"
    assert "combat" in types, f"no combat happened; log types={types}"
    assert "talk" in types
    # no tick should have crashed
    assert "Tick error" not in texts, texts
    # long-term memory got written at some point
    assert any(a.long_term_memory for a in sim.agents.values()), \
        "no agent developed long-term memory"
    # no negative inventories / rels out of range
    for a in sim.agents.values():
        for k, v in a.inventory.items():
            assert v >= 0, f"{a.id} has negative {k}"
        assert -1.0 <= min(a.relationships.values(), default=0) \
            and max(a.relationships.values(), default=0) <= 1.0


def test_faction_detection_runs():
    sim = make_sim()
    # jam in strong ties then run detection
    for x, y in [("bram", "mira"), ("mira", "odo"), ("bram", "odo"),
                 ("kira", "petra"), ("petra", "toma"), ("kira", "toma")]:
        sim.agents[x].relationships[y] = 0.6
        sim.agents[y].relationships[x] = 0.6
    from factions import recompute_factions
    recompute_factions(sim)
    assert len(sim.factions) >= 2
    assert sim.agents["bram"].faction is not None
    assert sim.agents["bram"].faction == sim.agents["mira"].faction


def test_events_apply():
    sim = make_sim()
    from events import apply_event
    n0 = len(sim.agents)
    apply_event(sim, "bandit_raid")
    assert len(sim.agents) == n0 + 2
    apply_event(sim, "drought")
    assert "drought" in sim.world.active_events
    apply_event(sim, "gold_rush")
    run_ticks(sim, 12)  # raiders + drought must not crash the loop
    assert "Tick error" not in " ".join(e["text"] for e in sim.log_history)


def test_llm_parse_path_valid_and_invalid():
    sim = make_sim()
    kira = sim.agents["kira"]
    sim.spatial = {}
    from context import build_spatial_index
    sim.spatial = build_spatial_index(sim.agents.values())

    # valid trade, aldric is in range and kira has the wheat
    good = AgentAction.model_validate(json.loads(
        '{"action":"trade","target":"Aldric","item":"wheat","amount":2,'
        '"dialogue":"Fair price?","reasoning":"He buys."}'))
    v = validate(kira, good, sim)
    assert v.action == "trade" and v.target == "aldric"

    # trading more than owned -> should become wait
    over = AgentAction(action="trade", target="aldric", item="wheat", amount=99)
    assert validate(kira, over, sim).action == "wait"

    # walking into a mountain -> wait
    doran = sim.agents["doran"]
    doran.position = [45, 30]
    blocked_dirs = [d for d, (dx, dy) in
                    __import__("actions").DIRS.items()
                    if not sim.world.passable(45 + dx, 30 + dy)]
    if blocked_dirs:
        bad = AgentAction(action="move", direction=blocked_dirs[0])
        assert validate(doran, bad, sim).action == "wait"

    # too far to attack -> wait
    far = AgentAction(action="attack", target="rook")
    assert validate(kira, far, sim).action == "wait"

    # bad action name -> schema rejects it
    with pytest.raises(Exception):
        AgentAction.model_validate(json.loads('{"action":"steal"}'))


def test_snapshot_roundtrip():
    sim = make_sim()
    run_ticks(sim, 25)
    name = sim.save("test_roundtrip")
    tick0 = sim.world.tick
    gold0 = sim.agents["kira"].inventory.get("gold")
    ltm0 = sim.agents["kira"].long_term_memory

    sim2 = make_sim()
    sim2.load(name)
    assert sim2.world.tick == tick0
    assert sim2.agents["kira"].inventory.get("gold") == gold0
    assert sim2.agents["kira"].long_term_memory == ltm0
    assert set(sim2.agents) == set(sim.agents)
    run_ticks(sim2, 5)  # restored world keeps ticking


def test_websocket_and_rest():
    from fastapi.testclient import TestClient
    import main as m
    with TestClient(m.app) as client:
        with client.websocket_connect("/ws") as ws:
            snap = json.loads(ws.receive_text())
            assert snap["type"] == "snapshot"
            assert len(snap["agents"]) == 16
            assert snap["world"]["terrain"][8][0] == "road"
        r = client.post("/api/control", json={"action": "pause"})
        assert r.json()["running"] is False
        r = client.post("/api/event", json={"name": "drought"})
        assert r.json()["ok"] is True
        r = client.post("/api/event", json={"name": "nope"})
        assert r.json()["ok"] is False
        r = client.post("/api/save", json={"name": "api_test"})
        assert r.json()["ok"] is True
        r = client.post("/api/load", json={"name": "api_test"})
        assert r.json()["ok"] is True
