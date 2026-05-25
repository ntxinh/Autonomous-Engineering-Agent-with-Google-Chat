from __future__ import annotations

import base64
import logging
import mimetypes
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import settings

log = logging.getLogger(__name__)


@dataclass
class JiraAttachment:
    filename: str
    mime: str
    local_path: Path


@dataclass
class JiraIssue:
    key: str
    summary: str
    description_text: str
    labels: list[str]
    components: list[str]
    issuetype: str
    attachments: list[JiraAttachment]


class JiraClient:
    def __init__(self) -> None:
        token = base64.b64encode(
            f"{settings.jira_email}:{settings.jira_api_token}".encode()
        ).decode()
        self._client = httpx.Client(
            base_url=settings.jira_base_url.rstrip("/"),
            headers={"Authorization": f"Basic {token}", "Accept": "application/json"},
            timeout=30.0,
        )

    def fetch(self, key: str, download_dir: Path) -> JiraIssue:
        r = self._client.get(
            f"/rest/api/3/issue/{key}",
            params={"fields": "summary,description,attachment,labels,components,issuetype"},
        )
        r.raise_for_status()
        data = r.json()
        fields = data["fields"]

        download_dir.mkdir(parents=True, exist_ok=True)
        attachments: list[JiraAttachment] = []
        for att in fields.get("attachment") or []:
            mime = att.get("mimeType") or mimetypes.guess_type(att["filename"])[0] or "application/octet-stream"
            content_url = att["content"]
            local = download_dir / att["filename"]
            self._download(content_url, local)
            attachments.append(JiraAttachment(filename=att["filename"], mime=mime, local_path=local))

        return JiraIssue(
            key=data["key"],
            summary=fields["summary"],
            description_text=_adf_to_text(fields.get("description")),
            labels=fields.get("labels") or [],
            components=[c["name"] for c in (fields.get("components") or [])],
            issuetype=(fields.get("issuetype") or {}).get("name", "Task"),
            attachments=attachments,
        )

    def _download(self, url: str, dest: Path) -> None:
        # Jira attachment URL requires same auth; httpx follows the same client
        with self._client.stream("GET", url, follow_redirects=True) as r:
            r.raise_for_status()
            with dest.open("wb") as f:
                for chunk in r.iter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)


def _adf_to_text(node) -> str:
    """Flatten Atlassian Document Format to plain text. Lossy but readable."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    out: list[str] = []
    if isinstance(node, dict):
        t = node.get("type")
        if t == "text":
            out.append(node.get("text", ""))
        elif t in ("hardBreak",):
            out.append("\n")
        for child in node.get("content") or []:
            out.append(_adf_to_text(child))
        if t in ("paragraph", "heading", "listItem", "bulletList", "orderedList", "codeBlock"):
            out.append("\n")
    elif isinstance(node, list):
        for child in node:
            out.append(_adf_to_text(child))
    return "".join(out).strip()
