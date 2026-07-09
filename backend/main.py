# fastapi app: ws endpoint + admin rest + serves the built frontend.
# run: python -m uvicorn main:app --port 8000
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config as C
from llm_client import make_brain
from sim import Sim, SNAP_DIR
from events import EVENT_NAMES

HERE = Path(__file__).parent
DIST = HERE.parent / "frontend" / "dist"

sim: Sim | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global sim
    sim = Sim(make_brain(), HERE / "seeds" / "agents.json")
    task = asyncio.create_task(sim.run_forever())
    print(f"[agentville] brain={sim.brain.name} agents={len(sim.agents)} "
          f"autostart={sim.running}")
    yield
    task.cancel()


app = FastAPI(title="Agentville", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])


# ws: send full snapshot on connect, then diffs come from the sim loop
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    await ws.send_text(json.dumps(sim.snapshot()))
    sim.subscribers.add(ws)
    try:
        while True:
            await ws.receive_text()  # client doesn't need to send anything
    except WebSocketDisconnect:
        sim.subscribers.discard(ws)


# admin controls
class ControlBody(BaseModel):
    action: str                    # play | pause | speed
    value: float | None = None


@app.post("/api/control")
async def control(body: ControlBody):
    if body.action == "play":
        sim.running = True
    elif body.action == "pause":
        sim.running = False
    elif body.action == "speed" and body.value:
        sim.speed = max(0.2, min(10.0, float(body.value)))
    await sim.broadcast({"type": "control",
                         "running": sim.running, "speed": sim.speed})
    return {"running": sim.running, "speed": sim.speed}


class EventBody(BaseModel):
    name: str


@app.post("/api/event")
async def inject_event(body: EventBody):
    if body.name not in EVENT_NAMES:
        return {"ok": False, "error": f"unknown event, valid: {EVENT_NAMES}"}
    sim.event_queue.append(body.name)   # picked up next tick
    return {"ok": True, "queued": body.name}


class SnapBody(BaseModel):
    name: str | None = None


@app.post("/api/save")
async def save(body: SnapBody):
    return {"ok": True, "name": sim.save(body.name)}


@app.post("/api/load")
async def load(body: SnapBody):
    was_running = sim.running
    sim.running = False
    await asyncio.sleep(0.05)
    try:
        sim.load(body.name)
    except FileNotFoundError:
        sim.running = was_running
        return {"ok": False, "error": "snapshot not found"}
    await sim.broadcast(sim.snapshot())
    sim.running = was_running
    return {"ok": True}


@app.get("/api/snapshots")
async def snapshots():
    SNAP_DIR.mkdir(exist_ok=True)
    return {"snapshots": sorted(p.stem for p in SNAP_DIR.glob("*.json"))}


@app.get("/api/state")
async def state():
    return sim.snapshot()


# serve the prebuilt react app
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/")
    async def index():
        return FileResponse(DIST / "index.html")
