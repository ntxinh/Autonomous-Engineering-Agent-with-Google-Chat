#!/usr/bin/env bash
# install-superpowers.sh
# Install the Superpowers plugin from obra/superpowers into the `agent` user's
# Claude Code config. Run ONCE during setup; idempotent.
#
# Usage:  sudo -u agent bash install-superpowers.sh

set -euo pipefail

if [[ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]]; then
  if [[ -r /etc/agent/agent.env ]]; then
    # shellcheck disable=SC1091
    set -a; . /etc/agent/agent.env; set +a
  fi
fi

if [[ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]]; then
  echo "ERROR: CLAUDE_CODE_OAUTH_TOKEN not set. Source /etc/agent/agent.env first." >&2
  exit 1
fi

# Sanity
command -v claude >/dev/null || { echo "claude CLI not on PATH"; exit 1; }

echo "→ Claude version: $(claude --version 2>&1 | head -1)"

# The Claude Code plugin marketplace is interactive (`/plugin install`), but
# the underlying state is just files under ~/.claude/plugins/. We can install
# Superpowers headlessly by cloning the repo into the plugins dir, which is
# exactly what `/plugin install superpowers@superpowers-marketplace` does
# behind the scenes for marketplace plugins sourced from a git repo.
#
# Layout:
#   ~/.claude/plugins/marketplaces/obra-superpowers/      ← marketplace clone
#   ~/.claude/plugins/installed/superpowers/              ← active plugin
#
# We use the upstream repo directly to keep things simple and pinned.

PLUGINS_DIR="${HOME}/.claude/plugins"
MARKET_DIR="${PLUGINS_DIR}/marketplaces/obra-superpowers"
INSTALL_DIR="${PLUGINS_DIR}/installed/superpowers"
PIN_TAG="${SUPERPOWERS_VERSION:-main}"   # set SUPERPOWERS_VERSION=v5.1.0 to pin

mkdir -p "${PLUGINS_DIR}/marketplaces" "${PLUGINS_DIR}/installed"

if [[ -d "${MARKET_DIR}/.git" ]]; then
  echo "→ Updating marketplace clone at ${MARKET_DIR}"
  git -C "${MARKET_DIR}" fetch --depth 1 origin "${PIN_TAG}"
  git -C "${MARKET_DIR}" checkout -q FETCH_HEAD
else
  echo "→ Cloning Superpowers ${PIN_TAG}"
  git clone --depth 1 --branch "${PIN_TAG}" https://github.com/obra/superpowers.git "${MARKET_DIR}" \
    || git clone --depth 1 https://github.com/obra/superpowers.git "${MARKET_DIR}"
fi

# "Install" = symlink the plugin contents into installed/
rm -rf "${INSTALL_DIR}"
ln -s "${MARKET_DIR}" "${INSTALL_DIR}"

# Register in the Claude Code config so the Skill tool picks it up.
# As of Claude Code current version this is a JSON file at ~/.claude/settings.json
# with a "plugins" array. We merge defensively.
SETTINGS="${HOME}/.claude/settings.json"
mkdir -p "${HOME}/.claude"
if [[ ! -f "${SETTINGS}" ]]; then
  echo '{}' > "${SETTINGS}"
fi

python3 - "${SETTINGS}" "${INSTALL_DIR}" <<'PY'
import json, sys, pathlib
settings_path, install_dir = sys.argv[1], sys.argv[2]
p = pathlib.Path(settings_path)
data = json.loads(p.read_text() or "{}")
plugins = data.setdefault("plugins", [])
# Avoid duplicates
if not any(isinstance(x, dict) and x.get("path") == install_dir for x in plugins):
    plugins.append({"name": "superpowers", "path": install_dir, "enabled": True})
p.write_text(json.dumps(data, indent=2))
print(f"→ Registered superpowers in {p}")
PY

echo "→ Verifying skill is discoverable…"
# Run claude in non-interactive mode and ask it to list available skills.
# If the plugin is wired correctly, `using-superpowers` should appear.
OUT=$(claude -p "List the skills available via the Skill tool. Output names only, one per line." \
     --output-format text 2>/dev/null || true)
if echo "$OUT" | grep -qi "superpowers\|brainstorming\|tdd"; then
  echo "✅ Superpowers active. Sample output:"
  echo "$OUT" | head -10
else
  echo "⚠️  Could not auto-verify. Manual check:"
  echo "    sudo -u agent claude -p 'invoke skill using-superpowers' --output-format text"
  echo "Claude Code's plugin layout may have changed; see"
  echo "    https://docs.claude.com/en/docs/claude-code/plugins"
  echo "and adjust this script if needed."
fi
