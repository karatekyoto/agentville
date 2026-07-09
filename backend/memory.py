# compress short-term -> long-term, batched for all agents that are due
import config as C


async def run_summaries(sim):
    due = [a for a in sim.agents.values() if a.alive and len(a.short_term) >= 4]
    if not due:
        return
    summaries = await sim.brain.summarize_batch(due)
    for agent, summary in zip(due, summaries):
        if summary:
            agent.long_term_memory = summary
            sim.mark_agent(agent)
