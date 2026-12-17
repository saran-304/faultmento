# FaultMemento — Your team's hardware failure memory.

FaultMemento is a persistent **investigation-memory agent** for embedded teams (ESP32 / STM32). It keeps
whole investigation histories — failed attempts, ruled-out hypotheses, verified root causes, and engineer
corrections — in [Hindsight](https://hindsight.ai/oss/), and uses Groq to write a cited brief for each new failure.

* **Memory OFF vs Memory ON** on the same failure (same model, prompt and temperature).
* **Evidence enforcement**: the AI may cite only records that were actually recalled; invented citations and
  incidents are removed. Status labels come only from SQLite:
  `VERIFIED` (approved resolution + evidence) · `ENGINEER-REPORTED` · `AI HYPOTHESIS` (everything the LLM writes).
* **Learning loop**: Confirm / Correct any finding. Corrections are stored word for word, retained as their own
  Hindsight document (`INC-0001-feedback-01`), and recalled in later investigations.
* The 12 seeded incidents are **SYNTHETIC DEMO DATA** and are labelled that way everywhere.

```
backend/    FastAPI + SQLModel (SQLite) + hindsight-client + groq     → http://localhost:8000 (docs at /docs)
frontend/   React + Vite + TypeScript                                → http://localhost:5173
band_agent/ optional Band remote agent (isolated; see docs/BAND.md)
```

## Run on Windows (PowerShell)

```powershell
# Prerequisites: Python 3.11+, Node.js LTS, Git; Docker Desktop only if running Hindsight locally
python --version; node --version; npm --version; docker --version

# 1. Environment (repo root)
Copy-Item .env.example .env
notepad .env    # set GROQ_API_KEY; for Hindsight Cloud set HINDSIGHT_BASE_URL + HINDSIGHT_API_KEY from the dashboard

# 2. (Local Hindsight only) start the Hindsight container
docker run -d --name hindsight -p 8888:8888 -p 9999:9999 `
  -e HINDSIGHT_API_LLM_PROVIDER=groq -e HINDSIGHT_API_LLM_API_KEY=$env:GROQ_API_KEY `
  -v hindsight-data:/home/hindsight/.pg0 ghcr.io/vectorize-io/hindsight:latest

# 3. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 4. Frontend (new terminal)
cd frontend
npm install
npm run dev     # http://localhost:5173

# 5. Verify + seed
Invoke-RestMethod http://localhost:8000/api/health
Invoke-RestMethod http://localhost:8000/api/memory/status
Invoke-RestMethod -Method Post http://localhost:8000/api/memory/seed

# 6. Tests (from backend/)
pytest -q              # unit tests (Groq + Hindsight mocked)
pytest -q -m live      # live end-to-end runbook (needs GROQ_API_KEY + reachable Hindsight)
```

Notes
* In step 2, `$env:GROQ_API_KEY` is only set if you loaded it into the shell; otherwise paste the key into the
  command (never commit it). The env var for choosing Hindsight's own model is not verified — see the Hindsight docs.
* `.env` is read from the repo root, then `backend/.env`. `DATABASE_URL=sqlite:///./faultmemento.db` is relative to
  the folder uvicorn is started from (`backend/`).
* The backend creates the Hindsight bank (`HINDSIGHT_BANK_ID`) on startup **only if it does not exist**; it never
  deletes or recreates banks. For a clean demo, set a new bank id (e.g. `faultmemento-demo-1`) and a new
  `DATABASE_URL` file, then restart.
* Without `GROQ_API_KEY`, investigations return HTTP 502 `llm_not_configured` (no fabricated output).
  Without Hindsight, Memory ON returns 502 `memory_unavailable`.

## Demo runbook
1. Investigate → sample "ESP32 brownout during Wi-Fi connect" → **Memory OFF** → Analyse (all `AI HYPOTHESIS`, "0 memories used").
2. Memory → **Load synthetic history** (shows real created / retained / failed counts and time taken).
3. Investigate → same input → **Memory ON** → Analyse (INC-S001 / INC-S002, the verified power-delivery cause, ruled-out hypotheses).
4. On the INC-S001 root-cause finding click **Correct** and enter:
   *The power delivery issue was already fixed on this board revision. In this case, the bench supply current limit was the confirmed cause.*
   "Saved to memory" appears only if the retain succeeded.
5. Change the title to "Brownout during Wi-Fi TX on the bench" → Memory ON → the correction appears under
   "Engineer corrections & confirmations from memory" with source `INC-0001-feedback-01` (if Hindsight recalls it; if not, nothing is faked).

## API
`GET /api/health` · `POST/GET /api/incidents` · `GET /api/incidents/{id|code}` · `POST /api/incidents/{id}/steps` ·
`POST /api/incidents/{id}/resolve` · `POST /api/investigate` · `POST /api/suggestions/{id}/feedback` ·
`POST /api/memory/seed` · `GET /api/memory/status` · `GET /api/memory/recall?q=&mcu=` · `POST /api/memory/reflect` ·
`POST /api/memory/sync/retry`. Errors: `{detail: {error_code, message}}` with 400/404/409/502.
