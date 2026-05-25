# 08 — Superpowers integration

Mình dùng [obra/superpowers](https://github.com/obra/superpowers) — collection các Claude Code skills (TDD, brainstorming, planning, subagent-driven dev, verification…) auto-trigger qua skill `using-superpowers`.

## 8.1 Cách hoạt động

Superpowers là **Claude Code plugin**. Khi cài, các skill xuất hiện trong `Skill` tool của Claude. Skill `using-superpowers` được mô tả là *"Use when starting any conversation"*, nên Claude tự gọi nó ngay đầu mỗi session — không cần ép trong system prompt. Tuy nhiên, mình vẫn nhắc trong `SYSTEM_PROMPT` để chắc chắn các skill workflow (`brainstorming` → `writing-plans` → `test-driven-development` → `verification-before-completion`) được áp dụng cho ticket-style work.

## 8.2 Cài đặt headless

Marketplace UI của Claude Code (`/plugin install`) là interactive — không dùng được trong `claude -p`. Script `install-superpowers.sh` cài bằng cách:

1. `git clone https://github.com/obra/superpowers` vào `~agent/.claude/plugins/marketplaces/obra-superpowers/`.
2. Symlink vào `~agent/.claude/plugins/installed/superpowers/`.
3. Merge entry `{name, path, enabled: true}` vào `~agent/.claude/settings.json` field `plugins`.

Chạy:

```bash
sudo -u agent -i bash /srv/agent/server/install-superpowers.sh
```

Pin version cụ thể nếu muốn ổn định:

```bash
sudo -u agent -i SUPERPOWERS_VERSION=v5.1.0 bash /srv/agent/server/install-superpowers.sh
```

Script idempotent — chạy lại để update từ upstream.

## 8.3 Verify

```bash
sudo -u agent -i claude -p "Invoke the using-superpowers skill, then list all skills available via the Skill tool." --output-format text
```

Phải thấy ít nhất: `using-superpowers`, `brainstorming`, `writing-plans`, `test-driven-development`, `subagent-driven-development`, `verification-before-completion`, `systematic-debugging`.

## 8.4 Tương tác với `agent-ask`

Có 2 cơ chế "hỏi human":
- **Superpowers `brainstorming`** sẽ tự asking back-and-forth bằng cách trả lời trong cùng stream. Trong `claude -p` (non-interactive) thì brainstorming output sẽ ra dạng câu hỏi rồi… Claude tự trả lời tiếp vì không có user phía sau.
- **`agent-ask`** là kênh real ra Chat thread.

System prompt mình viết để giải quyết xung đột này: brainstorming sẽ surface ambiguity → nếu là **product decision** (UX, business rule, scope) thì BẮT BUỘC `agent-ask`; nếu là **technical decision** Claude tự giải quyết tiếp.

Xem `orchestrator.py` → biến `SYSTEM_PROMPT` để chỉnh ranh giới này theo team bạn.

## 8.5 Khi nào nên tắt Superpowers cho 1 job

Ticket dạng "đổi 1 string", "bump 1 version" thì brainstorming + TDD là overkill, tốn token. Cách handle:

- **Bỏ qua chủ động**: trong Jira description thêm dòng "trivial change, skip brainstorming/TDD" — Claude sẽ honor (user instructions > skills).
- **Tắt cứng**: kill section *SUPERPOWERS* khỏi `SYSTEM_PROMPT` trong `orchestrator.py`. Plugin vẫn cài, nhưng `using-superpowers` skill auto-trigger thì khó tắt — phải `--disable-plugin superpowers` nếu CLI hỗ trợ (kiểm version: `claude plugin --help`).

## 8.6 Gotchas

- **Layout `~/.claude/plugins/`** có thể thay đổi theo version Claude Code. Nếu install script verify fail, đọc `https://docs.claude.com/en/docs/claude-code/plugins` và sửa lại 2 path trong script. Cốt lõi: clone repo về đâu đó, làm CLI thấy nó.
- **Token count tăng**: mỗi skill load thêm context. Theo dõi cost; có thể switch model nhỏ hơn cho repo nhẹ (`--model claude-sonnet-4-5` etc.) bằng cách thêm vào `cmd` trong `claude_runner.py`.
- **Subagents**: skill `subagent-driven-development` spawn nhiều subagent. Trong `claude -p`, mỗi subagent inherit cùng OAuth token; chi phí cộng dồn. Theo dõi qua Anthropic dashboard.
