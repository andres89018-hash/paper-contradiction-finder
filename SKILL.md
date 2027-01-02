---
name: paperdiff
description: "ES: Audita literatura científica (.md, .bib, Zotero .ris, PubMed .nbib) para extraer muestras n=, p-values, contradicciones direccionales, consenso GRADE y meta-análisis Hedges g / I² sin inventar citas. EN: Deterministic literature review & meta-analysis skill (.bib/.ris/.nbib) detecting directional contradictions, GRADE consensus, and Hedges g / I² heterogeneity."
---

# paperdiff: Deterministic Literature Review & Meta-Analysis Skill

Use this skill whenever the user asks to analyze scientific papers, literature reviews, `.md`/`.txt` notes, BibTeX (`.bib`), Zotero/Mendeley (`.ris`), or PubMed MEDLINE (`.nbib`/`.medline`) files, detect contradictions, compute GRADE-weighted consensus, or run fixed/random-effects meta-analysis (`Hedges' g`, `Cohen's d`, `DerSimonian-Laird`, `Q`, `tau²`, `I²`).

## Agent Workflow

1. **Scan & Extract (Deterministic)**:
   Run the local Python stdlib engine instead of eyeballing files:
   ```bash
   python "<SKILL_DIR>/run.py" scan <dir> --json
   ```
   Pass `--bibtex <file.bib>`, `--ris <file.ris>`, or `--nbib <file.nbib>` (repeatable) when referencing external bibliography files, or `--report out.md --csv out.csv` for structured exports.
2. **Consensus & Meta-Analysis**:
   When quantitative cohorts or multiple studies on a topic exist:
   ```bash
   python "<SKILL_DIR>/run.py" consensus <dir> --json
   python "<SKILL_DIR>/run.py" meta-calc --effects "0.45:0.12,0.52:0.15,0.38:0.10"
   ```
   Or generate an adversarial synthesis prompt for complex prose nuances:
   ```bash
   python "<SKILL_DIR>/run.py" prompt <dir>
   ```
3. **Strict Grounding Rules**:
   - **Never** fabricate DOIs, authors, years, sample sizes (`n=`), `p`-values, or `I²` statistics.
   - Cite only values returned by `run.py` or directly present in the scanned files.
   - Clearly distinguish deterministic extractions (`n=`, `%`, `p-values`, study design, `Hedges' g`, `I²`) from LLM-assisted semantic synthesis.
