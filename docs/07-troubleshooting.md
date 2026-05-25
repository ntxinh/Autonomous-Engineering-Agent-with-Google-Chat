# 07 — Troubleshooting

## Bot không phản hồi `/start`

- Cloud Console → APIs & Services → Google Chat API enabled?
- Chat config → Connection settings trỏ đúng **deployment ID** hiện hành?
- Bot đã được add vào space (Apps & integrations → Add)?
- Apps Script: Executions tab xem có invocation không. Nếu có nhưng lỗi → đọc trace.

## `unauthorized` khi server gọi Apps Script

- Mismatch `AGENT_SHARED_SECRET` giữa `/etc/agent/agent.env` và Script properties.
- Apps Script web app *Who has access* không phải **Anyone** → request không tới được handler.

## Server không nhận POST từ Apps Script

- Cloudflare Tunnel restart sau khi sửa config?
- `curl https://agent.your-domain.com/healthz` từ máy ngoài? 502 = tunnel sống, app chết.
- `journalctl -u agent -n 200` xem stacktrace.

## Job chạy nhưng không có change → "Claude produced no changes"

Coi log đầy đủ:
```bash
journalctl -u agent | grep -A 200 "spawning claude in"
```

Hay gặp:
- `dotnet`/`ng` không trên PATH của user `agent`: kiểm `sudo -u agent -i mise current`.
- `gh auth status` cho user `agent` chưa login.
- Claude đợi câu trả lời `agent-ask` nhưng bạn không reply trong thread → timeout 30 phút (config `ASK_TIMEOUT_SECONDS`).

## Claude bị từ chối shell vì permission prompt

Mở rộng `--allowed-tools` trong `claude_runner.py`. Pattern `Bash(<cmd>:*)` cho phép mọi args của cmd. Restart agent service sau khi sửa code.

## Apps Script PropertiesService đầy

Mỗi job lưu `job:<id>`, `reply:<id>` (auto cleanup) và `thread:<thread>` (mình giữ). Nếu cần dọn:

```javascript
// Trong Apps Script editor:
function cleanup() {
  const props = PropertiesService.getScriptProperties();
  const all = props.getProperties();
  const cutoff = Date.now() - 7 * 24 * 3600 * 1000;
  for (const k of Object.keys(all)) {
    if (k.startsWith('job:')) {
      const j = JSON.parse(all[k]);
      if (j.createdAt < cutoff) props.deleteProperty(k);
    }
  }
}
```

Set time trigger chạy mỗi ngày.

## `agent-ask` timeout

User không phải lúc nào cũng online. Lựa chọn:
1. Tăng `ASK_TIMEOUT_SECONDS` (vd 4 tiếng).
2. Cho Claude fallback: trong system prompt thêm "If `agent-ask` returns non-zero, assume the most reasonable default and document the assumption in the PR description."

## PR không tạo được

- `gh auth status` (chạy bằng user `agent`)
- Default base branch mismatch: env `GITHUB_DEFAULT_BASE` không phải `main`.
- Branch protection chặn force push → mình không force push, nhưng nếu branch `agent/<ticket>` đã tồn tại từ job trước có thể cần xoá: `gh api -X DELETE repos/<org>/<repo>/git/refs/heads/agent/<ticket>`.

## Image attachment Claude không "thấy"

Claude Code đọc image qua `Read` tool. Đường dẫn được paste vào prompt ở section "Attachments". Nếu Claude bỏ qua, nhấn mạnh trong CLAUDE.md hoặc system prompt: "When attachments are listed, read each image file with the Read tool before planning."

## Restart nhanh sau khi sửa code server

```bash
sudo systemctl restart agent && journalctl -u agent -f
```

Sửa Apps Script: **Manage deployments → Edit → Version: New version → Deploy**. URL giữ nguyên.
