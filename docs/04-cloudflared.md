# 04 — Expose qua Cloudflare Tunnel

Bạn đã có cloudflared + domain. Thêm 1 ingress route.

## 4.1 Update config

Mở config hiện tại (thường `/etc/cloudflared/config.yml` hoặc `~/.cloudflared/config.yml`):

```bash
sudo nano /etc/cloudflared/config.yml
```

Thêm trước rule `service: http_status:404`:

```yaml
ingress:
  - hostname: agent.your-domain.com
    service: http://127.0.0.1:8088
  # ... rules khác ...
  - service: http_status:404
```

## 4.2 DNS

```bash
cloudflared tunnel route dns <tunnel-uuid> agent.your-domain.com
```

(Bỏ qua nếu bạn quản DNS bằng wildcard hoặc đã tạo CNAME trỏ về `<uuid>.cfargotunnel.com`.)

## 4.3 Restart + smoke test

```bash
sudo systemctl restart cloudflared
curl -s https://agent.your-domain.com/healthz
# {"ok":true,"active_jobs":0}
```

## 4.4 Update Apps Script

Quay lại Apps Script project → Project Settings → Script properties:
- `AGENT_SERVER_URL` = `https://agent.your-domain.com`

Save. (Web app deployment KHÔNG cần redeploy — properties đọc runtime.)

## 4.5 (Tuỳ chọn) Cloudflare Access

Bạn có thể đặt `agent.your-domain.com` sau **Service Token** Access policy để chỉ Apps Script gọi được. Khi đó cần thêm header `CF-Access-Client-Id/Secret` từ Apps Script. Vì đã có shared secret + HTTPS, mình bỏ qua cho gọn; bật khi nào cần defense in depth.
