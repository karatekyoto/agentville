# grid, terrain gen, time/weather, resource regen
import random
from dataclasses import dataclass, field
from typing import Optional

import config as C

PASSABLE = {"grass", "forest", "road"}


@dataclass
class Tile:
    terrain: str = "grass"                       # grass/water/forest/mountain/road
    resource: Optional[dict] = None              # {"type","qty"} or None
    structure: Optional[str] = None              # market/well/tavern/forge/bakery/granary

    def to_dict(self):
        return {"terrain": self.terrain, "resource": self.resource,
                "structure": self.structure}


class World:
    def __init__(self, seed: int = C.WORLD_SEED):
        self.rng = random.Random(seed)
        self.tick = 0
        self.day = 1
        self.time_index = 0
        self.season_index = 0
        self.weather = "clear"
        self.active_events: dict[str, int] = {}  # name -> ticks left
        self.grid: list[list[Tile]] = [[Tile() for _ in range(C.GRID_W)]
                                       for _ in range(C.GRID_H)]
        self._generate_terrain()

    # random-walk blob painter for terrain
    def _blob(self, cx, cy, size, terrain):
        x, y = cx, cy
        for _ in range(size):
            if 0 <= x < C.GRID_W and 0 <= y < C.GRID_H:
                self.grid[y][x].terrain = terrain
            x += self.rng.choice([-1, 0, 1])
            y += self.rng.choice([-1, 0, 1])
            x = max(0, min(C.GRID_W - 1, x))
            y = max(0, min(C.GRID_H - 1, y))

    def _generate_terrain(self):
        # forest: west band + NE patch
        for _ in range(14):
            self._blob(self.rng.randint(4, 16), self.rng.randint(6, 50), 40, "forest")
        for _ in range(4):
            self._blob(self.rng.randint(44, 54), self.rng.randint(4, 12), 25, "forest")
        # mountains east
        for _ in range(10):
            self._blob(self.rng.randint(46, 58), self.rng.randint(18, 42), 35, "mountain")
        # lake south
        for _ in range(6):
            self._blob(self.rng.randint(20, 30), self.rng.randint(48, 55), 30, "water")
        # north road (where bandits lurk) - horizontal strip at y=8
        for x in range(C.GRID_W):
            self.grid[8][x].terrain = "road"
        # village -> road spur
        for y in range(9, 31):
            self.grid[y][30].terrain = "road"

        # structures, village center ~(30,30)
        for (x, y), s in {(30, 30): "market", (28, 29): "well", (32, 31): "tavern",
                          (29, 33): "forge", (31, 28): "bakery",
                          (27, 31): "granary"}.items():
            t = self.grid[y][x]
            t.terrain = "grass"
            t.structure = s

        # wheat fields by the farm
        for x in range(22, 27):
            for y in range(36, 41):
                if self.grid[y][x].terrain == "grass" and self.rng.random() < 0.8:
                    self.grid[y][x].resource = {"type": "wheat", "qty": 8}
        placed = {"wood": 0, "ore": 0, "gold": 0, "meat": 0, "herbs": 0, "stone": 0}
        for y in range(C.GRID_H):
            for x in range(C.GRID_W):
                t = self.grid[y][x]
                if t.resource or t.structure:
                    continue
                r = self.rng.random()
                if t.terrain == "forest":
                    if r < 0.10 and placed["wood"] < 40:
                        t.resource = {"type": "wood", "qty": 6}; placed["wood"] += 1
                    elif r < 0.13 and placed["meat"] < 12:
                        t.resource = {"type": "meat", "qty": 3}; placed["meat"] += 1
                elif t.terrain == "grass" and self._adjacent_to(x, y, "mountain"):
                    # ore/gold on foothills not the mountain itself (else unreachable)
                    if r < 0.30 and placed["ore"] < 15:
                        t.resource = {"type": "ore", "qty": 5}; placed["ore"] += 1
                    elif r < 0.38 and placed["gold"] < 6:
                        t.resource = {"type": "gold", "qty": 4}; placed["gold"] += 1
                    elif r < 0.55 and placed["stone"] < 10:
                        t.resource = {"type": "stone", "qty": 6}; placed["stone"] += 1
                elif t.terrain == "grass" and 16 <= x <= 22:
                    if r < 0.03 and placed["herbs"] < 8:
                        t.resource = {"type": "herbs", "qty": 3}; placed["herbs"] += 1

    # any of the 8 neighbors this terrain?
    def _adjacent_to(self, x, y, terrain) -> bool:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if self.in_bounds(nx, ny) and self.grid[ny][nx].terrain == terrain:
                    return True
        return False

    @property
    def time_of_day(self) -> str:
        return C.TIMES_OF_DAY[self.time_index]

    @property
    def season(self) -> str:
        return C.SEASONS[self.season_index]

    def tile(self, x: int, y: int) -> Tile:
        return self.grid[y][x]

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < C.GRID_W and 0 <= y < C.GRID_H

    def passable(self, x: int, y: int) -> bool:
        return self.in_bounds(x, y) and self.grid[y][x].terrain in PASSABLE

    # one tick: time/weather/events/regen
    def advance(self, sim) -> None:
        self.tick += 1
        self.time_index = (self.time_index + 1) % C.TICKS_PER_DAY
        new_day = self.time_index == 0
        if new_day:
            self.day += 1
            if (self.day - 1) % C.DAYS_PER_SEASON == 0:
                self.season_index = (self.season_index + 1) % len(C.SEASONS)
                sim.log("event", f"The season turns to {self.season}.")
            # weather roll
            w = self.rng.random()
            self.weather = "storm" if w < 0.08 else "rain" if w < 0.30 else "clear"

        # tick down active events
        for name in list(self.active_events):
            self.active_events[name] -= 1
            if self.active_events[name] <= 0:
                del self.active_events[name]
                sim.log("event", f"The {name.replace('_', ' ')} has ended.")

        # regen resources each morning (drought/winter stop wheat)
        if new_day:
            drought = "drought" in self.active_events
            winter = self.season == "winter"
            for y in range(C.GRID_H):
                for x in range(C.GRID_W):
                    res = self.grid[y][x].resource
                    if not res:
                        continue
                    cap = {"wheat": 8, "wood": 6, "ore": 5, "gold": 4,
                           "meat": 3, "herbs": 3, "stone": 6}[res["type"]]
                    if res["type"] == "wheat" and (drought or winter):
                        continue
                    if res["qty"] < cap:
                        res["qty"] += 1
                        sim.mark_tile(x, y)

    def meta(self) -> dict:
        return {"tick": self.tick, "day": self.day, "time_of_day": self.time_of_day,
                "season": self.season, "weather": self.weather,
                "active_events": list(self.active_events.keys())}

    def to_dict(self) -> dict:
        return {
            "meta": self.meta(),
            "terrain": [[self.grid[y][x].terrain for x in range(C.GRID_W)]
                        for y in range(C.GRID_H)],
            "tiles": {f"{x},{y}": self.grid[y][x].to_dict()
                      for y in range(C.GRID_H) for x in range(C.GRID_W)
                      if self.grid[y][x].resource or self.grid[y][x].structure},
        }

    def load_dict(self, data: dict) -> None:
        m = data["meta"]
        self.tick, self.day = m["tick"], m["day"]
        self.time_index = C.TIMES_OF_DAY.index(m["time_of_day"])
        self.season_index = C.SEASONS.index(m["season"])
        self.weather = m["weather"]
        self.active_events = {e: 999 for e in m.get("active_events", [])} \
            if isinstance(m.get("active_events"), list) else m.get("active_events", {})
        if "active_events_full" in data:
            self.active_events = data["active_events_full"]
        for y in range(C.GRID_H):
            for x in range(C.GRID_W):
                self.grid[y][x] = Tile(terrain=data["terrain"][y][x])
        for key, td in data["tiles"].items():
            x, y = map(int, key.split(","))
            self.grid[y][x].resource = td["resource"]
            self.grid[y][x].structure = td["structure"]
