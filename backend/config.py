# all the knobs. tweak these to change how the sim behaves
import os

# world
GRID_W, GRID_H = 60, 60
TICKS_PER_DAY = 4
DAYS_PER_SEASON = 10
SEASONS = ["spring", "summer", "autumn", "winter"]
TIMES_OF_DAY = ["morning", "afternoon", "evening", "night"]
WORLD_SEED = int(os.getenv("WORLD_SEED", "42"))

# perception / vision
VISION_RADIUS = 5                  # base, before terrain/time modifiers
NIGHT_VISION_PENALTY = 2
FOREST_VISION_PENALTY = 1
MOUNTAIN_VISION_BONUS = 2
VISION_MIN, VISION_MAX = 2, 8
SPATIAL_CELL = 5                   # spatial hash bucket size

# interaction ranges (chebyshev dist)
TRADE_RANGE = 2
TALK_RANGE = 3
ATTACK_RANGE = 1

# relationship deltas. keep these fixed - never let the model set them
REL_TRADE_SUCCESS = +0.05
REL_TRADE_DECLINED = -0.02
REL_TALK = +0.03
REL_COMBAT = -0.30
REL_MIN, REL_MAX = -1.0, 1.0
FACTION_EDGE_THRESHOLD = 0.4       # min rel score to count as a graph edge
FACTION_INTERVAL = 50             # ticks between louvain re-runs

# combat
COMBAT_ROLL_WEIGHT = 10            # att+roll*W vs def+(1-roll)*W
COMBAT_DAMAGE = (20, 40)
COMBAT_LOOT_GOLD_FRACTION = 0.25
WEAPON_ATTACK_BONUS = 5

# memory
SHORT_TERM_MAXLEN = 10
SUMMARIZE_INTERVAL = 10           # keep <= maxlen or events get evicted unsummarized

# energy
ENERGY_COSTS = {"move": 3, "gather": 8, "attack": 10, "trade": 2,
                "talk": 1, "rest": 0, "wait": 0}
REST_RECOVERY = 30
REST_STRUCTURE_BONUS = 10         # bonus at tavern/well
NIGHT_ENERGY_REGEN = 10
FORCED_REST_THRESHOLD = 0         # energy <= this -> forced rest

# economy
PRICES = {"wheat": 8, "bread": 12, "meat": 10, "wood": 5, "ore": 15,
          "hide": 6, "herbs": 7, "stone": 4, "weapon": 60}
GATHER_YIELD = {"wheat": 2, "wood": 2, "ore": 1, "gold": 1, "meat": 1,
                "herbs": 1, "stone": 1}
ROLE_WANTS = {
    "farmer": ["wood"], "miner": ["bread", "meat"], "hunter": ["bread"],
    "woodcutter": ["bread", "meat"], "blacksmith": ["ore", "wood"],
    "baker": ["wheat", "wood"], "healer": ["herbs"],
    "merchant": ["wheat", "ore", "hide", "wood", "meat", "herbs"],
    "broker": ["ore", "weapon"], "warrior": ["weapon", "bread", "meat"],
    "mercenary": ["weapon", "meat"], "bandit": [], "thief": [],
    "elder": ["bread", "herbs"], "tavern keeper": ["bread", "meat", "wheat"],
}
# role -> (workshop structure, inputs, output)
RECIPES = {
    "baker": ("bakery", {"wheat": 2}, ("bread", 1)),
    "blacksmith": ("forge", {"ore": 2}, ("weapon", 1)),
}

# llm / brain
BRAIN = os.getenv("BRAIN", "rule")             # rule | ollama | vllm
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.8"))
MAX_TOKENS = 150
VLLM_MODEL = os.getenv("VLLM_MODEL", "casperhansen/mistral-7b-instruct-v0.2-awq")
VLLM_MAX_MODEL_LEN = 4096
VLLM_GPU_MEM = 0.90
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")

# loop
TICK_SECONDS = float(os.getenv("TICK_SECONDS", "2.0"))
SIM_AUTOSTART = os.getenv("SIM_AUTOSTART", "1") == "1"
