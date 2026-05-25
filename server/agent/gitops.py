from __future__ import annotations

import asyncio
import logging
import re
import shutil
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)


class GitOps:
    def __init__(self, work_repo: Path) -> None:
        self.repo = work_repo

    @classmethod
    async def prepare_worktree(cls, source_repo: Path, ticket: str, job_id: str,
                                suffix: str | None = None) -> "GitOps":
        """Create a fresh clone in WORK_ROOT/<ticket>-<job8>[-<suffix>] with a new branch."""
        work_root = Path(settings.work_root)
        work_root.mkdir(parents=True, exist_ok=True)
        name = f"{ticket}-{job_id[:8]}"
        if suffix:
            name += f"-{suffix}"
        dst = work_root / name
        if dst.exists():
            shutil.rmtree(dst)

        # Local clone is fast and isolates state
        await _run(["git", "clone", "--no-hardlinks", str(source_repo), str(dst)])

        # Make sure origin matches the source's origin (so gh pr create finds the right remote)
        origin_url = (await _run(["git", "-C", str(source_repo), "remote", "get-url", "origin"])).strip()
        await _run(["git", "-C", str(dst), "remote", "set-url", "origin", origin_url])
        await _run(["git", "-C", str(dst), "fetch", "origin", settings.github_default_base])
        await _run(["git", "-C", str(dst), "checkout", "-B", _branch_name(ticket), f"origin/{settings.github_default_base}"])
        return cls(dst)

    async def current_branch(self) -> str:
        return (await _run(["git", "-C", str(self.repo), "rev-parse", "--abbrev-ref", "HEAD"])).strip()

    async def has_changes(self) -> bool:
        out = await _run(["git", "-C", str(self.repo), "status", "--porcelain"])
        return bool(out.strip())

    async def commit_all(self, message: str) -> None:
        await _run(["git", "-C", str(self.repo), "add", "-A"])
        await _run(["git", "-C", str(self.repo), "commit", "-m", message])

    async def push(self) -> str:
        branch = (await _run(["git", "-C", str(self.repo), "rev-parse", "--abbrev-ref", "HEAD"])).strip()
        await _run(["git", "-C", str(self.repo), "push", "-u", "origin", branch])
        return branch

    async def create_pr(self, title: str, body: str) -> str:
        out = await _run([
            "gh", "pr", "create",
            "--title", title,
            "--body", body,
            "--base", settings.github_default_base,
            "--head", (await _run(["git", "-C", str(self.repo), "rev-parse", "--abbrev-ref", "HEAD"])).strip(),
        ], cwd=str(self.repo))
        # gh prints the PR URL as the last line
        for line in reversed(out.strip().splitlines()):
            line = line.strip()
            if line.startswith("https://"):
                return line
        return out.strip()


def _branch_name(ticket: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9.-]+", "-", ticket).strip("-").lower()
    return f"agent/{safe}"


async def _run(cmd: list[str], cwd: str | None = None) -> str:
    log.debug("run: %s (cwd=%s)", " ".join(cmd), cwd)
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\nstderr: {err.decode(errors='replace')}"
        )
    return out.decode(errors="replace")
