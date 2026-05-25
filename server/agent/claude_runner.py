from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import socket
import tempfile
from pathlib import Path
from typing import AsyncIterator, Callable, Awaitable

# No aiohttp needed — we use asyncio's Unix-socket primitives directly.

from .config import settings

log = logging.getLogger(__name__)


# ─── Tiny Unix-socket "ask bridge" ───────────────────────────────────────
# Claude Code can call MCP tools or shell commands. The cheapest integration:
# we expose a one-shot CLI `agent-ask` (installed on PATH inside the work dir's
# bin shim) that POSTs the question to a local Unix socket. The runner listens
# on that socket, forwards to ChatRelay.ask(), waits for reply, returns it
# to the CLI, which prints it to stdout — Claude reads stdout as tool output.

class AskBridge:
    def __init__(
        self,
        job_id: str,
        on_ask: Callable[[str], Awaitable[str | None]],
    ) -> None:
        self.job_id = job_id
        self.on_ask = on_ask
        self.socket_path = Path(tempfile.gettempdir()) / f"agent-ask-{job_id}.sock"
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink()
        self._server = await asyncio.start_unix_server(self._handle, path=str(self.socket_path))
        os.chmod(self.socket_path, 0o600)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        with contextlib.suppress(FileNotFoundError):
            self.socket_path.unlink()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await reader.read(64 * 1024)
            req = json.loads(raw.decode() or "{}")
            question = (req.get("question") or "").strip()
            if not question:
                writer.write(b'{"error":"empty question"}\n')
                await writer.drain()
                return
            reply = await self.on_ask(question)
            payload = {"reply": reply} if reply is not None else {"error": "timeout"}
            writer.write((json.dumps(payload) + "\n").encode())
            await writer.drain()
        except Exception as e:  # noqa: BLE001
            log.exception("ask bridge error")
            writer.write((json.dumps({"error": str(e)}) + "\n").encode())
            await writer.drain()
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


# ─── The shim script that Claude actually invokes ────────────────────────
# We drop a tiny Python script into the work tree's .agent-bin/agent-ask and
# prepend that dir to PATH. The shim talks to the Unix socket via stdlib socket.

ASK_SHIM = r"""#!/usr/bin/env python3
"""+ '"""agent-ask: ask the human via Chat and print their reply."""' + r"""
import json, os, socket, sys

sock_path = os.environ.get("AGENT_ASK_SOCK")
if not sock_path:
    print("agent-ask: AGENT_ASK_SOCK not set", file=sys.stderr); sys.exit(2)

question = " ".join(sys.argv[1:]).strip()
if not question:
    question = sys.stdin.read().strip()
if not question:
    print("agent-ask: empty question", file=sys.stderr); sys.exit(2)

s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.connect(sock_path)
s.sendall(json.dumps({"question": question}).encode())
s.shutdown(socket.SHUT_WR)
buf = b""
while True:
    chunk = s.recv(65536)
    if not chunk: break
    buf += chunk
resp = json.loads(buf.decode() or "{}")
if "reply" in resp:
    print(resp["reply"])
    sys.exit(0)
print(f"agent-ask: {resp.get('error','no reply')}", file=sys.stderr)
sys.exit(1)
"""


# ─── ClaudeRunner ────────────────────────────────────────────────────────

class ClaudeRunner:
    def __init__(self, work_dir: Path, job_id: str, bridge: AskBridge) -> None:
        self.work_dir = work_dir
        self.job_id = job_id
        self.bridge = bridge

    def install_shim(self) -> Path:
        bin_dir = self.work_dir / ".agent-bin"
        bin_dir.mkdir(exist_ok=True)
        shim = bin_dir / "agent-ask"
        shim.write_text(ASK_SHIM)
        shim.chmod(0o755)
        return bin_dir

    async def run(self, prompt: str, system_prompt: str | None = None) -> AsyncIterator[dict]:
        """Spawn `claude -p`, yield streamed JSON events."""
        bin_dir = self.install_shim()
        env = os.environ.copy()
        env["CLAUDE_CODE_OAUTH_TOKEN"] = settings.claude_code_oauth_token
        env.pop("ANTHROPIC_API_KEY", None)  # CLI prefers OAuth when this is unset
        env["PATH"] = f"{bin_dir}:{env.get('PATH','')}"
        env["AGENT_ASK_SOCK"] = str(self.bridge.socket_path)

        cmd = [
            settings.claude_bin, "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
            # Allow file edits + the ask shim. Tighten as you wish.
            "--allowed-tools", "Edit,Write,Read,Glob,Grep,Bash(agent-ask:*),Bash(dotnet:*),Bash(npm:*),Bash(npx:*),Bash(ng:*),Bash(mise:*),Bash(git:*)",
            # Be explicit about cwd; CLAUDE.md in the repo will be picked up.
            "--add-dir", str(self.work_dir),
        ]
        if system_prompt:
            cmd += ["--append-system-prompt", system_prompt]

        log.info("spawning claude in %s", self.work_dir)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(self.work_dir),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert proc.stdout is not None

        async def drain_stderr() -> None:
            assert proc.stderr is not None
            async for line in proc.stderr:
                log.warning("claude stderr: %s", line.decode(errors="replace").rstrip())

        stderr_task = asyncio.create_task(drain_stderr())
        try:
            async for line in proc.stdout:
                s = line.decode(errors="replace").strip()
                if not s:
                    continue
                try:
                    yield json.loads(s)
                except json.JSONDecodeError:
                    log.debug("non-json line from claude: %s", s[:200])
            await proc.wait()
        finally:
            stderr_task.cancel()
            with contextlib.suppress(Exception):
                await stderr_task

        if proc.returncode != 0:
            raise RuntimeError(f"claude exited with code {proc.returncode}")
