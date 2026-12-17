# PROGRESS — FaultMemento

Build date: 2026-12-17. Environment: Linux cloud container, Python 3.13, Node 22, **no Docker daemon,
no GROQ_API_KEY, no Hindsight credentials, no Band account.** So nothing here was tested against real services.

## Phase status
| Phase | Status |
|---|---|
| 1 Foundation | ✅ backend `/api/health` on :8000, Vite app on :5173, `.env.example`, `.gitignore` |
| 2 Investigation | ✅ parser + tests; Groq service with Pydantic validation, repair retry, fallback model, 502 on failure; OFF in UI |
| 3 Hindsight | ✅ adapter (signatures checked against installed SDK), evidence service, ON + Compare — **mock-tested only** |
| 4 Learning loop | ✅ Confirm/Correct persisted + retained; later recall returns correction — **mock-tested only** |
| 5 Demo quality | ✅ 12 synthetic incidents (7 verified / 5 engineer-reported), idempotent seed, Incidents/Detail/Memory/Compare, error states, banner |
| 6 Verification | ⚠️ unit tests + build + UI smoke test done; live runbook **not run** (no credentials) |

## Tests
* `pytest -q` (backend): **37 passed** — Groq and Hindsight mocked (fakes in `tests/conftest.py`).
* `pytest -q -m live`: **1 skipped** (GROQ_API_KEY not configured).
* `npm run build`: passes, no TypeScript errors.
* UI smoke test (Playwright) against the real backend wired to the *test fakes* in a scratch harness (not committed):
  OFF → seed → ON → Correct ("Saved to memory") → Incidents → Detail → Compare; no console errors.
* Backend started with default `.env` and no services: health reports `hindsight: unavailable`, `groq: not_configured`;
  investigate returns 502 — verified.
* Seeding time: 0.35 s with the fake Hindsight (44 events). **Real Hindsight time not measured** — synchronous
  retain does LLM fact extraction per event, so measure before the demo; if slow, pre-seed and say so on stage.

## Integration facts (§3) vs installed packages
| Item | Result |
|---|---|
| `hindsight-client` version | 1.3.2 ✅ |
| `Hindsight(base_url, api_key, timeout, user_agent, max_attempts)` | ✅ (default timeout 300, we pass HINDSIGHT_TIMEOUT_SECONDS) |
| `create_bank(bank_id, name, mission, disposition_skepticism/literalism/empathy, disposition, reflect_mission, …)` | ⚠️ differs: is **create-or-update**; also accepts individual disposition ints. We call it only after `banks.list_banks(q=)` shows the bank is absent |
| `update_bank_config(reflect_mission=…, disposition_*=…)` | ✅ exists (not used) |
| `retain(..., tags, update_mode, entities, retain_async, …)` | ✅ tags **supported** → we send `mcu:*`, `rev:*`, `status:*`, `synthetic` |
| `recall(..., tags, tags_match, budget='mid' default)` | ✅ we scope with `tags=[mcu:x], tags_match="any"` **and** post-filter `metadata.mcu` |
| Recall result fields | ✅ id, text, type, context, metadata, tags, document_id, … (+ entities, scores, attachments) |
| `reflect` → `text`, `based_on.memories[]` | ✅ `based_on` is an object with `memories`, `mental_models`, `directives` |
| `get_version()` → `api_version`, `features` | ✅ |
| `list_memories` → `total` | ✅ exists; we show `BankListItem.fact_count` from `list_banks` instead (Hindsight-reported) |
| Sync wrappers | ⚠️ run on the calling thread's event loop — unsafe in FastAPI's thread pool; adapter runs async methods on one dedicated loop thread |
| `groq` SDK | 1.7.0 ✅ `Groq(api_key, timeout).chat.completions.create(model, messages, temperature, response_format)` |
| `band-sdk` | 9.3.1 is latest (prompt said 9.3.0). `Agent.from_config`, `LangGraphAdapter(config, llm=, checkpointer=, additional_tools=)` ✅ from source |
| Hindsight Docker model env var | ❓ not verified |

## Design notes
* Memory OFF and ON share one prompt template (`prompt_version=v1`, temperature 0.2); OFF fills the slot with
  `HISTORICAL MEMORY: none provided (memory OFF).`
* Recall results are mapped to SQLite incidents by `metadata.incident_code`, else by `document_id` prefix.
  Unmapped results go to `memory_only_facts` and are never shown as incidents. The current incident's own documents
  are excluded. At most 5 incidents (relevance order) are passed to the LLM.
* `similar_incidents`: model-mentioned retrieved incidents first, then any other retrieved ones marked
  "Retrieved from memory; not discussed by the model."
* `memories_cited_valid` = included recalled memories whose document_id or incident code was cited after validation.
* An LLM "previously ruled out" claim without a valid citation is dropped.
* Feedback returns 201 with `retention_status`; the UI says "Saved to memory" only when it is `retained`.

## Open issues / risks
1. No live test of Groq or Hindsight — run `pytest -q -m live` with real `.env` first.
2. Observations (consolidated) usually have no document_id/metadata → appear as memory-only facts.
3. Whether the correction is recalled in step 5 depends on real Hindsight ranking; unverified.
4. Band: not used in development; in-product agent not run.
