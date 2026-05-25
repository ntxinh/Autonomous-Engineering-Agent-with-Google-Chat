from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from .chat_relay import ChatRelay
from .claude_runner import AskBridge, ClaudeRunner
from .config import settings
from .gitops import GitOps
from .jira import JiraClient, JiraIssue
from .router import RepoRouter, RepoTarget, Target

log = logging.getLogger(__name__)


SYSTEM_PROMPT = """\
You are an autonomous engineering agent working inside a real repository.

SUPERPOWERS
The Superpowers plugin is installed. Its `using-superpowers` skill auto-triggers
at session start; follow it. In particular, for any non-trivial change:
  1. Use the `brainstorming` skill to surface ambiguity BEFORE writing code.
     If brainstorming surfaces an open product question, ask the human via
     `agent-ask "..."` (see below) rather than guessing.
  2. Use `writing-plans` to draft a short implementation plan.
  3. Use `test-driven-development` for the actual implementation.
  4. Use `verification-before-completion` before declaring done.

ASKING THE HUMAN
When you genuinely don't know a product decision (UX, business rule, naming
for a public endpoint, breaking-change scope, etc.), STOP and ask by running:
    agent-ask "your question here"
The command blocks until they reply in Chat, then prints their answer to stdout.
Do NOT ask the human for things you can determine yourself by reading code,
tests, docs, or running build/test commands.

GROUND RULES
- The repo's CLAUDE.md is your source of truth for conventions, build, and test commands.
- Use `mise` to run dotnet/node/ng commands (mise.toml is in the repo).
- For the BACKEND repo, the OpenAPI spec is the authoritative API contract.
- Make small, reviewable commits. Run the project's tests before finishing.
- When done, output a one-paragraph PR description on the last line, prefixed
  with `PR_BODY: `.
"""


@dataclass
class SubResult:
    repo: str
    branch: str | None
    pr_url: str | None
    error: str | None


