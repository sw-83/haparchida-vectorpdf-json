# SPDX-License-Identifier: Apache-2.0
"""English-default CLI for haparchida-vectorpdf-json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cde_adapters import load_opencde_sidecar
from .converter import convert_pdf, diff_pdfs
from .history import list_history
from .library import build_library
from .mcp_server import McpUnavailableError, run_mcp_stdio


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vectorpdf-json",
        description=(
            "Convert architectural vector drawing PDFs into AI-readable JSON, "
            "Markdown briefings, and cumulative chronological history."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert a vector PDF file or directory of PDFs.")
    p_conv.add_argument("input_path", type=Path, help="Path to a .pdf file or folder containing .pdf files.")
    p_conv.add_argument("--out", type=Path, default=Path("_output"), help="Output directory (default: _output).")
    p_conv.add_argument(
        "--backend",
        choices=["auto", "dual", "pypdf", "pymupdf"],
        default="auto",
        help="Extraction backend (default: auto -> dual if optional pymupdf is installed, else pypdf).",
    )
    p_conv.add_argument(
        "--history-dir",
        type=Path,
        default=Path("_history"),
        help="Directory for cumulative chronological history ledger & SQLite DB (default: _history).",
    )
    p_conv.add_argument(
        "--no-history",
        action="store_true",
        help="Disable chronological history recording and comparison.",
    )
    p_conv.add_argument(
        "--crops",
        action="store_true",
        help="Export overview + high-DPI zone PNG crops (requires optional pymupdf backend).",
    )
    p_conv.add_argument(
        "--opencde-meta",
        type=Path,
        default=None,
        help="Optional path to a buildingSMART openCDE JSON metadata sidecar.",
    )
    p_conv.add_argument(
        "--build-library",
        action="store_true",
        help="Build `_library/` cross-sheet catalog, nodes.csv, and edges.csv after conversion.",
    )
    p_conv.add_argument(
        "--llm-assist",
        action="store_true",
        help="Request opt-in loopback-only local OpenAI-compatible LLM review with anti-hallucination guard.",
    )
    p_conv.add_argument(
        "--llm-url",
        type=str,
        default="http://127.0.0.1:1234/v1",
        help="OpenAI-compatible base URL for --llm-assist (default: http://127.0.0.1:1234/v1).",
    )
    p_conv.add_argument(
        "--llm-model",
        type=str,
        default="local-model",
        help="Model identifier for --llm-assist (default: local-model).",
    )
    p_conv.add_argument(
        "--llm-api-key-env",
        type=str,
        default="VECTORPDF_LLM_API_KEY",
        help="Environment variable holding optional API key for --llm-assist.",
    )
    p_conv.add_argument(
        "--generated-at",
        type=str,
        default=None,
        help="Fixed RFC 3339 timestamp for deterministic output (falls back to SOURCE_DATE_EPOCH).",
    )
    p_conv.add_argument(
        "--context",
        type=Path,
        default=None,
        help="Optional haparchida.registry/1 file for non-destructive cross-tool context fills & checks.",
    )

    p_hist = sub.add_parser("history", help="Inspect accumulated chronological drawing history.")
    p_hist.add_argument(
        "--history-dir",
        type=Path,
        default=Path("_history"),
        help="History directory (default: _history).",
    )
    p_hist.add_argument("--plan", type=str, default=None, help="Filter by logical_plan_candidate.")
    p_hist.add_argument("--json", action="store_true", dest="as_json", help="Print raw JSON output.")

    p_diff = sub.add_parser("diff", help="Compare two architectural vector PDF revisions directly.")
    p_diff.add_argument("pdf_a", type=Path, help="Older revision PDF.")
    p_diff.add_argument("pdf_b", type=Path, help="Newer revision PDF.")
    p_diff.add_argument(
        "--backend",
        choices=["auto", "dual", "pypdf", "pymupdf"],
        default="auto",
        help="Extraction backend (default: auto).",
    )

    p_lib = sub.add_parser("library", help="Build `_library/` cross-sheet graph for a converted output folder.")
    p_lib.add_argument("output_dir", type=Path, help="Directory containing converted *.json drawing records.")

    p_mcp = sub.add_parser("mcp", help="Run read-only stdio MCP server over converted drawings & history.")
    p_mcp.add_argument("--out", type=Path, default=Path("_output"), help="Converted output directory.")
    p_mcp.add_argument("--history-dir", type=Path, default=Path("_history"), help="History directory.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "convert":
        target: Path = args.input_path
        if target.is_dir():
            pdfs = sorted(target.glob("*.pdf"))
        else:
            pdfs = [target]

        if not pdfs:
            print(f"No PDF files found at {target}", file=sys.stderr)
            return 1

        hist_dir = None if args.no_history else args.history_dir
        cde_meta = load_opencde_sidecar(args.opencde_meta) if args.opencde_meta else None
        llm_cfg = (
            {
                "base_url": args.llm_url,
                "model": args.llm_model,
                "api_key_env": args.llm_api_key_env,
            }
            if args.llm_assist
            else None
        )
        failed = 0
        for pdf in pdfs:
            try:
                doc, written = convert_pdf(
                    pdf,
                    out_dir=args.out,
                    backend=args.backend,
                    history_dir=hist_dir,
                    export_crops=args.crops,
                    open_cde_metadata=cde_meta,
                    llm_assist_config=llm_cfg,
                    generated_at=args.generated_at,
                    context_path=args.context,
                )
            except Exception as exc:  # one damaged drawing must not stop the others
                print(f"[ERROR] {pdf}: {type(exc).__name__}: {exc}", file=sys.stderr)
                failed += 1
                continue
            discrepancies = len(doc.observed_metadata.discrepancies)
            print(
                f"[OK] {pdf.name} -> {written['markdown'].name} & {written['json'].name} "
                f"(plan={doc.logical_plan_candidate}, backends={','.join(doc.quality_audit.backends_used)}, "
                f"discrepancies={discrepancies})"
            )
        if args.build_library and failed < len(pdfs):
            lib = build_library(args.out)
            print(f"[LIBRARY] {lib['library_dir']} ({lib['node_count']} nodes, {lib['edge_count']} edges)")
        if failed and len(pdfs) > 1:
            print(f"{failed} of {len(pdfs)} drawings could not be converted.", file=sys.stderr)
        return 1 if failed else 0

    if args.command == "history":
        rows = list_history(args.history_dir, logical_plan=args.plan)
        if args.as_json:
            print(json.dumps(rows, indent=2, ensure_ascii=False))
            return 0
        if not rows:
            print("No snapshots recorded yet.")
            return 0
        for row in rows:
            print(
                f"{row['logical_plan_candidate']} | {row['doc_id']} | {row['source_filename']} | "
                f"revs={row['observed_revisions']} | scales={row['observed_scales']} | {row['ingested_at']}"
            )
        return 0

    if args.command == "diff":
        result = diff_pdfs(args.pdf_a, args.pdf_b, backend=args.backend)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command == "library":
        lib = build_library(args.output_dir)
        print(json.dumps({"library_dir": lib["library_dir"], "node_count": lib["node_count"], "edge_count": lib["edge_count"]}, indent=2))
        return 0

    if args.command == "mcp":
        try:
            run_mcp_stdio(args.out, args.history_dir)
        except McpUnavailableError as exc:
            # One clear line instead of a traceback when the optional SDK is missing/wrong.
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        return 0

    return 1
