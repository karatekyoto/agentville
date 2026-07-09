# three brains, same interface. pick with BRAIN env var.
#   rule   -> no model, heuristics, runs anywhere (default)
#   ollama -> easiest gpu path on windows
#   vllm   -> batched inference, needs wsl2/linux
import asyncio
import json
import random

import config as C
from actions import AgentAction, wait, DIRS
from context import SYSTEM_PROMPT, perceive, chebyshev

SUMMARY_PROMPT = """Compress this character's memory into 2-3 sentences. Keep what shapes
future decisions: relationships, grudges, reputation, discoveries,
unmet goals. Drop routine events.

Existing long-term memory: {long_term}
Recent events to fold in:
{events}

Respond with only the new 2-3 sentence memory, nothing else."""


class Brain:
    name = "base"

    async def decide_batch(self, agents, prompts, sim) -> list[AgentAction]:
        raise NotImplementedError

    async def summarize_batch(self, agents) -> list[str]:
        raise NotImplementedError


# no llm. just enough per-role logic to make every system fire
class RuleBasedBrain(Brain):
    name = "rule"

    ROLE_RESOURCE = {"farmer": "wheat", "miner": "ore", "woodcutter": "wood",
                     "hunter": "meat", "healer": "herbs"}

    async def decide_batch(self, agents, prompts, sim):
        return [self._decide(a, sim) for a in agents]

    async def summarize_batch(self, agents):
        out = []
        keywords = ("won", "lost", "declined", "treated", "betray", "killed",
                    "sold", "bought", "heard from", "stole", "made")
        for a in agents:
            notable = [m for m in a.short_term
                       if any(k in m.lower() for k in keywords)]
            keep = a.long_term_memory.split(". ")[-1:] if a.long_term_memory else []
            sentences = keep + notable[-3:]
            out.append(". ".join(s.rstrip(".") for s in sentences)[:400]
                       + ("." if sentences else ""))
        return out

    # greedy step toward a target tile
    def _step_toward(self, agent, dest, sim):
        best, best_d = None, chebyshev(agent.position, dest)
        options = list(DIRS.items())
        random.shuffle(options)
        for name, (dx, dy) in options:
            nx, ny = agent.position[0] + dx, agent.position[1] + dy
            if sim.world.passable(nx, ny):
                d = chebyshev((nx, ny), dest)
                if d < best_d:
                    best, best_d = name, d
        if best:
            return AgentAction(action="move", direction=best,
                               reasoning=f"Heading toward my target at {dest}.")
        return self._wander(agent, sim, "Path blocked, drifting.")

    def _wander(self, agent, sim, why="Wandering to see what turns up."):
        options = list(DIRS.items())
        random.shuffle(options)
        for name, (dx, dy) in options:
            if sim.world.passable(agent.position[0] + dx, agent.position[1] + dy):
                return AgentAction(action="move", direction=name, reasoning=why)
        return wait("Boxed in.")

    def _nearest(self, agent, percept, pred):
        for other, d in percept["agents"]:
            if pred(other, d):
                return other, d
        return None, None

    SELL_LINES = ["Fresh {item}, best in the valley.",
                  "I've more {item} than I can use - fair price?",
                  "Good {item} for good gold, friend."]
    CHAT_LINES = {"tavern keeper": ["Sit, drink - you won't believe what I heard.",
                                    "Rough roads lately, eh? Another round?",
                                    "Word is someone's been asking about you."],
                  "merchant": ["Any news worth gold today?",
                               "Prices are shifting - buy while you can.",
                               "You look like someone with coin to spend."],
                  "elder": ["A word, if you have a moment.",
                            "This village forgets nothing. Neither do I.",
                            "Peace is a ledger. Someone always owes."]}

    # dump extra goods so gold keeps moving
    def _try_sell_surplus(self, agent, p, sim, item, keep=1):
        have = agent.inventory.get(item, 0)
        if have <= keep:
            return None
        amount = min(2, have - keep)
        buyer = seen = None
        for other, d in p["agents"]:
            wants = item in C.ROLE_WANTS.get(other.role, [])
            if wants and other.inventory.get("gold", 0) >= C.PRICES.get(item, 10) * amount:
                seen = other
                if d <= C.TRADE_RANGE:
                    buyer = other
                    break
        if buyer:
            line = random.choice(self.SELL_LINES).format(item=item)
            return AgentAction(action="trade", target=buyer.id, item=item,
                               amount=amount, dialogue=line,
                               reasoning=f"Surplus {item}; {buyer.name} will pay.")
        if seen and random.random() < 0.6:
            return self._step_toward(agent, seen.position, sim)
        return None

    def _decide(self, agent, sim) -> AgentAction:
        p = perceive(agent, sim.world, sim)
        st = agent.stats

        if st["energy"] < 20:
            return AgentAction(action="rest", reasoning="Running on fumes.")
        if st["health"] < 35:
            threat, _ = self._nearest(
                agent, p, lambda o, d: agent.relationships.get(o.id, 0) < -0.25)
            if threat:
                # flee: step away from the threat
                fx = agent.position[0] + (agent.position[0] - threat.position[0])
                fy = agent.position[1] + (agent.position[1] - threat.position[1])
                return self._step_toward(agent, (fx, fy), sim)
            return AgentAction(action="rest", reasoning="Nursing my wounds.")

        role = agent.role
        here = sim.world.tile(*agent.position)

        # producers/healer: gather + sell surplus
        if role in self.ROLE_RESOURCE:
            want = self.ROLE_RESOURCE[role]
            # miner is the only ore source, so push him at the smith directly
            # otherwise ore->weapon chain never happens
            if role == "miner" and agent.inventory.get("ore", 0) > 4:
                smith = sim.agents.get("halvard")
                if smith and smith.alive:
                    d = chebyshev(agent.position, smith.position)
                    if d <= C.TRADE_RANGE and smith.inventory.get("gold", 0) >= C.PRICES["ore"]:
                        return AgentAction(
                            action="trade", target="halvard", item="ore",
                            amount=min(2, agent.inventory["ore"]),
                            dialogue="Finest ore. And no, the price isn't dropping.",
                            reasoning="Halvard always needs ore; gold is gold.")
                    if smith.inventory.get("gold", 0) >= C.PRICES["ore"]:
                        return self._step_toward(agent, smith.position, sim)
            sell = self._try_sell_surplus(agent, p, sim, want,
                                          keep=2 if role == "healer" else 3)
            if sell:
                return sell
            if here.resource and here.resource["type"] == want \
                    and here.resource["qty"] > 0:
                return AgentAction(action="gather",
                                   reasoning=f"Good {want} right underfoot.")
            spot = next((pos for pos, t, d in p["tiles"]
                         if t.resource and t.resource["type"] == want
                         and t.resource["qty"] > 0), None)
            if spot:
                return self._step_toward(agent, spot, sim)
            # healer: patients before herbs
            if role == "healer":
                hurt, d = self._nearest(agent, p, lambda o, d: o.stats["health"] < 60)
                if hurt and agent.inventory.get("herbs", 0) > 0:
                    if d <= C.TALK_RANGE:
                        return AgentAction(action="talk", target=hurt.id,
                                           dialogue="Hold still, this will help.",
                                           reasoning=f"{hurt.name} needs treatment.")
                    return self._step_toward(agent, hurt.position, sim)
            return self._wander(agent, sim, f"Searching for {want}.")

        # artisans: sell output, craft, chase inputs
        if role in C.RECIPES:
            structure, inputs, (output, _n) = C.RECIPES[role]
            sell = self._try_sell_surplus(agent, p, sim, output,
                                          keep=1 if output == "weapon" else 2)
            if sell:
                return sell
            has_inputs = all(agent.inventory.get(k, 0) >= v
                             for k, v in inputs.items())
            if has_inputs:
                if here.structure == structure:
                    return AgentAction(action="gather",
                                       reasoning="Time to work my craft.")
                spot = sim.structure_pos.get(structure)
                if spot:
                    return self._step_toward(agent, spot, sim)
            need = next((k for k, v in inputs.items()
                         if agent.inventory.get(k, 0) < v), None)
            seller, d = self._nearest(
                agent, p, lambda o, dd: o.inventory.get(need, 0) > 0)
            if seller and d <= C.TRADE_RANGE and random.random() < 0.7:
                # ask THEM by initiating a talk; buying is modeled as them selling,
                # so here we just signal need - simplest path: talk about it.
                return AgentAction(
                    action="talk", target=seller.id,
                    dialogue=f"I'll pay fair gold for {need}, friend.",
                    reasoning=f"Short on {need} for the {structure}.")
            if seller:
                return self._step_toward(agent, seller.position, sim)
            return self._wander(agent, sim, f"Looking for {need}.")

        # merchants/broker: sell what nearby people want
        if role in ("merchant", "broker"):
            for other, d in p["agents"]:
                if d > C.TRADE_RANGE:
                    break
                for item in C.ROLE_WANTS.get(other.role, []):
                    if agent.inventory.get(item, 0) > 0 \
                            and other.inventory.get("gold", 0) >= C.PRICES.get(item, 10):
                        return AgentAction(
                            action="trade", target=other.id, item=item, amount=1,
                            dialogue=f"Fair price for good {item}, no?",
                            reasoning=f"{other.name} looks like a buyer for {item}.")
            # can't initiate a buy, so just work the market crowd
            market = sim.structure_pos.get("market")
            if market and chebyshev(agent.position, market) > 2:
                return self._step_toward(agent, market, sim)
            someone, d = self._nearest(agent, p, lambda o, dd: dd <= C.TALK_RANGE)
            if someone and random.random() < 0.5:
                return AgentAction(action="talk", target=someone.id,
                                   dialogue=random.choice(self.CHAT_LINES["merchant"]),
                                   reasoning="Working the market crowd.")
            return self._wander(agent, sim, "Scouting for customers.")

        # enforcers
        if role in ("warrior", "mercenary"):
            enemy, d = self._nearest(
                agent, p, lambda o, dd: agent.relationships.get(o.id, 0) < -0.3
                or o.role == "bandit")
            if enemy:
                if d <= C.ATTACK_RANGE and random.random() < 0.8:
                    return AgentAction(action="attack", target=enemy.id,
                                       reasoning=f"{enemy.name} has it coming.")
                return self._step_toward(agent, enemy.position, sim)
            patrol = sim.structure_pos.get("market", (30, 30))
            if random.random() < 0.3:
                patrol = (patrol[0], 8)  # swing by the north road
            return self._step_toward(agent, patrol, sim)

        # predators
        if role == "bandit":
            mark, d = self._nearest(
                agent, p, lambda o, dd: o.role != "bandit"
                and o.inventory.get("gold", 0) > 30)
            if mark:
                if d <= C.ATTACK_RANGE:
                    return AgentAction(action="attack", target=mark.id,
                                       reasoning=f"{mark.name}'s purse is heavy.")
                return self._step_toward(agent, mark.position, sim)
            return self._step_toward(agent, (35, 8), sim)  # lurk by the road

        if role == "thief":
            mark, d = self._nearest(
                agent, p, lambda o, dd: o.inventory.get("gold", 0) > 50
                and (o.stats["health"] < 50
                     or len([x for x, _ in p["agents"]]) <= 1))
            if mark and d is not None:
                if d <= C.ATTACK_RANGE and random.random() < 0.5:
                    return AgentAction(action="attack", target=mark.id,
                                       reasoning="No witnesses. Now or never.")
                return self._step_toward(agent, mark.position, sim)
            someone, d = self._nearest(agent, p, lambda o, dd: dd <= C.TALK_RANGE)
            if someone and random.random() < 0.4:
                return AgentAction(action="talk", target=someone.id,
                                   dialogue="Lovely day. Keeping your coin close?",
                                   reasoning="Casing marks while making small talk.")
            return self._wander(agent, sim, "Drifting through the crowd.")

        # wildcards: elder + tavern keeper
        if role == "tavern keeper":
            tavern = sim.structure_pos.get("tavern")
            if tavern and tuple(agent.position) != tavern:
                return self._step_toward(agent, tavern, sim)
            someone, d = self._nearest(agent, p, lambda o, dd: dd <= C.TALK_RANGE)
            if someone:
                return AgentAction(action="talk", target=someone.id,
                                   dialogue=random.choice(self.CHAT_LINES["tavern keeper"]),
                                   reasoning="A tavern runs on talk.")
            return AgentAction(action="rest", reasoning="Minding the bar.")

        someone, d = self._nearest(agent, p, lambda o, dd: dd <= C.TALK_RANGE)
        if someone and random.random() < 0.7:
            return AgentAction(action="talk", target=someone.id,
                               dialogue=random.choice(self.CHAT_LINES["elder"]),
                               reasoning="Influence is spent in conversation.")
        return self._wander(agent, sim, "Keeping an eye on the village.")


