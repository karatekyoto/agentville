# agent state. two memory tiers: short-term deque (verbatim) + long-term summary.
# resolvers mutate this, never the model directly
from collections import deque
from dataclasses import dataclass, field

import config as C


@dataclass
class Agent:
    id: str
    name: str
    personality: str
    role: str
    position: list                                   # [x,y]
    stats: dict = field(default_factory=lambda: {
        "health": 100, "energy": 100, "attack": 5, "defense": 5})
    inventory: dict = field(default_factory=dict)
    goals: list = field(default_factory=list)
    relationships: dict = field(default_factory=dict)  # id -> -1..1
    faction: str | None = None
    long_term_memory: str = ""
    last_action: dict | None = None
    alive: bool = True
    dynamic: bool = False                            # spawned mid-sim (raiders)
    short_term: deque = field(default_factory=lambda: deque(maxlen=C.SHORT_TERM_MAXLEN))

    def remember(self, text: str) -> None:
        self.short_term.append(text)

    # what others can see about me at a glance
    def public_notes(self) -> str:
        notes = []
        if self.stats["health"] < 50:
            notes.append("looks wounded")
        elif self.stats["energy"] < 30:
            notes.append("looks tired")
        carry = [k for k in self.inventory if k != "gold" and self.inventory[k] > 0]
        if carry:
            notes.append(f"carrying {carry[0]}")
        if "weapon" in self.inventory and self.inventory.get("weapon", 0) > 0:
            notes.append("armed")
        return ", ".join(notes)

    def rel_word(self, score: float) -> str:
        if score >= 0.5: return "close ally"
        if score >= 0.2: return "friendly"
        if score > -0.2: return "neutral"
        if score > -0.5: return "hostile"
        return "sworn enemy"

    def attack_power(self) -> float:
        bonus = C.WEAPON_ATTACK_BONUS if self.inventory.get("weapon", 0) > 0 else 0
        return self.stats["attack"] + bonus

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "personality": self.personality,
            "role": self.role, "position": list(self.position),
            "stats": dict(self.stats), "inventory": dict(self.inventory),
            "goals": list(self.goals), "relationships": dict(self.relationships),
            "faction": self.faction, "long_term_memory": self.long_term_memory,
            "short_term_memory": list(self.short_term),
            "last_action": self.last_action, "alive": self.alive,
            "dynamic": self.dynamic,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Agent":
        a = cls(id=d["id"], name=d["name"], personality=d["personality"],
                role=d["role"], position=list(d["position"]),
                stats=dict(d.get("stats", {})) or None or dict(d.get("stats")),
                inventory=dict(d.get("inventory", {})),
                goals=list(d.get("goals", [])),
                relationships=dict(d.get("relationships", {})),
                faction=d.get("faction"),
                long_term_memory=d.get("long_term_memory", ""),
                last_action=d.get("last_action"),
                alive=d.get("alive", True),
                dynamic=d.get("dynamic", False))
        # ensure required stats exist
        for k, v in {"health": 100, "energy": 100, "attack": 5, "defense": 5}.items():
            a.stats.setdefault(k, v)
        for line in d.get("short_term_memory", []):
            a.short_term.append(line)
        return a
