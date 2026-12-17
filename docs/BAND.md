# Band usage — FaultMemento

## During development
**Not used in this build session.** The code in this repository was written by a single Claude Code agent
running in a cloud container, not inside Band Desktop, and no Band room was involved. If your team
coordinates the remaining hackathon work in Band Desktop, record it here honestly:

| Date | Room | Agents | What they did |
|------|------|--------|---------------|
| _fill in_ | | | |

## In-product agent (`band_agent/`)
Status: **not completed (written, not run).**

- `band_agent/agent.py` is written against the inspected source of `band-sdk` 9.3.1:
  `band.Agent.from_config("faultmemento", adapter=...)`, `await agent.run()`,
  `band.adapters.langgraph.LangGraphAdapter(LangGraphAdapterConfig(custom_section=...), llm=..., checkpointer=..., additional_tools=[...])`.
- It exposes one LangChain tool, `investigate_crash_log`, which calls `POST /api/investigate` (memory ON)
  and returns a short brief with backend-assigned labels plus a link to the web UI.
- Blockers: no Band agent ID / API key in this environment, so it could not connect; Groq through
  `langchain-groq`'s `ChatGroq` on Band is unverified (the quickstart uses OpenAI).
- The core app does not import `band_agent/` and its tests pass without it installed.
