"""Zero-dependency RIS and PubMed .nbib (MEDLINE) reference importers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List


@dataclass
class ImportedReference:
    ref_id: str
    title: str
    authors: str
    year: str
    doi: str
    abstract: str
    journal: str
    source_format: str

    def to_markdown_text(self) -> str:
        lines = [f"# {self.title or self.ref_id}"]
        if self.authors:
            lines.append(f"Author: {self.authors}")
        if self.year:
            lines.append(f"Year: {self.year}")
        if self.doi:
            lines.append(f"DOI: {self.doi}")
        if self.journal:
            lines.append(f"Journal: {self.journal}")
        lines.append("")
        lines.append(self.abstract)
        return "\n".join(lines).strip() + "\n"


_RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  - ?(.*)$")
_NBIB_LINE = re.compile(r"^([A-Z][A-Z0-9]{0,3})\s*- (.*)$")
_YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_DOI_RE = re.compile(r"(10\.\d{4,9}/\S+)")


def _year(value: str) -> str:
    m = _YEAR_RE.search(value)
    return m.group(1) if m else ""


def _build(rec: Dict[str, List[str]], idx: int, source: str, fmt: str) -> ImportedReference:
    def first(*keys: str) -> str:
        for k in keys:
            if rec.get(k):
                return rec[k][0].strip()
        return ""

    authors_list: List[str] = []
    for k in ("AU", "A1") if fmt == "ris" else ("FAU", "AU"):
        if rec.get(k):
            authors_list = rec[k]
            break
    doi = ""
    for k in ("DO", "LID", "AID"):
        for v in rec.get(k, []):
            if fmt == "nbib" and "[doi]" not in v.lower():
                continue
            m = _DOI_RE.search(v)
            if m:
                doi = m.group(1).rstrip(".,;")
                break
        if doi:
            break
    if fmt == "ris":
        abstract = first("AB", "N2")
        year = _year(first("PY", "Y1", "DA"))
        journal = first("JO", "JF", "T2")
        rid = first("ID")
    else:
        abstract = first("AB")
        year = _year(first("DP"))
        journal = first("JT", "TA")
        rid = ("PMID" + first("PMID")) if first("PMID") else ""
    return ImportedReference(
        ref_id=rid or f"{Path(source).stem}-{idx}",
        title=first("TI", "T1"),
        authors="; ".join(a.strip() for a in authors_list),
        year=year,
        doi=doi,
        abstract=abstract,
        journal=journal,
        source_format=fmt,
    )


def parse_ris_text(text: str, source_name: str = "corpus.ris") -> List[ImportedReference]:
    out: List[ImportedReference] = []
    rec: Dict[str, List[str]] = {}
    last = ""

    def flush() -> None:
        nonlocal rec, last
        if rec:
            out.append(_build(rec, len(out) + 1, source_name, "ris"))
        rec, last = {}, ""

    for raw in text.lstrip("\ufeff").splitlines():
        line = raw.rstrip()
        m = _RIS_LINE.match(line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            if tag == "ER":
                flush()
                continue
            if tag == "TY" and rec:
                flush()
            rec.setdefault(tag, []).append(val)
            last = tag
        elif line.strip() and last and rec.get(last):
            rec[last][-1] = (rec[last][-1] + " " + line.strip()).strip()
    flush()
    return out


def parse_nbib_text(text: str, source_name: str = "pubmed.nbib") -> List[ImportedReference]:
    out: List[ImportedReference] = []
    rec: Dict[str, List[str]] = {}
    last = ""

    def flush() -> None:
        nonlocal rec, last
        if rec:
            out.append(_build(rec, len(out) + 1, source_name, "nbib"))
        rec, last = {}, ""

    for raw in text.lstrip("\ufeff").splitlines():
        if not raw.strip():
            flush()
            continue
        m = _NBIB_LINE.match(raw) if not raw.startswith((" ", "\t")) else None
        if m:
            tag = m.group(1)
            if tag == "PMID" and "PMID" in rec:
                flush()
            rec.setdefault(tag, []).append(m.group(2).strip())
            last = tag
        elif last and rec.get(last):
            rec[last][-1] = (rec[last][-1] + " " + raw.strip()).strip()
    flush()
    return out


def load_reference_file(path: str | Path) -> List[ImportedReference]:
    p = Path(path)
    suffix = p.suffix.lower()
    text = p.read_text(encoding="utf-8", errors="replace")
    if suffix == ".ris":
        return parse_ris_text(text, p.name)
    if suffix in (".nbib", ".medline"):
        return parse_nbib_text(text, p.name)
    raise ValueError(f"Unsupported reference format: {suffix or p.name}")
