# 06 — Test end-to-end

## 6.1 Smoke từng phần

```bash
# server up?
curl -s https://agent.your-domain.com/healthz

# Apps Script relay reachable?
curl -X POST "$APPS_SCRIPT_RELAY_URL?secret=$AGENT_SHARED_SECRET" \
  -H 'Content-Type: application/json' \
  -d '{"action":"pollReply","jobId":"x"}'
# {"hasReply":false}

# Jira creds OK?
curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" \
  "$JIRA_BASE_URL/rest/api/3/myself" | jq .emailAddress

# claude CLI có chạy với OAuth token không?
CLAUDE_CODE_OAUTH_TOKEN=$(grep CLAUDE_CODE_OAUTH_TOKEN /etc/agent/agent.env | cut -d= -f2) \
  sudo -u agent -E claude -p "say 'ready'" --output-format text
```

## 6.2 Job đầu tiên (đơn giản)

Tạo một Jira ticket sandbox, vd `SBX-1`:
- Title: "Add /health endpoint returning {status: ok}"
- Description: "Add a minimal GET /health endpoint to the API that returns 200 OK with `{ \"status\": \"ok\" }`."
- Label: `backend`

Trong Chat space đã add bot:

```
/start SBX-1                  # auto-detect, sẽ pick backend vì label
/start SBX-1 backend          # explicit, bỏ qua auto-detect
/start SBX-1 both             # ép chạy cả backend + frontend (nếu cần)
```

Diễn biến mong đợi (single repo):
1. Bot reply: `🚀 Started job ... (target: auto)`
2. Trong vài giây: `📥 Fetching SBX-1 …`
3. `🗂️ Targets: backend (requested=auto, labels=backend)`
4. `▶️ Starting work in backend…`
5. `🌿 backend: branch agent/sbx-1 from main`
6. (Có thể) Claude post: `🟡 Question from agent: [backend] should the endpoint require auth?` → bạn reply trong thread `no, anonymous` → job tiếp tục.
7. `✅ Job ... success` + danh sách PR.

Diễn biến mong đợi (target=both):
1. Backend chạy đến khi push PR.
2. Frontend chạy, prompt của FE bao gồm link PR backend.
3. Finish status `success` (cả 2 OK) hoặc `partial` (1 trong 2 OK).

## 6.3 Verify PR

```bash
gh pr view <number> --repo yourorg/backend
```

Branch dạng `agent/sbx-1`, commit message dạng `SBX-1: Add /health endpoint returning {status: ok}`.

## 6.4 Test ask flow một mình

Trong work dir bất kỳ:

```bash
# giả lập socket
python3 - <<'PY' &
import asyncio, json
async def h(r,w):
    raw = await r.read(); print("Q:", json.loads(raw)["question"])
    w.write(b'{"reply":"42"}\n'); await w.drain(); w.close()
async def m():
    s = await asyncio.start_unix_server(h, "/tmp/test.sock"); await s.serve_forever()
asyncio.run(m())
PY
sleep 0.5
AGENT_ASK_SOCK=/tmp/test.sock /srv/agent/work/<job>/.agent-bin/agent-ask "what is the answer?"
# 42
```

Verifies shim ↔ socket protocol mà không cần Claude.
