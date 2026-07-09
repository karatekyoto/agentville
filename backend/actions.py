# action schema, validation, resolution.
# model picks the action, THIS file decides what actually happens.
# all state changes + rel deltas live here, never in the model output
import random
from typing import Literal, Optional

from pydantic import BaseModel

import config as C
from context import chebyshev

DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0),
        "NE": (1, -1), "NW": (-1, -1), "SE": (1, 1), "SW": (-1, 1)}


class AgentAction(BaseModel):
    action: Literal["move", "trade", "talk", "attack", "gather", "rest", "wait"]
    target: Optional[str] = None          # agent id/name or resource
    direction: Optional[Literal["N", "S", "E", "W", "NE", "NW", "SE", "SW"]] = None
    item: Optional[str] = None
    amount: Optional[int] = None
    dialogue: Optional[str] = None
    reasoning: str = ""                   # shows up in the log, handy for debugging


def wait(reason: str) -> AgentAction:
    return AgentAction(action="wait", reasoning=reason)


# model sometimes gives a name not an id - accept either
def resolve_target(raw: Optional[str], sim):
    if not raw:
        return None
    if raw in sim.agents:
        return sim.agents[raw]
    low = raw.strip().lower()
    for a in sim.agents.values():
        if a.name.lower() == low or a.id == low:
            return a
    return None


# schema gives us valid JSON; this catches valid-but-illegal moves
def validate(agent, action: AgentAction, sim) -> AgentAction:
    world = sim.world
    if agent.stats["energy"] <= C.FORCED_REST_THRESHOLD and action.action != "rest":
        return AgentAction(action="rest", reasoning="Too exhausted to do anything else.")

    if action.action == "move":
        if not action.direction:
            return wait("Tried to move with no direction.")
        dx, dy = DIRS[action.direction]
        nx, ny = agent.position[0] + dx, agent.position[1] + dy
        if not world.passable(nx, ny):
            return wait(f"The way {action.direction} is blocked.")

    elif action.action in ("trade", "talk", "attack"):
        target = resolve_target(action.target, sim)
        if not target or not target.alive or target.id == agent.id:
            return wait("No valid target for that.")
        action.target = target.id
        d = chebyshev(agent.position, target.position)
        rng = {"trade": C.TRADE_RANGE, "talk": C.TALK_RANGE,
               "attack": C.ATTACK_RANGE}[action.action]
        if d > rng:
            return wait(f"{target.name} is too far away to {action.action}.")
        if action.action == "trade":
            item, amount = action.item, max(1, action.amount or 1)
            if not item or item == "gold":
                return wait("No valid item offered in trade.")
            if agent.inventory.get(item, 0) < amount:
                return wait(f"Doesn't actually have {amount} {item} to trade.")
            action.amount = amount

    elif action.action == "gather":
        here = world.tile(*agent.position)
        recipe = C.RECIPES.get(agent.role)
        at_workshop = recipe and here.structure == recipe[0] and all(
            agent.inventory.get(k, 0) >= v for k, v in recipe[1].items())
        has_resource = here.resource and here.resource["qty"] > 0
        if not has_resource and not at_workshop:
            return wait("Nothing to gather or work on here.")
    return action


# fixed deltas only. do NOT let the model pick these
def adjust_relationship(a, b, delta: float):
    for x, y in ((a, b), (b, a)):
        cur = x.relationships.get(y.id, 0.0)
        x.relationships[y.id] = max(C.REL_MIN, min(C.REL_MAX, cur + delta))


def _spend(agent, action_name):
    agent.stats["energy"] = max(0, agent.stats["energy"]
                                - C.ENERGY_COSTS.get(action_name, 0))


def b_accepts(b, seller, item, amount, cost) -> bool:
    if b.inventory.get("gold", 0) < cost:
        return False
    rel = b.relationships.get(seller.id, 0.0)
    if rel < -0.2:
        return False
    needs = item in C.ROLE_WANTS.get(b.role, [])
    return needs or rel > 0.3 or random.random() < 0.15


