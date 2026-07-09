# Agentville

A little village that runs itself. 16 characters — farmers, a blacksmith, merchants, a warrior, a couple of bandits — wander a grid, trade with each other, gossip, get into fights, form alliances, and generally cause problems. You watch it happen in real time in the browser and poke at it by throwing events like droughts and bandit raids into the mix.

Each character decides what to do on their own (either a local LLM or a built-in rule-based fallback), but the *outcomes* — who wins a fight, whether a trade goes through — are all handled by plain code so the world never contradicts itself.

Can be run without a GPU or API, but there is more creativity and possible actions with a GPU.

## Running it

You need Python 3.10+. The frontend is already built and bundled, so you don't need Node unless you want to change the UI. After CDing into the folder,

```bash
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --port 8000
```

Open http://localhost:8000, hit Play, and click on anyone to see what's going on in their head.

On Windows use PowerShell and the same commands (if `python` doesn't work, try `py`).

## What you're looking at

The map is a 60×60 world — forest to the west, mountains east, a lake down south, and a road running along the top where the bandits hang around. Dots are people. A colored ring around a dot means they've fallen into a faction with others; a little red mark means they're hurt.

Three tabs on the right:
- **Event log** — everything happening, color-coded (trades green, fights red, talk blue, events amber).
- **Agent** — click anyone to see their goals, inventory, relationships, and memory.
- **Factions** — the groups that have formed on their own.

Up top you can pause/resume, change the speed, save the world to a file, and inject events.

## The characters

There are 16, and they need each other, which is what makes things interesting:

- **Producers** make raw stuff — Bram (the only farmer, so the only wheat), Doran (the only miner, so the only ore), Senna (hunter), Wick (woodcutter, and a huge gossip)
- **Artisans** turn that into goods — Halvard (blacksmith, needs Doran's ore), Mira (baker, needs Bram's wheat), Odo (healer)
- **Traders** move it all around — Kira and Aldric (rival merchants), Petra (a broker who plays every side)
- **Enforcers** — Gorm (a warrior with a grudge) and Sela (a mercenary for hire)
- **Predators** — Rook (a bandit, the threat from outside) and Vane (a thief, the threat from inside)
- **Wildcards** — Elder Wren (pulls strings) and Toma (runs the tavern, owes Aldric money)

They start with grudges and debts already baked in, so it doesn't take long for something to kick off. And because everything is a chain — Doran is the *only* source of ore — knocking out one person ripples through everyone. If Doran dies, Halvard can't make weapons, the fighters get weaker, and the bandits start winning.

## How it works under the hood

Every tick, the sim:

1. advances time, weather, and seasons, and regrows resources
2. works out what each character can see (vision shrinks at night and in forests, grows on mountains)
3. builds a prompt for each one and asks the brain what they want to do
4. throws out anything illegal (trading wheat you don't have, walking into a lake)
5. actually resolves the action in code
6. runs occasional bookkeeping — compressing memories, recomputing factions
7. sends just the changes to the browser over a websocket

The important idea: **the brain only decides what a character *wants* to do. Code decides what actually happens.** A fight's winner comes from stats + a dice roll, not from the model narrating it. Relationship changes are fixed numbers. So even if the model says something weird, the world stays consistent.

**Memory** works in two layers. Everyone keeps their last 10 events word-for-word, plus a short running summary of the stuff that matters — grudges, reputation, big discoveries. The summary gets rewritten periodically and drops the boring stuff, so characters hold onto a grudge for days while forgetting who they said hello to.

**Factions** aren't scripted. Every so often the sim looks at who likes who (using community detection on the relationship graph) and groups.

## Using a real model

Set the `BRAIN` environment variable:

| `BRAIN` | What you need |
|---|---|
| `rule` (default) | nothing — heuristics, runs anywhere |
| `ollama` | [Ollama](https://ollama.com) installed + `ollama pull llama3.1:8b`. Easiest on Windows. |
| `vllm` | `pip install vllm` (Linux or WSL2). Batches the whole tick at once. |

```bash
# Ollama
BRAIN=ollama python -m uvicorn main:app --port 8000

# vLLM with a 4-bit model
BRAIN=vllm VLLM_MODEL=casperhansen/mistral-7b-instruct-v0.2-awq python -m uvicorn main:app --port 8000
```

If you've got a 16GB card, use a 4-bit (AWQ/GPTQ) model — a full-precision 7B barely fits and leaves no room to run several characters at once. 4-bit drops the weights to ~5GB and you can comfortably run 20+ of them per tick.

If you are using Windows, use $env:BRAIN="ollama" after cd backend.

## Events

Inject these from the toolbar:

- **Drought** — wheat stops growing, so people start hoarding and prices climb
- **Bandit raid** — extra bandits show up on the road
- **Festival** — everyone's in a good mood for a day
- **Gold rush** — gold appears up north and people scramble for it

Nobody is told to react. They just find wheat scarce, or bandits in their face, and deal with it.

## Tweaking it

`backend/config.py` has all the dials — vision range, how fast relationships shift, combat randomness, tick speed, temperature. Change a number, restart, watch how different the village turns out.

## Layout

```
backend/
  config.py       all the settings
  world.py        grid, terrain, time, weather
  agent.py        agent state + memory
  context.py      what an agent sees + its prompt
  actions.py      validation + resolving actions
  llm_client.py   the three brains
  memory.py       memory compression
  factions.py     faction detection
  events.py       droughts, raids, etc.
  sim.py          the tick loop
  main.py         server + websocket
  seeds/agents.json   the 16 characters and their starting grudges
frontend/         react + canvas UI (prebuilt in dist/)
```

## Tests

```bash
cd backend && python -m pytest tests/ -q
```

## License

MIT — do whatever you want with it.
