# SPDX-License-Identifier: Apache-2.0
"""Read-only buildingSMART openCDE Documents API adapter (QOC-4).

Scoped exclusively to the buildingSMART openCDE Documents API standard.
Vendor-specific proprietary CDE APIs are intentionally out of scope.

Authentication tokens are read strictly from environment variables
(default: `OPENCDE_ACCESS_TOKEN`) and are never stored in files or logs.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def normalize_opencde_metadata(
    raw: dict[str, Any],
    *,
    server_url: str | None = None,
) -> dict[str, Any]:
    """Normalize a buildingSMART openCDE document/version payload into our standard slot."""
    return {
        "standard": "buildingSMART openCDE Documents API",
        "server_url": server_url or raw.get("server_url"),
        "document_id": raw.get("document_id") or raw.get("id") or raw.get("guid"),
        "version_id": raw.get("version_id") or raw.get("version_number") or raw.get("revision"),
        "title": raw.get("title") or raw.get("name"),
        "status": raw.get("status") or raw.get("suitability") or raw.get("stage"),
        "creation_date": raw.get("creation_date") or raw.get("created_at"),
        "author": raw.get("author") or raw.get("created_by"),
        "download_url": raw.get("download_url") or raw.get("url"),
    }


def load_opencde_sidecar(path: Path) -> dict[str, Any]:
    """Load an offline buildingSMART openCDE JSON metadata sidecar."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("openCDE sidecar JSON must be an object.")
    return normalize_opencde_metadata(raw)


class OpenCDEClient:
    """Minimal zero-dependency read-only client for buildingSMART openCDE Documents API."""

    def __init__(
        self,
        server_url: str,
        *,
        token_env: str = "OPENCDE_ACCESS_TOKEN",
        timeout_sec: int = 15,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.token_env = token_env
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "haparchida-vectorpdf-json/0.1"}
        token = os.environ.get(self.token_env)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _get_json(self, path: str) -> dict[str, Any]:
        url = f"{self.server_url}/{path.lstrip('/')}"
        req = urllib.request.Request(url, headers=self._headers(), method="GET")
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def discover_versions(self) -> dict[str, Any]:
        """Query openCDE Foundation API `/foundation/1.0/versions`."""
        return self._get_json("/foundation/1.0/versions")

    def get_document_metadata(self, metadata_url_or_path: str) -> dict[str, Any]:
        """Fetch and normalize a single openCDE document metadata object."""
        if metadata_url_or_path.startswith(("http://", "https://")):
            req = urllib.request.Request(metadata_url_or_path, headers=self._headers(), method="GET")
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        else:
            raw = self._get_json(metadata_url_or_path)
        return normalize_opencde_metadata(raw, server_url=self.server_url)
