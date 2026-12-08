"""OncoImmunoRAG command-line entry point for research workflows."""

from __future__ import annotations

import argparse
import sys

from utils.config_loader import load_config
from utils.diagnostics import configure_console


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check local configuration without calling external services.")
    query = sub.add_parser("query", help="Summarize identified excerpts from the local index.")
    query.add_argument("question")
    args = parser.parse_args(argv)

    try:
        cfg = load_config()
        if args.command == "doctor":
            print("Configuration readable.")
            print(
                "API credential configured."
                if cfg.effective_openai_api_key()
                else "API credential missing; offline checks are still available."
            )
            return 0
        if not cfg.effective_openai_api_key():
            print("Set OPENAI_API_KEY before running a query.", file=sys.stderr)
            return 2
        from retrieval.query_engine import QueryEngine

        result = QueryEngine.from_config(cfg).query(args.question)
        print(result.answer)
        return 0
    except Exception as exc:
        # SDK errors can embed request/response bodies; print no raw payload.
        print(f"{args.command} failed ({type(exc).__name__}). Check local setup.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    configure_console()
    raise SystemExit(main())
