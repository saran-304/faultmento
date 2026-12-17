"""Hindsight adapter. The ONLY module that imports hindsight_client.

Verified against hindsight-client 1.3.2 (installed package):
- Hindsight(base_url, api_key=None, timeout=300.0, user_agent=None, max_attempts=3)
- acreate_bank(bank_id, name, mission, disposition_skepticism, disposition_literalism,
  disposition_empathy, ..., reflect_mission) -- NOTE: this is create-OR-UPDATE, so we only
  call it after list_banks shows the bank does not exist.
- aretain(bank_id, content, timestamp, context, document_id, metadata, ..., tags, update_mode, retain_async)
- arecall(bank_id, query, types, max_tokens, budget, ..., tags, tags_match)
- areflect(bank_id, query, budget, context, max_tokens, ...)
- aget_version() -> VersionResponse(api_version, features)
- client.banks.list_banks(q=...) -> BankListResponse(banks=[BankListItem(bank_id, fact_count, ...)])

The sync wrappers in hindsight_client run coroutines on the *calling thread's* event loop,
which is unsafe from FastAPI's thread pool. We therefore run the async methods on one
dedicated background event loop.
"""
from __future__ import annotations

import asyncio
import threading
from datetime import datetime
from typing import Any, Optional

from hindsight_client import Hindsight

from ..config import Settings

BANK_MISSION = (
    "Help embedded hardware engineers investigate failures using only cited, verified "
    "investigation history. Distinguish verified causes from engineer reports and from hypotheses."
)


class HindsightError(Exception):
    pass


def _redact(msg: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            msg = msg.replace(s, "***")
    return msg[:500]


class HindsightService:
    def __init__(self, settings: Settings):
        self.base_url = settings.hindsight_base_url.strip()
        self._api_key = settings.hindsight_api_key.strip() or None
        self.bank_id = settings.hindsight_bank_id
        self.timeout = settings.hindsight_timeout_seconds
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._client: Optional[Hindsight] = None
        self._lock = threading.Lock()
        self._bank_ready = False

    # ------------------------------------------------------------------ plumbing
    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def _ensure_loop(self) -> None:
        with self._lock:
            if self._loop is not None:
                return
            loop = asyncio.new_event_loop()
            t = threading.Thread(target=loop.run_forever, name="hindsight-loop", daemon=True)
            t.start()
            self._loop = loop

            async def _make():
                return Hindsight(base_url=self.base_url, api_key=self._api_key, timeout=self.timeout, max_attempts=2)

            self._client = asyncio.run_coroutine_threadsafe(_make(), loop).result(10)

    def _run(self, make_coro, timeout: Optional[float] = None):
        if not self.configured:
            raise HindsightError("Hindsight is not configured (HINDSIGHT_BASE_URL is empty).")
        self._ensure_loop()
        fut = asyncio.run_coroutine_threadsafe(make_coro(self._client), self._loop)
        try:
            return fut.result(timeout or (self.timeout * 2 + 5))
        except HindsightError:
            raise
        except Exception as e:  # noqa: BLE001
            fut.cancel()
            raise HindsightError(_redact(f"{type(e).__name__}: {e}", [self._api_key or ""])) from None

    # ------------------------------------------------------------------ API
    def ping(self) -> dict:
        v = self._run(lambda c: c.aget_version(), timeout=10)
        return {"ok": True, "api_version": getattr(v, "api_version", None)}

    def bank_info(self) -> dict:
        resp = self._run(lambda c: c.banks.list_banks(q=self.bank_id, _request_timeout=self.timeout))
        for b in resp.banks or []:
            if b.bank_id == self.bank_id:
                return {"exists": True, "fact_count": b.fact_count, "name": b.name}
        return {"exists": False, "fact_count": None, "name": None}

    def ensure_bank(self) -> bool:
        """Create the bank only if it does not exist. Never deletes or recreates. Returns True if created."""
        if self._bank_ready:
            return False
        info = self.bank_info()
        created = False
        if not info["exists"]:
            self._run(
                lambda c: c.acreate_bank(
                    bank_id=self.bank_id,
                    name="FaultMemento lab memory",
                    mission=BANK_MISSION,
                    reflect_mission=BANK_MISSION,
                    disposition_skepticism=5,
                    disposition_literalism=4,
                    disposition_empathy=2,
                )
            )
            created = True
        self._bank_ready = True
        return created

    def retain(
        self,
        *,
        document_id: str,
        content: str,
        context: str,
        metadata: dict[str, str],
        tags: list[str],
        timestamp: Optional[datetime] = None,
    ) -> dict:
        self.ensure_bank()
        meta = {k: str(v) for k, v in metadata.items() if v is not None}
        resp = self._run(
            lambda c: c.aretain(
                bank_id=self.bank_id,
                content=content,
                timestamp=timestamp,
                context=context,
                document_id=document_id,
                metadata=meta,
                tags=tags,
                retain_async=False,
            )
        )
        if not getattr(resp, "success", False):
            raise HindsightError("Hindsight retain returned success=false")
        return {"success": True, "items_count": getattr(resp, "items_count", None)}

    def recall(self, query: str, *, max_tokens: int = 2048, budget: str = "mid", mcu: Optional[str] = None) -> list[dict]:
        """Recall. When mcu is given, scope by the mcu:<x> tag (tags_match="any"); callers still
        post-filter on metadata.mcu."""
        self.ensure_bank()
        tag_kwargs = {"tags": [f"mcu:{mcu.lower()}"], "tags_match": "any"} if mcu else {}
        resp = self._run(
            lambda c: c.arecall(
                bank_id=self.bank_id,
                query=query,
                types=["world", "experience", "observation"],
                max_tokens=max_tokens,
                budget=budget,
                **tag_kwargs,
            )
        )
        return [_norm_result(r) for r in (resp.results or [])]

    def reflect(self, query: str, budget: str = "low") -> dict:
        self.ensure_bank()
        resp = self._run(lambda c: c.areflect(bank_id=self.bank_id, query=query, budget=budget))
        based = []
        bo = getattr(resp, "based_on", None)
        for f in (getattr(bo, "memories", None) or []) if bo else []:
            based.append(_norm_result(f))
        return {"text": resp.text or "", "based_on": based}


def _iso(v: Any) -> Optional[str]:
    if v is None:
        return None
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def _norm_result(r: Any) -> dict:
    return {
        "id": str(getattr(r, "id", "") or ""),
        "text": getattr(r, "text", "") or "",
        "type": getattr(r, "type", None),
        "context": getattr(r, "context", None),
        "metadata": dict(getattr(r, "metadata", None) or {}),
        "tags": list(getattr(r, "tags", None) or []),
        "document_id": getattr(r, "document_id", None),
        "occurred_start": _iso(getattr(r, "occurred_start", None)),
        "mentioned_at": _iso(getattr(r, "mentioned_at", None)),
    }
