"""Offline quantitative claim extractor, contradiction detector, and Markdown/JSON exporter."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
import unicodedata
from typing import Dict, List, Literal, Optional

EffectDirection = Literal["POSITIVE", "NEGATIVE", "NULL", "UNCLEAR"]

_TOPIC_RE = re.compile(r"^(?:tema|topic|subject)\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_HEADING_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_PERCENT_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)?%")
_SAMPLE_N_RE = re.compile(r"\bn\s*=\s*(\d[\d,.]*)\b", re.IGNORECASE)
_PVALUE_RE = re.compile(r"\bp\s*([<>=≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-\d+)\b", re.IGNORECASE)

_NULL_EFFECT_RE = re.compile(
    r"\b(?:no\s+se\s+encontro\s+diferencia|efecto\s+nulo|sin\s+diferencia\s+significativa|"
    r"no\s+significant\s+difference|null\s+effect|no\s+effect|statistically\s+insignificant)\b",
    re.IGNORECASE,
)
_NEGATIVE_EFFECT_RE = re.compile(
    r"\b(?:redujo\s+el\s+rendimiento|empeoro|efecto\s+negativo|disminuyo\s+significativamente|"
    r"worsened|negative\s+effect|impaired|harmful|adverse\s+effect|decreased\s+performance)\b",
    re.IGNORECASE,
)
_POSITIVE_EFFECT_RE = re.compile(
    r"\b(?:mejoro|aumento|incremento|efecto\s+positivo|beneficio\s+positivo|redujo\s+(?:el\s+riesgo|la\s+mortalidad|los\s+errores)|"
    r"improved|increased|positive\s+effect|significant\s+benefit|enhanced|reduced\s+risk)\b",
    re.IGNORECASE,
)


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _normalize(text: str) -> str:
    return _strip_accents(text).lower()


@dataclass
class PaperSummary:
    file: str
    title: str
    topic: str
    sample_sizes: List[int] = field(default_factory=list)
    max_n: Optional[int] = None
    percentages: List[str] = field(default_factory=list)
    p_values: List[str] = field(default_factory=list)
    min_p_value: Optional[float] = None
    effect_direction: EffectDirection = "UNCLEAR"
    methodological_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ContradictionFinding:
    topic: str
    kind: Literal["DIRECTIONAL_CONTRADICTION", "SAMPLE_SIZE_DISPARITY"]
    severity: Literal["HIGH", "MEDIUM"]
    papers: List[str]
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScanReport:
    directory: str
    keyword: str
    papers_scanned: int
    contradictions_count: int
    gaps_count: int
    papers: List[PaperSummary] = field(default_factory=list)
    contradictions: List[ContradictionFinding] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "directory": self.directory,
            "keyword": self.keyword,
            "papers_scanned": self.papers_scanned,
            "contradictions_count": self.contradictions_count,
            "gaps_count": self.gaps_count,
            "papers": [p.to_dict() for p in self.papers],
            "contradictions": [c.to_dict() for c in self.contradictions],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def _parse_int(num_str: str) -> Optional[int]:
    digits = re.sub(r"[,.]", "", num_str)
    return int(digits) if digits.isdigit() else None


def _detect_effect_direction(norm_text: str) -> EffectDirection:
    if _NULL_EFFECT_RE.search(norm_text):
        return "NULL"
    neg = bool(_NEGATIVE_EFFECT_RE.search(norm_text))
    pos = bool(_POSITIVE_EFFECT_RE.search(norm_text))
    if neg and not pos:
        return "NEGATIVE"
    if pos and not neg:
        return "POSITIVE"
    if pos and neg:
        return "UNCLEAR"
    return "UNCLEAR"


def analyze_paper(text: str, file_label: str) -> PaperSummary:
    """Extract title, topic, sample sizes, percentages, p-values, and effect direction."""
    heading_m = _HEADING_RE.search(text)
    title = heading_m.group(1).strip() if heading_m else file_label

    topic_m = _TOPIC_RE.search(text)
    topic = topic_m.group(1).strip() if topic_m else "general"

    sample_sizes: List[int] = []
    for m in _SAMPLE_N_RE.findall(text):
        val = _parse_int(m)
        if val is not None:
            sample_sizes.append(val)

    percentages = list(dict.fromkeys(_PERCENT_RE.findall(text)))

    p_values_str: List[str] = []
    p_floats: List[float] = []
    for op, num in _PVALUE_RE.findall(text):
        p_values_str.append(f"p {op} {num}")
        try:
            p_floats.append(float(num))
        except ValueError:
            pass

    norm_text = _normalize(text)
    direction = _detect_effect_direction(norm_text)

    flags: List[str] = []
    if not sample_sizes:
        flags.append("Falta tamaño de muestra explícito (n=)")
    elif max(sample_sizes) < 30:
        flags.append(f"Muestra pequeña (n={max(sample_sizes)} < 30)")
    if not p_values_str:
        flags.append("Falta p-value explícito")
    elif min(p_floats) >= 0.05 and direction in ("POSITIVE", "NEGATIVE"):
        flags.append(f"Reporta efecto {direction} con p >= 0.05 ({p_values_str[0]})")

    return PaperSummary(
        file=file_label,
        title=title,
        topic=topic,
        sample_sizes=sample_sizes,
        max_n=max(sample_sizes) if sample_sizes else None,
        percentages=percentages,
        p_values=p_values_str,
        min_p_value=min(p_floats) if p_floats else None,
        effect_direction=direction,
        methodological_flags=flags,
    )


def scan_papers_directory(directory: str | Path) -> ScanReport:
    """Scan all .md and .txt paper notes in a directory and detect contradictions & gaps."""
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"No se encontró la carpeta de papers: {directory}")
    if not root.is_dir():
        raise NotADirectoryError(f"La ruta no es una carpeta válida: {directory}")

    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in {".md", ".txt"}
    )

    papers: List[PaperSummary] = []
    for fpath in files:
        text = fpath.read_text(encoding="utf-8", errors="replace")
        rel = fpath.relative_to(root).as_posix()
        papers.append(analyze_paper(text, file_label=rel))

    # Group by normalized topic
    by_topic: Dict[str, List[PaperSummary]] = {}
    for p in papers:
        key = _normalize(p.topic)
        by_topic.setdefault(key, []).append(p)

    contradictions: List[ContradictionFinding] = []
    for topic_key, group in by_topic.items():
        if len(group) < 2:
            continue
        display_topic = group[0].topic

        # 1. Directional contradictions
        pos_papers = [p for p in group if p.effect_direction == "POSITIVE"]
        neg_papers = [p for p in group if p.effect_direction == "NEGATIVE"]
        null_papers = [p for p in group if p.effect_direction == "NULL"]

        if pos_papers and neg_papers:
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in pos_papers + neg_papers],
                    detail=(
                        f"Contradicción directa: {', '.join(p.file for p in pos_papers)} reporta efecto POSITIVE, "
                        f"mientras {', '.join(p.file for p in neg_papers)} reporta efecto NEGATIVE."
                    ),
                )
            )
        if pos_papers and null_papers:
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in pos_papers + null_papers],
                    detail=(
                        f"Contradicción de significancia/efecto: {', '.join(p.file for p in pos_papers)} reporta efecto POSITIVE, "
                        f"mientras {', '.join(p.file for p in null_papers)} reporta efecto NULL."
                    ),
                )
            )
        if neg_papers and null_papers:
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in neg_papers + null_papers],
                    detail=(
                        f"Contradicción de significancia/efecto: {', '.join(p.file for p in neg_papers)} reporta efecto NEGATIVE, "
                        f"mientras {', '.join(p.file for p in null_papers)} reporta efecto NULL."
                    ),
                )
            )

        # 2. Sample size disparity >= 5x
        with_n = [p for p in group if p.max_n is not None and p.max_n > 0]
        if len(with_n) >= 2:
            smallest = min(with_n, key=lambda x: x.max_n or 0)
            largest = max(with_n, key=lambda x: x.max_n or 0)
            if smallest.max_n and largest.max_n and (largest.max_n / smallest.max_n) >= 5.0:
                ratio = round(largest.max_n / smallest.max_n, 1)
                contradictions.append(
                    ContradictionFinding(
                        topic=display_topic,
                        kind="SAMPLE_SIZE_DISPARITY",
                        severity="MEDIUM",
                        papers=[smallest.file, largest.file],
                        detail=(
                            f"Brecha fuerte de tamaño muestral ({ratio}x): {smallest.file} (n={smallest.max_n}) "
                            f"vs {largest.file} (n={largest.max_n})."
                        ),
                    )
                )

    dir_contradictions = sum(1 for c in contradictions if c.kind == "DIRECTIONAL_CONTRADICTION")
    gaps = sum(1 for c in contradictions if c.kind == "SAMPLE_SIZE_DISPARITY") + sum(
        len(p.methodological_flags) for p in papers
    )

    return ScanReport(
        directory=root.as_posix(),
        keyword="PAPER",
        papers_scanned=len(papers),
        contradictions_count=dir_contradictions,
        gaps_count=gaps,
        papers=papers,
        contradictions=contradictions,
    )


def format_markdown_matrix(report: ScanReport) -> str:
    """Render comparative matrix and detected contradictions/gaps in Markdown."""
    lines: List[str] = [
        f"# Matriz Comparativa de Papers ({report.keyword})",
        f"- **Carpeta:** `{report.directory}`",
        f"- **Papers escaneados:** {report.papers_scanned} | **Contradicciones direccionales:** {report.contradictions_count} | **Brechas metodológicas:** {report.gaps_count}",
        "",
        "## Matriz de Claims Cuantitativos",
        "",
        "| Archivo | Tema | Efecto | n | Porcentajes | p-values | Alertas Metodológicas |",
        "|---|---|---|---:|---|---|---|",
    ]

    for p in report.papers:
        n_str = str(p.max_n) if p.max_n is not None else "—"
        pct_str = ", ".join(p.percentages) if p.percentages else "—"
        pv_str = ", ".join(p.p_values) if p.p_values else "—"
        flags_str = "; ".join(p.methodological_flags) if p.methodological_flags else "OK"
        lines.append(
            f"| `{p.file}` | {p.topic} | `{p.effect_direction}` | {n_str} | {pct_str} | {pv_str} | {flags_str} |"
        )

    lines.append("")
    lines.append("## Contradicciones y Brechas Detectadas")
    lines.append("")
    if report.contradictions:
        for idx, c in enumerate(report.contradictions, start=1):
            lines.append(f"{idx}. **[{c.severity}] {c.kind}** (`{c.topic}`): {c.detail}")
    else:
        lines.append("No se detectaron contradicciones direccionales ni disparidades severas de muestra.")

    lines.extend([
        "",
        "## Limitaciones y Falsos Positivos Conocidos",
        "",
        "- El detector offline clasifica polaridad por reglas léxicas; estudios con subgrupos mixtos pueden marcarse como `UNCLEAR`.",
        "- Una disparidad muestral >= 5x no invalida automáticamente un piloto bien diseñado, pero sí exige revisar potencia estadística antes de citarlo.",
    ])

    return "\n".join(lines) + "\n"


def format_mermaid_contradiction_graph(report: ScanReport) -> str:
    """Render a deterministic Mermaid flowchart of papers and detected contradictions."""
    lines: List[str] = ["```mermaid", "flowchart LR"]
    id_map: Dict[str, str] = {}
    for idx, p in enumerate(report.papers, start=1):
        nid = f"P{idx}"
        id_map[p.file] = nid
        label = f"{p.file} ({p.effect_direction}, n={p.max_n or '?'})"
        safe_label = label.replace('"', "'")
        lines.append(f'    {nid}["{safe_label}"]')

    for c in report.contradictions:
        if len(c.papers) >= 2:
            src = id_map.get(c.papers[0])
            dst = id_map.get(c.papers[1])
            if src and dst:
                edge = "CONTRADICTS" if c.kind == "DIRECTIONAL_CONTRADICTION" else "SAMPLE_GAP"
                lines.append(f"    {src} <-->|{edge}| {dst}")

    lines.append("```")
    return "\n".join(lines) + "\n"
