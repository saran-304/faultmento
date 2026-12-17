"""FaultMemento Band remote agent (optional; the core app never imports this).

When @mentioned in a Band room with a crash log, the agent calls the local FaultMemento API
(POST /api/investigate, memory ON) via a tool and replies with a short brief using Band's
band_send_message tool.

Written against band-sdk 9.3.1 (inspected source: band.Agent.from_config(name, adapter=...),
band.adapters.langgraph.LangGraphAdapter(config, llm=..., checkpointer=..., additional_tools=[...])).
Groq via langchain-groq on Band is NOT verified - see docs/BAND.md.
"""
import asyncio
import os

import httpx
from band import Agent
from band.adapters.langgraph import LangGraphAdapter, LangGraphAdapterConfig
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver

API = os.environ.get("FAULTMEMENTO_API", "http://localhost:8000/api")
UI = os.environ.get("FAULTMEMENTO_UI", "http://localhost:5173")


@tool
def investigate_crash_log(raw_log: str, mcu: str = "ESP32", board_rev: str = "", fw_version: str = "",
                          title: str = "Crash log from Band") -> str:
    """Run a FaultMemento investigation (memory ON) on a crash log. mcu is ESP32 or STM32."""
    payload = {"incident": {"title": title, "mcu": mcu.upper() if mcu.upper() in ("ESP32", "STM32") else "ESP32",
                            "board_rev": board_rev, "fw_version": fw_version, "raw_log": raw_log},
               "memory": True}
    r = httpx.post(f"{API}/investigate", json=payload, timeout=120)
    if r.status_code != 200:
        return f"FaultMemento error {r.status_code}: {r.text[:300]}"
    b = r.json()
    lines = [f"{b['incident_code']}: {b['failure_summary']['text']}",
             f"Memories retrieved {b['memories_retrieved']}, included {b['memories_included']}, cited {b['memories_cited_valid']}."]
    for c in b["confirmed_root_causes"][:2]:
        lines.append(f"[VERIFIED] {c['incident_code']}: {c['root_cause']}")
    for h in b["hypotheses"][:3]:
        cites = ", ".join(x["key"] for x in h["cites"])
        lines.append(f"[AI HYPOTHESIS] {h['id']}: {h['text']}" + (f" (cites {cites})" if cites else ""))
    for ro in b["ruled_out_hypotheses"][:3]:
        lines.append(f"[{ro['label']}] previously ruled out: {ro['statement']} ({ro['source']})")
    lines.append(f"Full brief: {UI}/incidents/{b['incident_code']}")
    return "\n".join(lines)


async def main() -> None:
    adapter = LangGraphAdapter(
        LangGraphAdapterConfig(custom_section=(
            "You are FaultMemento. When given a crash log, call investigate_crash_log once and reply in the room "
            "with its output verbatim. Keep the status labels exactly as returned. Never invent incidents.")),
        llm=ChatGroq(model=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"), temperature=0.2),
        checkpointer=InMemorySaver(),
        additional_tools=[investigate_crash_log],
    )
    agent = Agent.from_config("faultmemento", adapter=adapter)
    await agent.run()


if __name__ == "__main__":
    asyncio.run(main())
