# FaultMemento Band agent (optional)

Status: **written, not run** — this build environment had no Band account/credentials. See `../docs/BAND.md`.

```powershell
cd band_agent
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item agent_config.yaml.example agent_config.yaml   # paste agent_id + api_key
$env:GROQ_API_KEY = "<your key>"
python agent.py          # backend must be running on :8000
```
Then add the agent to a Band room and @mention it with a crash log.
