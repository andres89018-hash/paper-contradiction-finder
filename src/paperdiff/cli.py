"""Command-line interface for paper-contradiction-finder (`paperdiff`)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

from paperdiff import __version__
from paperdiff.analyzer import (
    export_evidence_csv,
    format_markdown_matrix,
    format_mermaid_contradiction_graph,
    scan_papers_directory,
)
from paperdiff.meta_stats import (
    compute_consensus_meter,
    compute_hedges_g,
    pool_effect_sizes,
)
from paperdiff.prompt_builder import build_adversarial_prompt


def _add_source_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("directory", help="Ruta a la carpeta con notas de papers.")
    subparser.add_argument(
        "--bibtex",
        action="append",
        default=[],
        metavar="FILE.bib",
        help="Archivo BibTeX adicional a ingerir (repetible).",
    )
    subparser.add_argument(
        "--ris",
        action="append",
        default=[],
        metavar="FILE.ris",
        help="Archivo RIS adicional a ingerir (repetible).",
    )
    subparser.add_argument(
        "--nbib",
        action="append",
        default=[],
        metavar="FILE.nbib",
        help="Archivo PubMed .nbib/.medline adicional a ingerir (repetible).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paperdiff",
        description="Escáner offline de claims cuantitativos, contradicciones y brechas metodológicas entre papers.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_p = subparsers.add_parser(
        "scan",
        help="Escanea una carpeta de resúmenes/notas de papers (.md/.txt/.bib/.ris/.nbib) y genera matriz comparativa.",
    )
    _add_source_args(scan_p)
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
    _add_source_args(prompt_p)

    cons_p = subparsers.add_parser(
        "consensus",
        help="Calcula el Consensus Meter ponderado por GRADE por tópico.",
    )
    _add_source_args(cons_p)
    cons_p.add_argument("--json", action="store_true", help="Imprime el resultado en formato JSON.")

    meta_p = subparsers.add_parser(
        "meta-calc",
        help="Calcula meta-análisis (efectos fijos y aleatorios DerSimonian-Laird, Q, tau², I²).",
    )
    meta_p.add_argument(
        "--effects",
        default=None,
        help="Lista separada por comas de pares effect:se (ej. '0.45:0.12,0.52:0.15,0.38:0.10').",
    )
    meta_p.add_argument(
        "--study",
        action="append",
        default=[],
        metavar="meanT,sdT,nT,meanC,sdC,nC",
        help="Estudio de dos grupos para calcular Hedges' g (repetible).",
    )
    meta_p.add_argument("--json", action="store_true", help="Imprime el resultado en formato JSON.")

    return parser


def _run_meta_calc(args: argparse.Namespace) -> int:
    effects: List[Tuple[float, float]] = []
    if args.effects:
        for item in args.effects.split(","):
            part = item.strip()
            if not part:
                continue
            if ":" not in part:
                raise ValueError(f"Formato inválido en --effects '{part}'; se esperaba effect:se")
            e_str, se_str = part.split(":", 1)
            effects.append((float(e_str), float(se_str)))
    for study_str in args.study or []:
        parts = [p.strip() for p in study_str.split(",")]
        if len(parts) != 6:
            raise ValueError(f"Formato inválido en --study '{study_str}'; se esperaban 6 valores")
        mt, st, nt, mc, sc, nc = (
            float(parts[0]),
            float(parts[1]),
            int(parts[2]),
            float(parts[3]),
            float(parts[4]),
            int(parts[5]),
        )
        effects.append(compute_hedges_g(mt, st, nt, mc, sc, nc))

    summary = pool_effect_sizes(effects)
    if args.json:
        print(json.dumps(summary.to_dict(), indent=2, ensure_ascii=False))
    else:
        lines = [
            f"# Meta-Analysis Summary (k={summary.k_studies})",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Fixed Effect (95% CI) | {summary.fixed_effect:.4f} ({summary.fixed_ci95[0]:.4f}, {summary.fixed_ci95[1]:.4f}) |",
            f"| Random Effect (95% CI) | {summary.random_effect:.4f} ({summary.random_ci95[0]:.4f}, {summary.random_ci95[1]:.4f}) |",
            f"| Cochrane's Q | {summary.cochrane_q:.4f} |",
            f"| tau² | {summary.tau_squared:.4f} |",
            f"| I² (%) | {summary.i_squared_pct:.2f}% ({summary.heterogeneity_level}) |",
        ]
        print("\n".join(lines))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "meta-calc":
        try:
            return _run_meta_calc(args)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    ref_files = list(getattr(args, "ris", None) or []) + list(getattr(args, "nbib", None) or [])
    try:
        report = scan_papers_directory(
            args.directory,
            bibtex_files=getattr(args, "bibtex", None),
            reference_files=ref_files or None,
        )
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

    if args.command == "consensus":
        by_topic: Dict[str, list] = {}
        for p in report.papers:
            by_topic.setdefault(p.topic, []).append(p)
        meters = [compute_consensus_meter(topic, grp) for topic, grp in by_topic.items()]
        if args.json:
            print(json.dumps([m.to_dict() for m in meters], indent=2, ensure_ascii=False))
        else:
            lines = [
                "| Topic | Papers | % Supporting | % Null | % Contradicting | Weighted Score | Verdict |",
                "|---|---|---|---|---|---|---|",
            ]
            for m in meters:
                lines.append(
                    f"| {m.topic} | {m.total_papers} | {m.supporting_pct:.1f}% | "
                    f"{m.null_pct:.1f}% | {m.contradicting_pct:.1f}% | "
                    f"{m.weighted_consensus_score:.3f} | {m.verdict} |"
                )
            print("\n".join(lines))
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
