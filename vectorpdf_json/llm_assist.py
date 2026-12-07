# SPDX-License-Identifier: Apache-2.0
"""Phase 6 Opt-in Local/Cloud LLM-Assisted Readability & Anti-Hallucination Guard.

Supports any OpenAI-compatible chat completions endpoint:
  - Local: LM Studio (`http://127.0.0.1:1234/v1`) or Ollama (`http://127.0.0.1:11434/v1`)
  - Cloud: Any OpenAI-compatible API with key read strictly from an env var

Core safety guard (`verify_llm_response`):
Any numeric dimension or area cited by the LLM is cross-checked against the
deterministic sheet evidence; uncorroborated numbers are flagged explicitly so
LLMs can never silently hallucinate architectural dimensions.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any

from .models import DrawingDocument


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
    """Call an opt-in OpenAI-compatible local or cloud LLM endpoint and guard its output."""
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
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    content = raw["choices"][0]["message"]["content"]
    guard = verify_llm_response(content, doc)
    return {
        "source": "llm_assist",
        "model": model,
        "base_url": base_url,
        "summary": content,
        "hallucination_guard": guard,
    }
