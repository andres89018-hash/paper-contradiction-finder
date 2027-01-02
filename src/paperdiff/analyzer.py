"""Offline quantitative claim extractor, BibTeX parser, methodological weighting, contradiction detector, and Markdown/JSON/CSV exporter."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
import io
import json
from pathlib import Path
import re
import unicodedata
from typing import Dict, List, Literal, Optional, Sequence, Tuple

EffectDirection = Literal["POSITIVE", "NEGATIVE", "NULL", "UNCLEAR"]
StudyDesign = Literal[
    "meta-analysis",
    "systematic review",
    "rct",
    "cohort",
    "observational",
    "in vitro/animal",
    "preprint",
    "unknown",
]
ConflictSubtype = Literal[
    "DIRECT_CONTRADICTION",
    "UNDERPOWERED_NULL",
    "MODERATOR_DIVERGENCE",
    "SAMPLE_SIZE_DISPARITY",
]

_TOPIC_RE = re.compile(r"^(?:tema|topic|subject)\s*:\s*([^.;\n]+)", re.IGNORECASE | re.MULTILINE)
_INLINE_TOPIC_RE = re.compile(r"\b(?:tema|topic|subject)\s*:\s*([^.;\n]+)", re.IGNORECASE)
_HEADING_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_PERCENT_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)?%")
_SAMPLE_N_RE = re.compile(r"\bn\s*=\s*(\d[\d,.]*)\b", re.IGNORECASE)
_PVALUE_RE = re.compile(r"\bp\s*([<>=≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-\d+)\b", re.IGNORECASE)

_DOSE_RE = re.compile(
    r"\b(\d+(?:[.,]\d+)?\s*(?:mg|g|mcg|ug|ml|iu)(?:\s*/\s*(?:day|dia|kg|d))?)\b",
    re.IGNORECASE,
)
_POPULATION_RE = re.compile(
    r"\b(elderly|older\s+adults|adultos\s+mayores|athletes|atletas|adolescents|adolescentes|"
    r"children|ninos|students|estudiantes|vegetarians|vegetarianos|patients|pacientes|"
    r"sedentary|sedentarios|healthy\s+adults|adultos\s+sanos|women|mujeres|men|hombres)\b",
    re.IGNORECASE,
)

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

_DESIGN_PATTERNS: Tuple[Tuple[StudyDesign, re.Pattern[str]], ...] = (
    ("meta-analysis", re.compile(r"\b(?:meta[-\s]?analysis|meta[-\s]?analisis|metaanalisis)\b", re.IGNORECASE)),
    ("systematic review", re.compile(r"\b(?:systematic\s+review|revision\s+sistematica)\b", re.IGNORECASE)),
    (
        "rct",
        re.compile(
            r"\b(?:rct|randomized\s+controlled\s+trial|randomized|randomised|"
            r"ensayo\s+clinico\s+aleatorizado|aleatorizado|double[-\s]blind|doble\s+ciego)\b",
            re.IGNORECASE,
        ),
    ),
    ("cohort", re.compile(r"\b(?:cohort|cohorte|prospective|prospectivo|longitudinal)\b", re.IGNORECASE)),
    (
        "observational",
        re.compile(
            r"\b(?:observational|observacional|cross[-\s]sectional|transversal|"
            r"case[-\s]control|caso[-\s]control|retrospective|retrospectivo)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "in vitro/animal",
        re.compile(
            r"\b(?:in\s+vitro|in\s+vivo|animal\s+model|animal|mice|rats|murine|"
            r"ratones|ratas|cell\s+line|preclinical|preclinico)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "preprint",
        re.compile(
            r"\b(?:preprint|biorxiv|medrxiv|arxiv|not\s+peer[-\s]reviewed|sin\s+revision\s+por\s+pares)\b",
            re.IGNORECASE,
        ),
    ),
)

_DESIGN_BASE_WEIGHT: Dict[StudyDesign, float] = {
    "meta-analysis": 0.90,
    "systematic review": 0.80,
    "rct": 0.75,
    "cohort": 0.55,
    "observational": 0.45,
    "in vitro/animal": 0.25,
    "preprint": 0.30,
    "unknown": 0.40,
}

_BIB_ENTRY_START_RE = re.compile(r"@([a-zA-Z]+)\s*\{\s*([^,\s]+)\s*,")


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
    study_design: StudyDesign = "unknown"
    evidence_weight: float = 0.0
    doses: List[str] = field(default_factory=list)
    populations: List[str] = field(default_factory=list)
    author: str = ""
    year: str = ""
    doi: str = ""
    source_format: str = "markdown"
    citation_key: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ContradictionFinding:
    topic: str
    kind: Literal["DIRECTIONAL_CONTRADICTION", "SAMPLE_SIZE_DISPARITY"]
    severity: Literal["HIGH", "MEDIUM"]
    papers: List[str]
    detail: str
    subtype: ConflictSubtype = "DIRECT_CONTRADICTION"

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


def _detect_study_design(norm_text: str) -> StudyDesign:
    for design, pattern in _DESIGN_PATTERNS:
        if pattern.search(norm_text):
            return design
    return "unknown"


def _compute_evidence_weight(
    design: StudyDesign,
    max_n: Optional[int],
    min_p_value: Optional[float],
) -> float:
    score = _DESIGN_BASE_WEIGHT.get(design, 0.40)
    if max_n is None:
        score -= 0.10
    elif max_n >= 500:
        score += 0.10
    elif max_n >= 100:
        score += 0.05
    elif max_n < 30:
        score -= 0.15

    if min_p_value is None:
        score -= 0.05
    elif min_p_value < 0.05:
        score += 0.05

    return round(max(0.0, min(1.0, score)), 2)


def _extract_moderators(norm_text: str) -> Tuple[List[str], List[str]]:
    doses = list(dict.fromkeys(re.sub(r"\s+", "", d.lower()) for d in _DOSE_RE.findall(norm_text)))
    populations = list(dict.fromkeys(re.sub(r"\s+", " ", p.lower().strip()) for p in _POPULATION_RE.findall(norm_text)))
    return doses, populations


def _clean_bib_value(raw: str) -> str:
    val = raw.strip()
    if (val.startswith("{") and val.endswith("}")) or (val.startswith('"') and val.endswith('"')):
        val = val[1:-1].strip()
    val = re.sub(r"[{}]", "", val)
    return re.sub(r"\s+", " ", val).strip()


def _parse_bib_fields(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        key_start = i
        while i < n and (body[i].isalnum() or body[i] in "_-"):
            i += 1
        key = body[key_start:i].strip().lower()
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n or body[i] != "=":
            while i < n and body[i] != ",":
                i += 1
            continue
        i += 1  # skip '='
        while i < n and body[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if body[i] == "{":
            depth = 1
            val_start = i
            i += 1
            while i < n and depth > 0:
                if body[i] == "{":
                    depth += 1
                elif body[i] == "}":
                    depth -= 1
                i += 1
            raw_val = body[val_start:i]
        elif body[i] == '"':
            val_start = i
            i += 1
            while i < n:
                if body[i] == '"' and body[i - 1] != "\\":
                    i += 1
                    break
                i += 1
            raw_val = body[val_start:i]
        else:
            val_start = i
            while i < n and body[i] not in ",\r\n}":
                i += 1
            raw_val = body[val_start:i]
        if key:
            fields[key] = _clean_bib_value(raw_val)
    return fields


def parse_bibtex_entries(bib_text: str) -> List[Dict[str, str]]:
    """Parse BibTeX entries (@article, @inproceedings, etc.) using Python stdlib only."""
    entries: List[Dict[str, str]] = []
    pos = 0
    length = len(bib_text)
    while pos < length:
        m = _BIB_ENTRY_START_RE.search(bib_text, pos)
        if not m:
            break
        entry_type = m.group(1).lower()
        citation_key = m.group(2).strip()
        if entry_type in {"comment", "preamble", "string"}:
            pos = m.end()
            continue

        brace_start = bib_text.find("{", m.start())
        depth = 1
        i = brace_start + 1
        while i < length and depth > 0:
            if bib_text[i] == "{":
                depth += 1
            elif bib_text[i] == "}":
                depth -= 1
            i += 1
        body = bib_text[m.end() : i - 1] if depth == 0 else bib_text[m.end() :]
        fields = _parse_bib_fields(body)
        fields["entry_type"] = entry_type
        fields["key"] = citation_key
        entries.append(fields)
        pos = i
    return entries


def analyze_paper(
    text: str,
    file_label: str,
    *,
    author: str = "",
    year: str = "",
    doi: str = "",
    source_format: str = "markdown",
    citation_key: str = "",
    fallback_title: Optional[str] = None,
    fallback_topic: Optional[str] = None,
) -> PaperSummary:
    """Extract title, topic, sample sizes, percentages, p-values, design, weight, and effect direction."""
    heading_m = _HEADING_RE.search(text)
    if heading_m:
        title = heading_m.group(1).strip()
    elif fallback_title:
        title = fallback_title.strip()
    else:
        title = file_label

    topic_m = _TOPIC_RE.search(text) or _INLINE_TOPIC_RE.search(text)
    if topic_m:
        topic = topic_m.group(1).strip()
    elif fallback_topic:
        topic = fallback_topic.strip()
    else:
        topic = "general"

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
    study_design = _detect_study_design(norm_text)
    max_n = max(sample_sizes) if sample_sizes else None
    min_p = min(p_floats) if p_floats else None
    evidence_weight = _compute_evidence_weight(study_design, max_n, min_p)
    doses, populations = _extract_moderators(norm_text)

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
        max_n=max_n,
        percentages=percentages,
        p_values=p_values_str,
        min_p_value=min_p,
        effect_direction=direction,
        methodological_flags=flags,
        study_design=study_design,
        evidence_weight=evidence_weight,
        doses=doses,
        populations=populations,
        author=author,
        year=year,
        doi=doi,
        source_format=source_format,
        citation_key=citation_key,
    )


def analyze_bibtex_file(path: str | Path, label_prefix: Optional[str] = None) -> List[PaperSummary]:
    """Parse a .bib file and return PaperSummary items for each entry."""
    bib_path = Path(path)
    if not bib_path.exists():
        raise FileNotFoundError(f"No se encontró el archivo BibTeX: {path}")
    if not bib_path.is_file():
        raise ValueError(f"La ruta BibTeX no es un archivo válido: {path}")

    prefix = label_prefix if label_prefix is not None else bib_path.name
    bib_text = bib_path.read_text(encoding="utf-8", errors="replace")
    entries = parse_bibtex_entries(bib_text)
    summaries: List[PaperSummary] = []

    for entry in entries:
        key = entry.get("key", "unknown")
        title = entry.get("title", key)
        keywords = entry.get("keywords", "")
        fallback_topic = keywords.split(",")[0].strip() if keywords else None
        text_parts = [f"# {title}"]
        for field_name in ("abstract", "annote", "note"):
            val = entry.get(field_name)
            if val:
                text_parts.append(val)
        combined = "\n".join(text_parts) + "\n"
        summaries.append(
            analyze_paper(
                combined,
                file_label=f"{prefix}#{key}",
                author=entry.get("author", ""),
                year=entry.get("year", ""),
                doi=entry.get("doi", ""),
                source_format="bibtex",
                citation_key=key,
                fallback_title=title,
                fallback_topic=fallback_topic,
            )
        )
    return summaries


def _has_moderator_divergence(group_a: Sequence[PaperSummary], group_b: Sequence[PaperSummary]) -> Optional[str]:
    doses_a = {d for p in group_a for d in p.doses}
    doses_b = {d for p in group_b for d in p.doses}
    pops_a = {pop for p in group_a for pop in p.populations}
    pops_b = {pop for p in group_b for pop in p.populations}

    reasons: List[str] = []
    if doses_a and doses_b and doses_a.isdisjoint(doses_b):
        reasons.append(f"dosis ({', '.join(sorted(doses_a))} vs {', '.join(sorted(doses_b))})")
    if pops_a and pops_b and pops_a.isdisjoint(pops_b):
        reasons.append(f"poblaciones ({', '.join(sorted(pops_a))} vs {', '.join(sorted(pops_b))})")
    return "; ".join(reasons) if reasons else None


def _classify_conflict_subtype(
    primary_papers: Sequence[PaperSummary],
    opposing_papers: Sequence[PaperSummary],
    *,
    is_null_opposition: bool,
) -> Tuple[ConflictSubtype, str]:
    if is_null_opposition:
        underpowered_null = any(p.max_n is not None and p.max_n < 35 for p in opposing_papers)
        strong_primary = any(
            (p.max_n is not None and p.max_n >= 100) or p.study_design in ("rct", "meta-analysis")
            for p in primary_papers
        )
        if underpowered_null and strong_primary:
            return (
                "UNDERPOWERED_NULL",
                "Estudio nulo con baja potencia (n < 35) frente a evidencia con n >= 100 o diseño RCT/meta-análisis.",
            )

    mod_reason = _has_moderator_divergence(primary_papers, opposing_papers)
    if mod_reason:
        return ("MODERATOR_DIVERGENCE", f"Divergencia de moderadores explícitos: {mod_reason}.")

    return ("DIRECT_CONTRADICTION", "")


from paperdiff.importers import load_reference_file


def analyze_reference_file(ref_path: str | Path, label_prefix: str = "") -> List[PaperSummary]:
    """Load a .ris, .nbib, or .medline file and analyze each reference entry."""
    path = Path(ref_path)
    prefix = label_prefix or path.name
    summaries: List[PaperSummary] = []
    for ref in load_reference_file(path):
        label = f"{prefix}#{ref.ref_id}"
        summaries.append(analyze_paper(ref.to_markdown_text(), file_label=label, source_format=ref.source_format))
    return summaries


def scan_papers_directory(
    directory: str | Path,
    bibtex_files: Optional[Sequence[str | Path]] = None,
    reference_files: Optional[Sequence[str | Path]] = None,
) -> ScanReport:
    """Scan all .md, .txt, .bib, .ris, .nbib, and .medline files in a directory (plus optional extra files) and detect contradictions & gaps."""
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"No se encontró la carpeta de papers: {directory}")
    if not root.is_dir():
        raise NotADirectoryError(f"La ruta no es una carpeta válida: {directory}")

    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".bib", ".ris", ".nbib", ".medline"}
    )

    papers: List[PaperSummary] = []
    for fpath in files:
        rel = fpath.relative_to(root).as_posix()
        suffix = fpath.suffix.lower()
        if suffix == ".bib":
            papers.extend(analyze_bibtex_file(fpath, label_prefix=rel))
        elif suffix in {".ris", ".nbib", ".medline"}:
            papers.extend(analyze_reference_file(fpath, label_prefix=rel))
        else:
            text = fpath.read_text(encoding="utf-8", errors="replace")
            papers.append(analyze_paper(text, file_label=rel, source_format=suffix.lstrip(".")))

    if bibtex_files:
        for bib in bibtex_files:
            papers.extend(analyze_bibtex_file(bib))

    if reference_files:
        for ref_file in reference_files:
            papers.extend(analyze_reference_file(ref_file))

    # Group by normalized topic
    by_topic: Dict[str, List[PaperSummary]] = {}
    for p in papers:
        key = _normalize(p.topic)
        by_topic.setdefault(key, []).append(p)

    contradictions: List[ContradictionFinding] = []
    for _topic_key, group in by_topic.items():
        if len(group) < 2:
            continue
        display_topic = group[0].topic

        # 1. Directional contradictions
        pos_papers = [p for p in group if p.effect_direction == "POSITIVE"]
        neg_papers = [p for p in group if p.effect_direction == "NEGATIVE"]
        null_papers = [p for p in group if p.effect_direction == "NULL"]

        if pos_papers and neg_papers:
            subtype, note = _classify_conflict_subtype(pos_papers, neg_papers, is_null_opposition=False)
            detail = (
                f"Contradicción directa: {', '.join(p.file for p in pos_papers)} reporta efecto POSITIVE, "
                f"mientras {', '.join(p.file for p in neg_papers)} reporta efecto NEGATIVE."
            )
            if note:
                detail += f" {note}"
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in pos_papers + neg_papers],
                    detail=detail,
                    subtype=subtype,
                )
            )
        if pos_papers and null_papers:
            subtype, note = _classify_conflict_subtype(pos_papers, null_papers, is_null_opposition=True)
            detail = (
                f"Contradicción de significancia/efecto: {', '.join(p.file for p in pos_papers)} reporta efecto POSITIVE, "
                f"mientras {', '.join(p.file for p in null_papers)} reporta efecto NULL."
            )
            if note:
                detail += f" {note}"
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in pos_papers + null_papers],
                    detail=detail,
                    subtype=subtype,
                )
            )
        if neg_papers and null_papers:
            subtype, note = _classify_conflict_subtype(neg_papers, null_papers, is_null_opposition=True)
            detail = (
                f"Contradicción de significancia/efecto: {', '.join(p.file for p in neg_papers)} reporta efecto NEGATIVE, "
                f"mientras {', '.join(p.file for p in null_papers)} reporta efecto NULL."
            )
            if note:
                detail += f" {note}"
            contradictions.append(
                ContradictionFinding(
                    topic=display_topic,
                    kind="DIRECTIONAL_CONTRADICTION",
                    severity="HIGH",
                    papers=[p.file for p in neg_papers + null_papers],
                    detail=detail,
                    subtype=subtype,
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
                        subtype="SAMPLE_SIZE_DISPARITY",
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
        "# Reporte de Contradicciones y Brechas entre Papers (`PAPER`)",
        "",
        f"- **Carpeta:** `{report.directory}`",
        f"- **Papers escaneados:** {report.papers_scanned} | **Contradicciones direccionales:** {report.contradictions_count} | **Brechas metodológicas:** {report.gaps_count}",
        "",
        "## Matriz de Claims Cuantitativos",
        "",
        "| Archivo | Tema | Efecto | Diseño | Peso | n | Porcentajes | p-values | Alertas Metodológicas |",
        "|---|---|---|---|---:|---:|---|---|---|",
    ]

    for p in report.papers:
        n_str = str(p.max_n) if p.max_n is not None else "—"
        pct_str = ", ".join(p.percentages) if p.percentages else "—"
        pv_str = ", ".join(p.p_values) if p.p_values else "—"
        flags_str = "; ".join(p.methodological_flags) if p.methodological_flags else "OK"
        lines.append(
            f"| `{p.file}` | {p.topic} | `{p.effect_direction}` | `{p.study_design}` | {p.evidence_weight:.2f} | {n_str} | {pct_str} | {pv_str} | {flags_str} |"
        )

    lines.append("")
    lines.append("## Contradicciones y Brechas Detectadas")
    lines.append("")
    if report.contradictions:
        for idx, c in enumerate(report.contradictions, start=1):
            lines.append(f"{idx}. **[{c.severity}] {c.kind} ({c.subtype})** (`{c.topic}`): {c.detail}")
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


def export_evidence_csv(report: ScanReport) -> str:
    """Export systematic evidence matrix as RFC 4180 CSV (stdlib only)."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow([
        "paper",
        "title",
        "topic",
        "author",
        "year",
        "doi",
        "design",
        "n",
        "evidence_weight",
        "effect_direction",
        "percentages",
        "p_values",
        "claims",
        "methodological_flags",
        "conflicts",
    ])

    for p in report.papers:
        claims_parts = [p.effect_direction]
        if p.percentages:
            claims_parts.append("pct=" + ";".join(p.percentages))
        if p.p_values:
            claims_parts.append("p=" + ";".join(p.p_values))
        claims = " | ".join(claims_parts)

        paper_conflicts = [
            f"{c.kind}:{c.subtype}"
            for c in report.contradictions
            if p.file in c.papers
        ]

        writer.writerow([
            p.file,
            p.title,
            p.topic,
            p.author,
            p.year,
            p.doi,
            p.study_design,
            p.max_n if p.max_n is not None else "",
            f"{p.evidence_weight:.2f}",
            p.effect_direction,
            "; ".join(p.percentages),
            "; ".join(p.p_values),
            claims,
            "; ".join(p.methodological_flags),
            "; ".join(paper_conflicts),
        ])

    return buf.getvalue()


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
