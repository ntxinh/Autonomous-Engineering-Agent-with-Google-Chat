# Autonomous Engineering Agent

Agent tự động: nhận `/start ABC-123 [backend|frontend|both]` trong Google Chat → fetch Jira → chạy Claude Code (với Superpowers skills) trên 1 hoặc cả 2 repo → push branch → mở PR → notify Chat. Khi cần hỏi clarification thì pause, đợi reply trong Chat rồi tiếp tục.

## Slash command

```
/start ABC-123                # auto-detect repo từ labels/components/heuristics
/start ABC-123 backend        # chỉ chạy backend
/start ABC-123 frontend       # chỉ chạy frontend
/start ABC-123 both           # chạy cả 2 (backend trước, frontend sau)
```

Khi `both`, backend chạy trước; frontend job nhận link PR backend trong prompt để tham chiếu API mới.

## Kiến trúc

```
Google Chat
   │  /start ABC-123 [target]
   ▼
Apps Script (webhook + relay)
   │  POST https://agent.your-domain.com/jobs
   ▼
Cloudflare Tunnel → FastAPI server (Fedora 43, systemd)
   │
   ├── JiraClient    → fetch issue + ảnh attachments
   ├── RepoRouter    → resolve targets từ explicit arg hoặc auto-detect
   ├── ClaudeRunner  → `claude -p` với OAuth token + Superpowers plugin,
   │                   stream output, mỗi repo 1 sub-job tuần tự
   ├── AskBridge     → khi runner gọi `agent-ask`, server gọi Apps Script
   │                   để post câu hỏi và poll reply
   └── GitOps        → branch, commit, push, gh pr create (1 PR/repo)
```

## Lý do design

- **Apps Script làm relay 2 chiều** thay vì webhook 1 chiều: Google Chat không cho server tùy ý push message vào space mà không có Service Account đầy đủ; Apps Script bot vừa nhận slash command vừa post lại được, đơn giản hơn nhiều.
- **Polling reply chứ không websocket**: Apps Script không hỗ trợ websocket; HTTP poll 2s/lần là đủ.
- **Một sub-job một process**: mỗi sub-job spawn `claude -p` riêng với working dir là repo clone riêng. Khi target = both, backend xong rồi mới chạy frontend, share Chat thread + jobId nhưng branch/PR tách biệt.
- **Superpowers cài headless** qua git clone + symlink vào `~agent/.claude/plugins/`, không qua interactive `/plugin install`.
- **Không dùng MCP server cho Chat**: overkill cho 2 chiều ask/reply. Một custom tool `agent-ask` exposed qua `--allowed-tools` đơn giản hơn.

## Files trong repo này

```
apps-script/         Code.gs, appsscript.json
server/              FastAPI app, install-superpowers.sh, requirements
systemd/             agent.service, env file template, cloudflared snippet
docs/                step-by-step setup, troubleshooting
```

Đọc theo thứ tự:

1. `docs/01-prerequisites.md` — token cần lấy
2. `docs/02-apps-script.md` — deploy bot Chat
3. `docs/03-server.md` — FastAPI + systemd + cài Superpowers trên Fedora
4. `docs/04-cloudflared.md` — expose qua tunnel
5. `docs/05-claude-code-integration.md` — wiring runner + ask bridge
6. `docs/06-test-end-to-end.md` — chạy thử ticket đầu tiên
7. `docs/07-troubleshooting.md`
8. `docs/08-superpowers.md` — cài & tùy chỉnh Superpowers
