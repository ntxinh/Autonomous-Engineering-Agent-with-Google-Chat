# 01 — Prerequisites

Lấy hết các token/credential này trước khi bắt đầu. Cất vào password manager.

## 1. Claude Code OAuth token

Trên máy đã login `claude` CLI:

```bash
claude setup-token
```

Output là một token dài bắt đầu bằng `sk-ant-oat...`. Copy ra. Đây là **`CLAUDE_CODE_OAUTH_TOKEN`** — runner sẽ set env này thay vì `ANTHROPIC_API_KEY`.

Verify:
```bash
CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat... claude -p "say hi" --output-format json
```

## 2. Jira

- `JIRA_BASE_URL`: ví dụ `https://yourcompany.atlassian.net`
- `JIRA_EMAIL`: email account
- `JIRA_API_TOKEN`: tạo ở https://id.atlassian.com/manage-profile/security/api-tokens

Test:
```bash
curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" \
  "$JIRA_BASE_URL/rest/api/3/issue/ABC-123?fields=summary,description,attachment"
```

## 3. GitHub

Cài `gh` CLI và login một lần với scope `repo`:

```bash
sudo dnf install gh
gh auth login -s repo,workflow
```

Token được lưu vào keyring; agent sẽ dùng `gh` trực tiếp, không cần env riêng.

Clone sẵn 2 repo về một parent dir cố định, ví dụ:
```
/srv/agent/repos/
  backend/     (ASP.NET Core 8)
  frontend/    (Angular 14)
```

## 4. Google Workspace

- Một Google Workspace account (Apps Script bot cần Workspace, không chạy được trên @gmail.com cá nhân nếu muốn Chat app).
- Một Chat space để bot sống trong đó (vd `#eng-agent`).
- Quyền tạo Apps Script project ở https://script.google.com.

## 5. Cloudflare Tunnel

Bạn đã có. Cần biết:
- Domain con sẽ dùng, ví dụ `agent.your-domain.com`
- Tunnel name hiện tại (lấy bằng `cloudflared tunnel list`)

## 6. Shared secret giữa Apps Script ↔ Server

Tự sinh một random string, sẽ paste vào cả 2 nơi để authenticate request:

```bash
openssl rand -hex 32
```

Đặt là **`AGENT_SHARED_SECRET`**.

## Tổng kết env file

Sau cùng bạn sẽ có một file `/etc/agent/agent.env`:

```env
CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat-...
JIRA_BASE_URL=https://yourcompany.atlassian.net
JIRA_EMAIL=you@company.com
JIRA_API_TOKEN=ATATT...
AGENT_SHARED_SECRET=<openssl rand -hex 32>
APPS_SCRIPT_RELAY_URL=https://script.google.com/macros/s/AKfy.../exec
REPOS_ROOT=/srv/agent/repos
WORK_ROOT=/srv/agent/work
GITHUB_DEFAULT_BASE=main
```

`APPS_SCRIPT_RELAY_URL` lấy được sau khi deploy Apps Script (bước 02).