# local ollama server. structured output via format=schema
class OllamaBrain(Brain):
    name = "ollama"

    def __init__(self):
        import httpx
        self.client = httpx.AsyncClient(base_url=C.OLLAMA_URL, timeout=120)
        self.schema = AgentAction.model_json_schema()

    async def _one(self, prompt: str) -> AgentAction:
        try:
            r = await self.client.post("/api/chat", json={
                "model": C.OLLAMA_MODEL, "stream": False,
                "format": self.schema,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": prompt}],
                "options": {"temperature": C.TEMPERATURE,
                            "num_predict": C.MAX_TOKENS}})
            r.raise_for_status()
            content = r.json()["message"]["content"]
            return AgentAction.model_validate(json.loads(content))
        except Exception as e:  # noqa: BLE001
            return wait(f"(unparseable model output: {type(e).__name__})")

    async def decide_batch(self, agents, prompts, sim):
        return list(await asyncio.gather(*(self._one(p) for p in prompts)))

    async def _summ(self, agent) -> str:
        prompt = SUMMARY_PROMPT.format(
            long_term=agent.long_term_memory or "(none)",
            events="\n".join(f"- {m}" for m in agent.short_term))
        try:
            r = await self.client.post("/api/chat", json={
                "model": C.OLLAMA_MODEL, "stream": False,
                "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.3, "num_predict": 120}})
            r.raise_for_status()
            return r.json()["message"]["content"].strip()[:500]
        except Exception:  # noqa: BLE001
            return agent.long_term_memory

    async def summarize_batch(self, agents):
        return list(await asyncio.gather(*(self._summ(a) for a in agents)))


# vllm offline engine: batches the whole tick in one generate() call
class VLLMBrain(Brain):
    name = "vllm"

    def __init__(self):
        from vllm import LLM  # heavy, import only if we actually use it
        self.LLM = LLM
        self.llm = LLM(model=C.VLLM_MODEL,
                       quantization="awq" if "awq" in C.VLLM_MODEL.lower() else None,
                       max_model_len=C.VLLM_MAX_MODEL_LEN,
                       gpu_memory_utilization=C.VLLM_GPU_MEM,
                       enable_prefix_caching=True)
        self.schema = AgentAction.model_json_schema()

    def _sampling(self, guided: bool):
        from vllm import SamplingParams
        kwargs = dict(temperature=C.TEMPERATURE, max_tokens=C.MAX_TOKENS)
        if guided:
            try:  # vllm >= 0.6.x
                from vllm.sampling_params import GuidedDecodingParams
                kwargs["guided_decoding"] = GuidedDecodingParams(
                    json=json.dumps(self.schema))
            except ImportError:  # older API
                kwargs["guided_json"] = self.schema
        return SamplingParams(**kwargs)

    def _chat_batch(self, user_prompts, guided, system=SYSTEM_PROMPT):
        convos = [[{"role": "system", "content": system},
                   {"role": "user", "content": p}] for p in user_prompts]
        return self.llm.chat(convos, self._sampling(guided))

    async def decide_batch(self, agents, prompts, sim):
        loop = asyncio.get_running_loop()
        outputs = await loop.run_in_executor(
            None, lambda: self._chat_batch(prompts, guided=True))
        actions = []
        for out in outputs:
            try:
                actions.append(AgentAction.model_validate(
                    json.loads(out.outputs[0].text)))
            except Exception as e:  # noqa: BLE001
                actions.append(wait(f"(unparseable model output: {type(e).__name__})"))
        return actions

    async def summarize_batch(self, agents):
        prompts = [SUMMARY_PROMPT.format(
            long_term=a.long_term_memory or "(none)",
            events="\n".join(f"- {m}" for m in a.short_term)) for a in agents]
        loop = asyncio.get_running_loop()
        outputs = await loop.run_in_executor(
            None, lambda: self._chat_batch(
                prompts, guided=False,
                system="You compress character memories. Reply with only the memory."))
        return [o.outputs[0].text.strip()[:500] for o in outputs]


def make_brain() -> Brain:
    if C.BRAIN == "ollama":
        return OllamaBrain()
    if C.BRAIN == "vllm":
        return VLLMBrain()
    return RuleBasedBrain()
