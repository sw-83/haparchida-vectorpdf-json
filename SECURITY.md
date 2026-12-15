# Security Policy

## Security & Data-Governance Principles

1. **Local-First & Offline by Default:** Core conversion (`pypdf` / `dual` backends, history SQLite DB, `_library/` linkage) makes zero network calls.
2. **Hidden Content & Prompt-Injection Quarantine:** Text on switched-off CAD OCG layers (`/OFF`), off-page coordinates, or micro-fonts (`< 1.5 pt`) is quarantined in `hidden_content` and excluded from primary AI summaries.
3. **No Hardcoded Credentials:** Optional `buildingSMART openCDE` (`OPENCDE_ACCESS_TOKEN`) and opt-in LLM API tokens are read strictly from environment variables and never written to JSON, Markdown, or SQLite outputs.
4. **Local AI Only:** `--llm-assist` is off by default and accepts only loopback addresses (`127.0.0.1`, `::1`, `localhost`); any other address is refused before anything is sent.
5. **Drawing Text Is Kept As It Is:** `<slug>.json`, `<slug>.md` and the chunks can contain names and file paths from the title block or the PDF metadata. Only `<slug>.card.json` removes local paths. Check the outputs before you share them.
6. **Anti-Hallucination Numeric Guard:** Opt-in LLM summaries are checked against deterministic sheet evidence; uncorroborated numbers are explicitly flagged.

## Reporting a Vulnerability

Please open a private security advisory or issue on the repository without posting confidential construction drawings, PII, or credentials.
