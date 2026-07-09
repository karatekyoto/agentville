# world events. purely mechanical - agents react on their own because
# wheat's gone or bandits showed up, we never tell them to 'react'
import random

import config as C
from agent import Agent

EVENT_NAMES = ["drought", "bandit_raid", "festival", "gold_rush"]


def apply_event(sim, name: str):
    world = sim.world
    if name == "drought":
        world.active_events["drought"] = 20
        sim.log("event", "A drought grips the land - the wheat fields wither.")

    elif name == "festival":
        world.active_events["festival"] = C.TICKS_PER_DAY
        sim.log("event", "A festival begins! Spirits are high across the village.")

    elif name == "gold_rush":
        placed = 0
        for _ in range(60):
            x, y = random.randint(44, 58), random.randint(4, 16)
            t = world.tile(x, y)
            if t.terrain in ("mountain", "forest", "grass") and not t.resource:
                t.resource = {"type": "gold", "qty": 5}
                sim.mark_tile(x, y)
                placed += 1
                if placed >= 4:
                    break
        for a in sim.agents.values():
            if a.alive and random.random() < 0.6:
                a.remember("Heard a rumor of gold discovered to the northeast")
        sim.log("event", "Gold rush! Rumors of new veins in the northeast spread fast.")

    elif name == "bandit_raid":
        n = sum(1 for a in sim.agents.values() if a.dynamic) + 1
        for i in range(2):
            bid = f"raider_{n + i}"
            b = Agent(id=bid, name=f"Raider {'AB'[i]}{n}", role="bandit",
                      personality="ruthless, hungry, follows Rook's lead",
                      position=[min(C.GRID_W - 2, 34 + i * 3), 8],
                      goals=["take gold by force", "answer to no one"],
                      inventory={"gold": 5}, dynamic=True)
            b.stats.update({"attack": 11, "defense": 7})
            for a in sim.agents.values():
                if a.role in ("merchant", "broker", "warrior", "mercenary"):
                    b.relationships[a.id] = -0.5
                    a.relationships[bid] = -0.5
            if "rook" in sim.agents:
                b.relationships["rook"] = 0.5
                sim.agents["rook"].relationships[bid] = 0.5
            sim.agents[bid] = b
            sim.mark_agent(b)
        sim.log("event", "Bandits pour onto the north road!")
