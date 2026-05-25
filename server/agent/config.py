from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="/etc/agent/agent.env", extra="ignore")

    claude_code_oauth_token: str
    jira_base_url: str
    jira_email: str
    jira_api_token: str

    agent_shared_secret: str
    apps_script_relay_url: str

    repos_root: str = "/srv/agent/repos"
    work_root: str = "/srv/agent/work"
    github_default_base: str = "main"

    # Mapping ticket prefix or label → local repo dir name under repos_root
    # Overridden by env REPO_MAP_JSON if needed.
    repo_map_json: str = '{"backend": "backend", "frontend": "frontend"}'

    # How long to wait for a human reply before giving up (seconds)
    ask_timeout_seconds: int = 1800
    ask_poll_interval: float = 2.0

    # Claude Code CLI binary path
    claude_bin: str = "claude"

    log_level: str = "INFO"


settings = Settings()
