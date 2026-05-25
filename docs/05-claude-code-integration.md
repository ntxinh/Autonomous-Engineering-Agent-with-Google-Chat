# 05 — Claude Code integration

## 5.1 OAuth token thay vì API key

Server set `CLAUDE_CODE_OAUTH_TOKEN` cho mỗi job và **xoá** `ANTHROPIC_API_KEY`:

```python
env["CLAUDE_CODE_OAUTH_TOKEN"] = settings.claude_code_oauth_token
env.pop("ANTHROPIC_API_KEY", None)
```

Lý do xoá: nếu cả 2 env tồn tại CLI có thể prefer key sai. Token OAuth ràng buộc với tài khoản đã `claude setup-token`, không cần thêm gì.

## 5.2 Stream + allowed tools

`claude -p` được chạy với:

```
--output-format stream-json
--verbose
--allowed-tools Edit,Write,Read,Glob,Grep,Bash(agent-ask:*),Bash(dotnet:*),Bash(npm:*),Bash(npx:*),Bash(ng:*),Bash(mise:*),Bash(git:*)
--add-dir <work-dir>
--append-system-prompt <SYSTEM_PROMPT>
```

`stream-json` cho phép forward live updates vào Chat nếu muốn (hiện chỉ log).

Pattern `Bash(<cmd>:*)` whitelist từng binary để không phải bật permission prompt khi shell ra. Mở rộng tuỳ repo (vd thêm `Bash(jest:*)`, `Bash(dotnet test:*)`).

## 5.3 `agent-ask` — kênh hỏi-đáp

Là 1 shim Python ngắn được drop vào `<work-dir>/.agent-bin/agent-ask` và prepend vào `$PATH` của process Claude. Khi Claude shell `agent-ask "..."`:

1. Shim connect tới Unix socket `/tmp/agent-ask-<jobId>.sock`.
2. Server `AskBridge` nhận, gọi `ChatRelay.ask()` → Apps Script post câu hỏi vào thread.
3. `ChatRelay.wait_for_reply()` poll mỗi 2s tới khi có reply hoặc timeout 30 phút.
4. Reply trả về shim, shim print ra stdout → Claude đọc như tool output → quyết định bước tiếp.

Trong system prompt mình bảo Claude:
> When you genuinely don't know a product decision … STOP and ask by running `agent-ask "..."`.

Bạn có thể tinh chỉnh threshold "khi nào hỏi" bằng cách edit `SYSTEM_PROMPT` trong `orchestrator.py`.

## 5.4 Superpowers

[obra/superpowers](https://github.com/obra/superpowers) là plugin Claude Code chứa skills (TDD, brainstorming, planning, subagent-driven dev, verification). Mình cài headless qua `install-superpowers.sh` (xem doc 08).

Khi đã cài, skill `using-superpowers` auto-trigger ở đầu session. `SYSTEM_PROMPT` của orchestrator nhấn mạnh workflow:

> `brainstorming` → `writing-plans` → `test-driven-development` → `verification-before-completion`

và quy định rõ: brainstorming surface ambiguity → nếu là **product decision**, gọi `agent-ask`; nếu **technical**, Claude tự giải quyết.

Per-repo `CLAUDE.md` của bạn vẫn override skill (user instructions ưu tiên). Ví dụ một section nên thêm vào `CLAUDE.md` của 2 repo:

```markdown
## Conventions for the agent
- Use `mise run build` and `mise run test` before claiming done.
- BACKEND: regenerate clients from /openapi/v1.json if controller signatures change.
- FRONTEND: run `ng lint --fix` and `ng build --configuration=development`.
- Commit hygiene: one logical change per commit, conventional commit prefixes.
- Read attached Jira images with the Read tool — paths are listed in the prompt.
```

## 5.5 OpenAPI cho backend

`CLAUDE.md` của backend nên có:

```markdown
## API contract
- The OpenAPI spec is generated at build time to `artifacts/openapi/v1.json`.
- Before changing any controller signature, read this file (or run
  `mise run openapi:dump`) and check if frontend consumers would break.
- When adding a new endpoint, add an integration test that exercises it via the
  generated client in `tests/Api.IntegrationTests`.
```

Vì system prompt đã chỉ Claude đọc CLAUDE.md trước, hắn sẽ tự tìm spec.

## 5.6 Tuỳ chọn: forward live updates vào Chat

Trong `orchestrator.run_job`, sau khi yield event từ runner, bạn có thể:

```python
if et == "assistant":
    snippet = block.get("text", "")[:300]
    if snippet.strip():
        await self.relay.post(space, thread, f"💬 {snippet}")
```

Nhược: Chat ngập message. Khuyến nghị chỉ post khi event là `tool_use` cho `Edit`/`Write` (cho thấy file đang được sửa) hoặc khi gặp lỗi build.
