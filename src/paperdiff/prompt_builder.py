"""Adversarial scientific synthesis prompt builder for LLMs."""

from __future__ import annotations

from typing import List

from paperdiff.analyzer import ScanReport


def build_adversarial_prompt(report: ScanReport) -> str:
    """Generate an adversarial synthesis prompt grounded in extracted paper claims."""
    paper_lines: List[str] = []
    for idx, p in enumerate(report.papers, start=1):
        paper_lines.append(
            f"{idx}. {p.title} (`{p.file}`) | Tema: {p.topic} | Efecto: {p.effect_direction} "
            f"| n={p.max_n if p.max_n is not None else 'N/A'} "
            f"| %: {', '.join(p.percentages) if p.percentages else 'N/A'} "
            f"| p-values: {', '.join(p.p_values) if p.p_values else 'N/A'}"
        )

    contradiction_lines: List[str] = []
    for idx, c in enumerate(report.contradictions, start=1):
        contradiction_lines.append(f"{idx}. [{c.severity}] {c.kind} ({c.topic}): {c.detail}")

    papers_block = "\n".join(paper_lines) if paper_lines else "No se encontraron papers."
    contradictions_block = (
        "\n".join(contradiction_lines)
        if contradiction_lines
        else "No se detectaron contradicciones automáticas."
    )

    return (
        f"Eres un Revisor Científico Adversarial especializado en síntesis de literatura y metodología experimental. "
        f"Keyword de sesión: {report.keyword}.\n\n"
        f"REGLAS ESTRICTAS:\n"
        f"1. NO inventes citas, autores, DOIs ni cifras que no estén en el resumen suministrado.\n"
        f"2. Contrasta cada contradicción direccional identificando posibles variables confusoras "
        f"(población, dosis, duración, tamaño muestral n, diseño experimental, poder estadístico).\n"
        f"3. Señala qué estudio tiene mayor peso metodológico y por qué, sin asumir consenso donde hay desacuerdo.\n"
        f"4. Propón 1 experimento o criterio de desempate concreto para resolver la contradicción.\n\n"
        f"PAPERS EXTRAÍDOS ({report.papers_scanned}):\n"
        f"{papers_block}\n\n"
        f"CONTRADICCIONES Y BRECHAS DETECTADAS OFFLINE:\n"
        f"{contradictions_block}\n\n"
        f"SALIDA ESPERADA:\n"
        f"1. Tabla de desacuerdos clave y posibles explicaciones metodológicas.\n"
        f"2. Evaluación de sesgos y limitaciones por estudio.\n"
        f"3. Conclusión honesta: qué está respaldado, qué sigue abierto y qué experimento faltaría.\n"
    )
