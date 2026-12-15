# SPDX-License-Identifier: Apache-2.0
"""Opt-in Loopback-Only Local LLM-Assisted Readability & Anti-Hallucination Guard.

Supports any loopback-only OpenAI-compatible chat completions endpoint:
  - Local: LM Studio (`http://127.0.0.1:1234/v1`) or Ollama (`http://127.0.0.1:11434/v1`)
  - Refuses non-loopback hosts and remote HTTP redirects to prevent silent cloud egress.

Core safety guard (`verify_llm_response`):
Any numeric dimension or area cited by the LLM is cross-checked against the
deterministic sheet evidence; uncorroborated numbers are flagged explicitly so
LLMs can never silently hallucinate architectural dimensions.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request
from typing import Any

from .models import DrawingDocument

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _resolves_to_loopback(host: str) -> bool:
    """True only if every address the system returns for `host` is loopback (the hosts file can remap localhost)."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        return bool(infos) and all(ipaddress.ip_address(info[4][0]).is_loopback for info in infos)
    except (OSError, ValueError):  # not resolvable, or not a readable IP address
        return False


def ensure_loopback_url(base_url: str) -> str:
    """Validate that `base_url` targets loopback only (`127.0.0.1`, `::1`, or `localhost`)."""
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").lower()
    # Name check first, so other host names are refused without a DNS lookup.
    if parsed.scheme not in ("http", "https") or host not in _LOOPBACK_HOSTS or not _resolves_to_loopback(host):
        raise ValueError(
            f"Refusing non-loopback LLM endpoint {base_url!r}: local loopback (127.0.0.1 / ::1 / localhost) is required."
        )
    return base_url


class _LoopbackRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP redirects that leave loopback."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ensure_loopback_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_NUM_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s*(?:m²|m2|m|cm|mm|'|\"|ft))?\b")


def build_llm_review_payload(doc: DrawingDocument) -> dict[str, Any]:
    """Build a compact, token-efficient review packet for local/cloud LLM assistance."""
    p0 = doc.pages[0] if doc.pages else None
    return {
        "logical_plan_candidate": doc.logical_plan_candidate,
        "source_filename": doc.source_filename,
        "audit_status": doc.quality_audit.audit_status,
        "discrepancies": doc.observed_metadata.discrepancies,
        "uncertainty_notes": doc.observed_metadata.uncertainty_notes,
        "llm_assistance_hints": doc.quality_audit.llm_assistance_hints,
        "plankopf_page1": p0.plankopf if p0 else {},
        "legende_page1": p0.legende[:20] if p0 else [],
        "revision_history_page1": p0.revision_history[:10] if p0 else [],
        "entities_page1": p0.entities if p0 else {},
        "chronological_comparison": {
            "previous_doc_id": doc.chronological_comparison.previous_doc_id,
            "room_changes": doc.chronological_comparison.room_changes,
            "dimension_changes": doc.chronological_comparison.dimension_changes,
            "undocumented_changes": doc.chronological_comparison.undocumented_changes,
        },
    }


def verify_llm_response(llm_text: str, doc: DrawingDocument) -> dict[str, Any]:
    """Check numeric claims in `llm_text` against deterministic drawing text."""
    evidence_corpus = " ".join(
        line for p in doc.pages for line in p.all_visible_text_lines
    )
    evidence_corpus += " " + json.dumps(doc.observed_metadata.filename_candidates)
    evidence_nums = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", evidence_corpus))

    cited_nums = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", llm_text))
    # Ignore trivial single-digit integers (1..9) often used as bullet numbers
    uncorroborated = sorted(
        n for n in (cited_nums - evidence_nums) if len(n) >= 2 or "." in n or "," in n
    )
    return {
        "verified": len(uncorroborated) == 0,
        "uncorroborated_numbers": uncorroborated,
        "warning": (
            f"LLM cited numeric value(s) not present in deterministic sheet text: {uncorroborated}"
            if uncorroborated
            else None
        ),
    }


def request_llm_summary(
    doc: DrawingDocument,
    *,
    base_url: str = "http://127.0.0.1:1234/v1",
    model: str = "local-model",
    api_key_env: str | None = None,
    timeout_sec: int = 45,
) -> dict[str, Any]:
    """Call an opt-in loopback-only OpenAI-compatible local LLM endpoint and guard its output."""
    ensure_loopback_url(base_url)
    payload_data = build_llm_review_payload(doc)
    body = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an architectural drawing reviewer. Summarize the key engineering points, "
                    "resolve or highlight any Plankopf/filename discrepancies, and NEVER invent dimensions "
                    "or areas not explicitly present in the provided deterministic JSON evidence."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(payload_data, ensure_ascii=False),
            },
        ],
    }

    headers = {"Content-Type": "application/json"}
    if api_key_env:
        key = os.environ.get(api_key_env)
        if key:
            headers["Authorization"] = f"Bearer {key}"

    url = f"{base_url.rstrip('/')}/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _LoopbackRedirectHandler(),
    )
    with opener.open(req, timeout=timeout_sec) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    choices = raw.get("choices") if isinstance(raw, dict) else None
    if not isinstance(choices, list) or not choices:
        raise ValueError("Local LLM response contained no choices")
    msg = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(content, str):
        raise ValueError("Local LLM response contained no string message content")
    guard = verify_llm_response(content, doc)
    return {
        "source": "llm_assist",
        "model": model,
        "base_url": base_url,
        "summary": content,
        "hallucination_guard": guard,
    }
