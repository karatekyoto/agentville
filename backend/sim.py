# main tick loop.
# tick = advance world -> build prompts -> infer -> validate -> resolve
#        -> (memory/faction jobs) -> broadcast diff
import asyncio
import json
import random
import time
from pathlib import Path

import config as C
from agent import Agent
from world import World
from context import build_spatial_index, build_prompt
from actions import validate, resolve
from memory import run_summaries
from factions import recompute_factions
from events import apply_event

SNAP_DIR = Path(__file__).parent / "snapshots"


class Sim:
    def __init__(self, brain, seed_file: Path):
        self.brain = brain
        self.world = World()
        self.agents: dict[str, Agent] = {}
        self.factions: dict[str, list[str]] = {}
        self.spatial = {}
        self.structure_pos = {}
        self.running = C.SIM_AUTOSTART
        self.speed = C.TICK_SECONDS
        self.subscribers: set = set()
        self.event_queue: list[str] = []
        # what changed this tick, sent as a diff
        self._dirty_agents: set[str] = set()
        self._dirty_tiles: set[tuple] = set()
        self._log_buffer: list[dict] = []
        self.log_history: list[dict] = []

        self._index_structures()
        self._load_seeds(seed_file)

    # find structures once at startup
    def _index_structures(self):
        for y in range(C.GRID_H):
            for x in range(C.GRID_W):
                s = self.world.tile(x, y).structure
                if s:
                    self.structure_pos[s] = (x, y)

    def _load_seeds(self, seed_file: Path):
        data = json.loads(seed_file.read_text())
        for d in data["agents"]:
            a = Agent.from_dict(d)
            self.agents[a.id] = a
        # seed asymmetric relationships from the fault-line matrix
        for src, rels in data.get("relationships", {}).items():
            for dst, score in rels.items():
                if src in self.agents:
                    self.agents[src].relationships[dst] = score

    # mark things dirty so they go in the next diff
    def mark_agent(self, agent: Agent):
        self._dirty_agents.add(agent.id)

    def mark_tile(self, x: int, y: int):
        self._dirty_tiles.add((x, y))

    def log(self, kind: str, text: str):
        entry = {"tick": self.world.tick, "type": kind, "text": text}
        self._log_buffer.append(entry)
        self.log_history.append(entry)
        if len(self.log_history) > 1200:
            del self.log_history[:300]

    async def tick(self):
        # 1. advance world + apply queued events
        self.world.advance(self)
        for name in self.event_queue:
            apply_event(self, name)
        self.event_queue.clear()

        # night = everyone regens some energy
        if self.world.time_of_day == "night":
            regen = C.NIGHT_ENERGY_REGEN
            if "festival" in self.world.active_events:
                regen = int(regen * 1.5)
            for a in self.agents.values():
                if a.alive and a.stats["energy"] < 100:
                    a.stats["energy"] = min(100, a.stats["energy"] + regen)
                    self.mark_agent(a)

        # 2-3. build prompts, run the brain on all of them
        self.spatial = build_spatial_index(self.agents.values())
        order = [a for a in self.agents.values() if a.alive]
        random.shuffle(order)                      # so turn order is fair
        prompts = [build_prompt(a, self.world, self) for a in order]
        t0 = time.time()
        actions = await self.brain.decide_batch(order, prompts, self)
        self.last_inference_ms = int((time.time() - t0) * 1000)

        # 4-6. validate + resolve each action
        for agent, action in zip(order, actions):
            if not agent.alive:                    # could've died earlier this tick
                continue
            action = validate(agent, action, self)
            resolve(agent, action, self)

        # periodic jobs
        if self.world.tick % C.SUMMARIZE_INTERVAL == 0:
            await run_summaries(self)
        if self.world.tick % C.FACTION_INTERVAL == 0:
            recompute_factions(self)

        # 7. push the diff
        await self.broadcast(self.make_diff())

    def make_diff(self) -> dict:
        diff = {
            "type": "diff",
            "meta": self.world.meta(),
            "agents": {aid: self.agents[aid].to_dict()
                       for aid in self._dirty_agents if aid in self.agents},
            "tiles": {f"{x},{y}": self.world.tile(x, y).to_dict()
                      for (x, y) in self._dirty_tiles},
            "log": list(self._log_buffer),
            "factions": self.factions,
            "inference_ms": getattr(self, "last_inference_ms", 0),
        }
        self._dirty_agents.clear()
        self._dirty_tiles.clear()
        self._log_buffer.clear()
        return diff

    def snapshot(self) -> dict:
        return {
            "type": "snapshot",
            "world": self.world.to_dict(),
            "agents": {aid: a.to_dict() for aid, a in self.agents.items()},
            "factions": self.factions,
            "log": self.log_history[-100:],
            "control": {"running": self.running, "speed": self.speed,
                        "brain": self.brain.name},
            "active_events_full": dict(self.world.active_events),
        }

    # websocket send helpers
    async def broadcast(self, payload: dict):
        if not self.subscribers:
            return
        msg = json.dumps(payload)
        dead = []
        for ws in self.subscribers:
            try:
                await ws.send_text(msg)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.subscribers.discard(ws)

    def save(self, name: str | None = None) -> str:
        SNAP_DIR.mkdir(exist_ok=True)
        name = name or f"snap_{int(time.time())}"
        path = SNAP_DIR / f"{name}.json"
        snap = self.snapshot()
        snap["log"] = self.log_history[-200:]
        path.write_text(json.dumps(snap))
        self.log("system", f"World saved as {name}.")
        return name

    def load(self, name: str):
        data = json.loads((SNAP_DIR / f"{name}.json").read_text())
        w = data["world"]
        w["active_events_full"] = data.get("active_events_full", {})
        self.world.load_dict(w)
        self.agents = {aid: Agent.from_dict(d)
                       for aid, d in data["agents"].items()}
        self.factions = data.get("factions", {})
        self.log_history = data.get("log", [])
        self._index_structures()
        self.log("system", f"World restored from {name}.")

    # background loop, respects pause
    async def run_forever(self):
        while True:
            if self.running:
                try:
                    await self.tick()
                except Exception as e:  # noqa: BLE001
                    self.log("system", f"Tick error: {type(e).__name__}: {e}")
                    await self.broadcast(self.make_diff())
                await asyncio.sleep(self.speed)
            else:
                await asyncio.sleep(0.1)
