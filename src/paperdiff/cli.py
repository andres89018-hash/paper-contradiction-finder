"""Command-line interface for paper-contradiction-finder (`paperdiff`)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import List, Optional

from paperdiff import __version__
from paperdiff.analyzer import (
    export_evidence_csv,
    format_markdown_matrix,
    format_mermaid_contradiction_graph,
    scan_papers_directory,
)
from paperdiff.prompt_builder import build_adversarial_prompt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paperdiff",
        description="Escáner offline de claims cuantitativos, contradicciones y brechas metodológicas entre papers.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_p = subparsers.add_parser(
        "scan",
        help="Escanea una carpeta de resúmenes/notas de papers (.md/.txt/.bib) y genera matriz comparativa.",
    )
    scan_p.add_argument("directory", help="Ruta a la carpeta con notas de papers.")
    scan_p.add_argument(
        "--bibtex",
        action="append",
        default=[],
        metavar="FILE.bib",
        help="Archivo BibTeX adicional a ingerir (repetible).",
    )
    scan_p.add_argument("--json", action="store_true", help="Imprime el resultado en formato JSON.")
    scan_p.add_argument(
        "--report",
        default=None,
        metavar="OUT.md",
        help="Exporta la matriz comparativa en Markdown a OUT.md.",
    )
    scan_p.add_argument(
        "--csv",
        default=None,
        metavar="OUT.csv",
        help="Exporta la matriz sistemática de evidencia en CSV a OUT.csv.",
    )
    scan_p.add_argument(
        "--graph",
        action="store_true",
        help="Incluye grafo Mermaid de contradicciones detectadas en la salida Markdown.",
    )
    scan_p.add_argument(
        "--fail-on-contradiction",
        action="store_true",
        help="Devuelve codigo de salida 2 si se detectan contradicciones direccionales.",
    )

    prompt_p = subparsers.add_parser(
        "prompt",
        help="Genera un prompt de síntesis adversarial para revisión profunda en LLM.",
    )
    prompt_p.add_argument("directory", help="Ruta a la carpeta con notas de papers.")
    prompt_p.add_argument(
        "--bibtex",
        action="append",
        default=[],
        metavar="FILE.bib",
        help="Archivo BibTeX adicional a ingerir (repetible).",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = scan_papers_directory(args.directory, bibtex_files=getattr(args, "bibtex", None))
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.command == "scan":
        md = format_markdown_matrix(report)
        if args.graph:
            md += "\n## Grafo de Contradicciones\n\n" + format_mermaid_contradiction_graph(report)
        if args.report:
            out_path = Path(args.report)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(md, encoding="utf-8")
        if args.csv:
            csv_path = Path(args.csv)
            csv_path.parent.mkdir(parents=True, exist_ok=True)
            csv_path.write_text(export_evidence_csv(report), encoding="utf-8")

        if args.json:
            print(report.to_json())
        else:
            print(md, end="")
        if args.fail_on_contradiction and report.contradictions_count > 0:
            return 2
        return 0

    if args.command == "prompt":
        print(build_adversarial_prompt(report), end="")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
