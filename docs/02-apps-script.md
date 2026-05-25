# 02 — Apps Script: Chat bot + relay

Phần này có 2 vai trò: bot Chat (slash command + nhận reply) và relay HTTP cho server gọi vào để post message/poll reply.

## 2.1 Tạo project

1. https://script.google.com → New project, đặt tên `Eng Agent Bot`.
2. Xóa `Code.gs` mặc định, paste nội dung `apps-script/Code.gs`.
3. Bật manifest editor: Project Settings → tick *"Show appsscript.json"*. Sang tab `appsscript.json` paste nội dung file đi kèm.

## 2.2 Script properties

Project Settings → *Script properties* → Add:

| Key | Value |
|---|---|
| `AGENT_SERVER_URL` | `https://agent.your-domain.com` (chưa cần thật, sẽ update sau bước 04) |
| `AGENT_SHARED_SECRET` | giá trị từ `openssl rand -hex 32` (xem 01) |
| `REPLY_TTL_SECONDS` | `7200` |

## 2.3 Deploy lần 1 (Web App, để server gọi vào)

Deploy → New deployment → ⚙️ → **Web app**:
- Description: `relay`
- Execute as: **Me**
- Who has access: **Anyone** (bắt buộc để server gọi vào; auth bằng `?secret=`)

Copy URL dạng `https://script.google.com/macros/s/AKfy.../exec`. Đây là **`APPS_SCRIPT_RELAY_URL`** trong env file.

> Mỗi lần sửa `Code.gs` muốn server thấy update mới phải **Manage deployments → Edit → New version** (không tạo deployment mới, sẽ đổi URL). Hoặc dùng `clasp push` + `clasp deploy -i <id>`.

## 2.4 Cấu hình Chat app

Cùng project → menu trái **Google Chat API** (nếu chưa thấy: Services → Add → Google Chat API).

Sang Google Cloud Console của project Apps Script:
1. APIs & Services → tìm **Google Chat API** → Enable.
2. Sidebar → **Configuration**:
   - App name: `EngAgent`
   - Avatar URL: tuỳ
   - Description: `Autonomous engineering agent`
   - Functionality: ✅ Receive 1:1 messages, ✅ Join spaces and group conversations
   - Connection settings: **Apps Script** → chọn deployment ID vừa tạo
   - Slash commands → Add:
     - Name: `/start`
     - Command ID: `1`
     - Description: `Start a job: /start TICKET [backend|frontend|both]`
     - Triggers a dialog: ❌
3. Visibility: chọn domain bạn (hoặc specific users) để test trước.
4. Save.

## 2.5 Add bot vào space

Trong Chat: vào space (vd `#eng-agent`) → **Apps & integrations** → **Add apps** → tìm `EngAgent` → Add.

Test: gõ `@EngAgent hi` — bot phải reply guide message.

## 2.6 Test relay endpoint

```bash
SECRET="<AGENT_SHARED_SECRET>"
RELAY="https://script.google.com/macros/s/AKfy.../exec"

curl -X POST "$RELAY?secret=$SECRET" \
  -H 'Content-Type: application/json' \
  -d '{"action":"pollReply","jobId":"nonexistent"}'
# Expected: {"hasReply":false}
```

Nếu nhận `unauthorized` → sai secret. Nếu 200 nhưng HTML → chưa deploy as Anyone.

## Gotchas

- **`onMessage` không fire**: thường do chưa enable Chat API trong Cloud project, hoặc deployment không gắn vào Chat app config.
- **Apps Script không thấy header tùy chỉnh** từ UrlFetch ngoài: đó là lý do dùng `?secret=` thay vì header `X-Agent-Secret`. Vẫn an toàn vì là HTTPS.
- **Quota**: PropertiesService có giới hạn ~500KB tổng và 9KB/value. Mình chỉ lưu metadata + 1 reply ngắn nên không lo, nhưng đừng quên cleanup `finishJob_`.
- Apps Script không có **websocket**; polling là duy nhất.
