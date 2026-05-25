from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .config import settings
from .jira import JiraIssue

Target = Literal["backend", "frontend", "both", "auto"]
VALID_TARGETS: tuple[Target, ...] = ("backend", "frontend", "both", "auto")


@dataclass
class RepoTarget:
    name: str          # "backend" | "frontend"
    path: Path         # absolute path to clone source


class RepoRouter:
    """Decide which repo(s) a ticket targets.

    Inputs:
      - explicit target from `/start ABC-123 <target>` (backend|frontend|both|auto)
      - Jira labels / components / type
      - heuristics on summary + description (fallback)
    """

    def __init__(self) -> None:
        self.map: dict[str, str] = json.loads(settings.repo_map_json)

    def resolve(self, issue: JiraIssue, target: Target = "auto") -> list[RepoTarget]:
        if target not in VALID_TARGETS:
            raise ValueError(f"invalid target {target!r}; must be one of {VALID_TARGETS}")

        if target == "backend":
            return [self._t("backend")]
        if target == "frontend":
            return [self._t("frontend")]
        if target == "both":
            return [self._t("backend"), self._t("frontend")]

        # auto
        keys = {x.lower() for x in (issue.labels + issue.components)}
        be = "backend" in keys
        fe = "frontend" in keys
        if be and fe:
            return [self._t("backend"), self._t("frontend")]
        if be:
            return [self._t("backend")]
        if fe:
            return [self._t("frontend")]

        # Heuristics on text
        text = (issue.summary + "\n" + issue.description_text).lower()
        fe_hits = any(w in text for w in (
            "angular", "frontend", " fe ", " ui ", "css", "scss", ".html",
            "component", "directive", "ngmodule", "rxjs", "ng build", "ng test",
        ))
        be_hits = any(w in text for w in (
            "api", "controller", "endpoint", "asp.net", "backend", " be ",
            "ef core", "dto", "swagger", "openapi", "migration", "dbcontext",
        ))
        if fe_hits and be_hits:
            return [self._t("backend"), self._t("frontend")]
        if fe_hits:
            return [self._t("frontend")]
        if be_hits:
            return [self._t("backend")]

        # Default when nothing matches: backend
        return [self._t("backend")]

    def _t(self, name: str) -> RepoTarget:
        repo_dir = self.map.get(name, name)
        return RepoTarget(name=name, path=Path(settings.repos_root) / repo_dir)