# apply an action to the world
def resolve(agent, action: AgentAction, sim):
    world = sim.world
    agent.last_action = action.model_dump()
    sim.mark_agent(agent)
    kind = action.action
    _spend(agent, kind)

    if kind == "wait":
        return

    if kind == "move":
        dx, dy = DIRS[action.direction]
        agent.position[0] += dx
        agent.position[1] += dy
        return

    if kind == "rest":
        bonus = C.REST_STRUCTURE_BONUS if world.tile(*agent.position).structure \
            in ("tavern", "well") else 0
        agent.stats["energy"] = min(100, agent.stats["energy"]
                                    + C.REST_RECOVERY + bonus)
        return

    if kind == "gather":
        here = world.tile(*agent.position)
        recipe = C.RECIPES.get(agent.role)
        if recipe and here.structure == recipe[0] and all(
                agent.inventory.get(k, 0) >= v for k, v in recipe[1].items()):
            for k, v in recipe[1].items():
                agent.inventory[k] -= v
            out, n = recipe[2]
            agent.inventory[out] = agent.inventory.get(out, 0) + n
            agent.remember(f"Worked at the {recipe[0]} and made {n} {out}")
            sim.log("action", f"{agent.name} works the {recipe[0]}: "
                              f"{'+'.join(f'{v} {k}' for k, v in recipe[1].items())}"
                              f" \u2192 {n} {out}.")
        elif here.resource and here.resource["qty"] > 0:
            rtype = here.resource["type"]
            take = min(C.GATHER_YIELD[rtype], here.resource["qty"])
            if world.weather == "rain":
                take = max(1, take - 1)
            here.resource["qty"] -= take
            agent.inventory[rtype] = agent.inventory.get(rtype, 0) + take
            agent.remember(f"Gathered {take} {rtype}")
            sim.mark_tile(*agent.position)
        return

    target = sim.agents[action.target]
    sim.mark_agent(target)

    if kind == "talk":
        line = (action.dialogue or "...").strip()[:160]
        # healer talking to a hurt neighbor = heals them
        if agent.role == "healer" and target.stats["health"] < 60 \
                and agent.inventory.get("herbs", 0) > 0:
            agent.inventory["herbs"] -= 1
            target.stats["health"] = min(100, target.stats["health"] + 15)
            sim.log("talk", f"{agent.name} treats {target.name}'s wounds "
                            f"with herbs. \u201c{line}\u201d")
            target.remember(f"{agent.name} treated my wounds")
            agent.remember(f"Treated {target.name}'s wounds")
        else:
            sim.log("talk", f"{agent.name} \u2192 {target.name}: \u201c{line}\u201d")
            agent.remember(f'I said to {target.name}: "{line}"')
            target.remember(f'{agent.name} said to me: "{line}"')
        # gossips leak a memory to whoever they talk to
        if ("gossip" in agent.personality or agent.role == "tavern keeper") \
                and agent.short_term:
            leaked = random.choice(list(agent.short_term))
            if not leaked.startswith("Heard from"):
                target.remember(f"Heard from {agent.name}: {leaked}")
        adjust_relationship(agent, target, C.REL_TALK)
        return

    if kind == "trade":
        item, amount = action.item, action.amount
        cost = C.PRICES.get(item, 10) * amount
        if not b_accepts(target, agent, item, amount, cost):
            adjust_relationship(agent, target, C.REL_TRADE_DECLINED)
            sim.log("trade", f"{target.name} declines {agent.name}'s offer "
                             f"of {amount} {item}.")
            agent.remember(f"{target.name} declined my offer of {amount} {item}")
            target.remember(f"Declined {agent.name}'s offer of {amount} {item}")
            return
        # swap goods+gold atomically
        agent.inventory[item] -= amount
        target.inventory[item] = target.inventory.get(item, 0) + amount
        target.inventory["gold"] -= cost
        agent.inventory["gold"] = agent.inventory.get("gold", 0) + cost
        adjust_relationship(agent, target, C.REL_TRADE_SUCCESS)
        sim.log("trade", f"{agent.name} sells {amount} {item} to "
                         f"{target.name} for {cost} gold.")
        agent.remember(f"Sold {amount} {item} to {target.name} for {cost} gold (success)")
        target.remember(f"Bought {amount} {item} from {agent.name} for {cost} gold")
        return

    if kind == "attack":
        roll = random.random()
        att_power = agent.attack_power() + roll * C.COMBAT_ROLL_WEIGHT
        dfn_power = target.stats["defense"] + (1 - roll) * C.COMBAT_ROLL_WEIGHT
        winner, loser = (agent, target) if att_power > dfn_power else (target, agent)
        dmg = random.randint(*C.COMBAT_DAMAGE)
        loser.stats["health"] -= dmg
        adjust_relationship(agent, target, C.REL_COMBAT)
        loot = int(loser.inventory.get("gold", 0) * C.COMBAT_LOOT_GOLD_FRACTION)
        if loot > 0:
            loser.inventory["gold"] -= loot
            winner.inventory["gold"] = winner.inventory.get("gold", 0) + loot
        sim.log("combat", f"{agent.name} attacks {target.name} - "
                          f"{winner.name} prevails ({loser.name} takes {dmg} damage"
                          f"{f', loses {loot} gold' if loot else ''}).")
        winner.remember(f"Fought {loser.name} and won"
                        + (f", took {loot} gold" if loot else ""))
        loser.remember(f"Fought {winner.name} and lost {dmg} health"
                       + (f" and {loot} gold" if loot else ""))
        if loser.stats["health"] <= 0:
            loser.alive = False
            loser.stats["health"] = 0
            sim.log("death", f"{loser.name} has died.")
            for a in sim.agents.values():
                if a.alive and a.relationships.get(loser.id, 0) > 0.3:
                    a.remember(f"{loser.name} was killed by {winner.name}")
        return
