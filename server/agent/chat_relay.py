from __future__ import annotations

import asyncio
import logging

import httpx

from .config import settings

log = logging.getLogger(__name__)


class ChatRelay:
    """Async client talking to the Apps Script web app."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=30.0)
        self._url = settings.apps_script_relay_url
        self._params = {"secret": settings.agent_shared_secret}

    async def post(self, space: str, thread: str, text: str) -> None:
        await self._call({"action": "post", "space": space, "thread": thread, "text": text})

    async def ask(self, job_id: str, space: str, thread: str, question: str) -> None:
        await self._call({
            "action": "ask",
            "jobId": job_id,
            "space": space,
            "thread": thread,
            "question": question,
        })

    async def poll_reply(self, job_id: str) -> str | None:
        data = await self._call({"action": "pollReply", "jobId": job_id})
        if data.get("hasReply"):
            return data.get("reply")
        return None

    async def finish(self, job_id: str, space: str, thread: str,
                     status: str, pr_url: str | None, summary: str | None) -> None:
        await self._call({
            "action": "finish",
            "jobId": job_id,
            "space": space,
            "thread": thread,
            "status": status,
            "prUrl": pr_url,
            "summary": summary,
        })

    async def wait_for_reply(self, job_id: str) -> str | None:
        """Block until a reply arrives or timeout."""
        deadline = asyncio.get_event_loop().time() + settings.ask_timeout_seconds
        while asyncio.get_event_loop().time() < deadline:
            reply = await self.poll_reply(job_id)
            if reply:
                return reply
            await asyncio.sleep(settings.ask_poll_interval)
        return None

    async def _call(self, body: dict) -> dict:
        r = await self._client.post(self._url, params=self._params, json=body)
        # Apps Script web apps sometimes return text/html on auth errors
        ctype = r.headers.get("content-type", "")
        if "application/json" not in ctype:
            log.warning("Apps Script returned non-JSON (status=%s): %s", r.status_code, r.text[:200])
            return {}
        return r.json()