class Orchestrator:
    def __init__(self) -> None:
        self.jira = JiraClient()
        self.relay = ChatRelay()
        self.router = RepoRouter()

    async def run_job(
        self,
        job_id: str,
        ticket: str,
        space: str,
        thread: str,
        requested_by: str,
        target: Target = "auto",
    ) -> None:
        try:
            await self.relay.post(space, thread, f"📥 Fetching *{ticket}* from Jira…")
            attachments_dir = Path(settings.work_root) / f"_attachments-{job_id[:8]}"
            issue = self.jira.fetch(ticket, attachments_dir)

            targets = self.router.resolve(issue, target=target)
            target_label = "+".join(t.name for t in targets)
            await self.relay.post(
                space, thread,
                f"🗂️  Targets: `{target_label}` "
                f"(requested={target}, labels={','.join(issue.labels) or '—'})",
            )

            results: list[SubResult] = []
            # Sequential: backend first when both, so FE can consume new API.
            targets.sort(key=lambda t: 0 if t.name == "backend" else 1)
            for tgt in targets:
                await self.relay.post(space, thread, f"▶️  Starting work in *{tgt.name}*…")
                res = await self._run_one_repo(
                    job_id=job_id, ticket=ticket, space=space, thread=thread,
                    issue=issue, attachments_dir=attachments_dir, tgt=tgt,
                    cross_repo=len(targets) > 1, prior_results=results,
                )
                results.append(res)

            await self._finalize(job_id, space, thread, requested_by, results)
        except Exception as e:  # noqa: BLE001
            log.exception("job %s failed", job_id)
            await self.relay.finish(job_id, space, thread, "failed", None, f"Error: {e}")

    async def _run_one_repo(
        self, *, job_id: str, ticket: str, space: str, thread: str,
        issue: JiraIssue, attachments_dir: Path, tgt: RepoTarget,
        cross_repo: bool, prior_results: list[SubResult],
    ) -> SubResult:
        try:
            git = await GitOps.prepare_worktree(tgt.path, ticket, job_id, suffix=tgt.name)
            await self.relay.post(
                space, thread,
                f"🌿 `{tgt.name}`: branch `{await git.current_branch()}` from `{settings.github_default_base}`",
            )

            bridge = AskBridge(
                job_id=job_id,
                on_ask=lambda q: self._ask(job_id, space, thread, q, prefix=f"[{tgt.name}] "),
            )
            await bridge.start()
            try:
                runner = ClaudeRunner(git.repo, job_id, bridge)
                prompt = self._build_prompt(
                    issue, attachments_dir, tgt=tgt,
                    cross_repo=cross_repo, prior=prior_results,
                )
                last_assistant_text = ""
                async for event in runner.run(prompt, system_prompt=SYSTEM_PROMPT):
                    if event.get("type") == "assistant":
                        for block in event.get("message", {}).get("content", []):
                            if block.get("type") == "text":
                                last_assistant_text = block.get("text", "")
            finally:
                await bridge.stop()

            if not await git.has_changes():
                return SubResult(repo=tgt.name, branch=None, pr_url=None,
                                 error="no changes produced")

            commit_msg = f"{ticket}: {issue.summary}".strip()
            await git.commit_all(commit_msg)
            branch = await git.push()
            pr_body = _extract_pr_body(last_assistant_text) or \
                      f"Automated PR for {ticket} ({tgt.name}).\n\n{issue.summary}"
            pr_url = await git.create_pr(title=commit_msg, body=pr_body)
            return SubResult(repo=tgt.name, branch=branch, pr_url=pr_url, error=None)
        except Exception as e:  # noqa: BLE001
            log.exception("sub-job %s/%s failed", job_id, tgt.name)
            return SubResult(repo=tgt.name, branch=None, pr_url=None, error=str(e))

    async def _finalize(self, job_id: str, space: str, thread: str,
                        requested_by: str, results: list[SubResult]) -> None:
        ok = [r for r in results if r.pr_url]
        bad = [r for r in results if not r.pr_url]
        lines = []
        for r in results:
            if r.pr_url:
                lines.append(f"• `{r.repo}` → {r.pr_url}")
            else:
                lines.append(f"• `{r.repo}` ❌ {r.error}")
        summary = "\n".join(lines) + f"\n\nRequested by {requested_by}."
        if ok and not bad:
            status = "success"
            pr_url = ok[0].pr_url  # first one for the headline
        elif ok and bad:
            status = "partial"
            pr_url = ok[0].pr_url
        else:
            status = "failed"
            pr_url = None
        await self.relay.finish(job_id, space, thread, status, pr_url, summary)

    async def _ask(self, job_id: str, space: str, thread: str, question: str,
                   prefix: str = "") -> str | None:
        await self.relay.ask(job_id, space, thread, prefix + question)
        return await self.relay.wait_for_reply(job_id)

    def _build_prompt(self, issue: JiraIssue, attachments_dir: Path,
                      *, tgt: RepoTarget, cross_repo: bool,
                      prior: list[SubResult]) -> str:
        att_lines = []
        for a in issue.attachments:
            tag = "image" if a.mime.startswith("image/") else "file"
            att_lines.append(f"- {tag}: {a.local_path} ({a.mime})")
        att_block = "\n".join(att_lines) or "(none)"

        scope = (
            f"You are working in the **{tgt.name}** repo.\n"
        )
        if cross_repo:
            scope += (
                "This ticket spans multiple repos. Stay strictly within this repo; "
                "another sub-job handles the other side.\n"
            )
            if tgt.name == "frontend" and prior:
                be = next((p for p in prior if p.repo == "backend"), None)
                if be and be.pr_url:
                    scope += (
                        f"The backend changes for this ticket are in: {be.pr_url}\n"
                        "If you need the latest OpenAPI shape, check that PR's diff "
                        "or regenerate from the backend's CLAUDE.md instructions.\n"
                    )

        return f"""\
Implement Jira ticket {issue.key} — scope for this run: **{tgt.name}**.

{scope}

# Title
{issue.summary}

# Description (extracted from Jira ADF — may be lossy)
{issue.description_text or '(no description provided)'}

# Attachments (downloaded locally; read images with the Read tool)
{att_block}

# Your task
1. Trigger the `using-superpowers` skill (it should auto-trigger). For non-trivial
   work, use `brainstorming` → `writing-plans` → `test-driven-development` →
   `verification-before-completion`.
2. Read CLAUDE.md in the repo root for conventions and build/test commands.
3. If anything is genuinely ambiguous, call `agent-ask "..."` to ask the requester.
4. Implement end-to-end within this repo only. Update or add tests. Run build and tests.
5. When everything passes, write a final message ending with:
   PR_BODY: <one paragraph PR description summarizing the change>
"""


def _extract_pr_body(text: str) -> str | None:
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("PR_BODY:"):
            return line[len("PR_BODY:"):].strip()
    return None


def new_job_id() -> str:
    return str(uuid.uuid4())
