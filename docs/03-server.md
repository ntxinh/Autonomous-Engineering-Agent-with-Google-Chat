# 03 — FastAPI server trên Fedora 43

## 3.1 User + thư mục

```bash
sudo useradd -r -m -d /srv/agent -s /bin/bash agent
sudo mkdir -p /srv/agent/{server,repos,work} /etc/agent
sudo chown -R agent:agent /srv/agent
sudo chmod 750 /etc/agent
```

## 3.2 Clone code

Copy thư mục `server/` từ bộ setup này vào `/srv/agent/server/`:

```bash
sudo -u agent cp -r server/* /srv/agent/server/
```

Cấu trúc cuối:
```
/srv/agent/server/
├── agent/
│   ├── __init__.py
│   ├── app.py
│   ├── chat_relay.py
│   ├── claude_runner.py
│   ├── config.py
│   ├── gitops.py
│   ├── jira.py
│   ├── orchestrator.py
│   └── router.py
└── requirements.txt
```

## 3.3 Virtualenv

```bash
sudo -u agent python3 -m venv /srv/agent/server/.venv
sudo -u agent /srv/agent/server/.venv/bin/pip install -U pip
sudo -u agent /srv/agent/server/.venv/bin/pip install -r /srv/agent/server/requirements.txt
```

## 3.4 Clone repos vào REPOS_ROOT

Quan trọng: clone bằng user `agent` để git config + ssh key/`gh auth` đúng context.

```bash
sudo -u agent -i
cd /srv/agent/repos
git clone [email protected]:yourorg/backend.git backend
git clone [email protected]:yourorg/frontend.git frontend
```

Trong từng repo, `mise.toml` và `CLAUDE.md` đã có sẵn (yêu cầu của bạn). Kiểm tra:

```bash
cd backend  && mise install && ls CLAUDE.md mise.toml
cd ../frontend && mise install && ls CLAUDE.md mise.toml
```

`gh auth status` phải báo login OK với user `agent`.

## 3.5 Env file

```bash
sudo cp systemd/agent.env.example /etc/agent/agent.env
sudo chown agent:agent /etc/agent/agent.env
sudo chmod 600 /etc/agent/agent.env
sudoedit /etc/agent/agent.env   # paste real values
```

## 3.6 Cài Superpowers cho user `agent`

```bash
sudo -u agent -i bash /srv/agent/server/install-superpowers.sh
```

Script này clone `obra/superpowers`, symlink vào `~agent/.claude/plugins/installed/`, và đăng ký trong `~agent/.claude/settings.json`. Idempotent — chạy lại để update. Xem doc 08 để biết chi tiết.

## 3.7 systemd

```bash
sudo cp systemd/agent.service /etc/systemd/system/agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now agent
sudo systemctl status agent
journalctl -u agent -f
```

Verify:
```bash
curl -s http://127.0.0.1:8088/healthz
# {"ok":true,"active_jobs":0}
```

## Vì sao thiết kế thế này

- **Mỗi job clone fresh worktree** (`/srv/agent/work/<TICKET>-<job8>`) thay vì làm trực tiếp trên repo gốc → không có race khi 2 job chạy song song, dễ giữ/xoá artifact để debug.
- **`mise activate` trong ExecStart** đảm bảo `dotnet`, `node`, `ng` có trên PATH của tiến trình con khi Claude shell ra. `mise.toml` trong repo sẽ override per-project.
- **Bind 127.0.0.1**, expose qua Cloudflare Tunnel → không mở port nào ra Internet.
