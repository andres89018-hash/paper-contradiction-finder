# paper-contradiction-finder (`paperdiff` v3.0.0)

**Agent Skill + Motor Determinista de Síntesis Científica (`Claude Code · Codex · Antigravity · Cursor` · Python 3.10+ · 0 Dependencias · Tests PASS)**

Offline deterministic literature review, contradiction detection, GRADE-weighted consensus, and meta-analysis (`Hedges' g`, `DerSimonian-Laird I²`) skill & CLI for `.md`, `.txt`, `.bib`, `.ris`, and `.nbib`/`.medline` files.

## Por qué un Skill determinista (y no solo un LLM)

Dejar que un LLM lea a ojo archivos `.bib`, `.ris` o `.nbib` suele producir alucinaciones en tamaños de muestra (`n=`), `p`-values, DOIs o estadísticos de heterogeneidad ($I^2$). `paperdiff` separa la extracción y el cálculo del razonamiento:

1. **Extracción determinista local (`run.py`)**: parsea `.md`, `.txt`, BibTeX (`.bib`), Zotero/Mendeley (`.ris`) y PubMed MEDLINE (`.nbib`/`.medline`) sin red y sin dependencias externas.
2. **Cálculo exacto**: clasifica contradicciones direccionales (`DIRECT_CONTRADICTION`, `UNDERPOWERED_NULL`, `MODERATOR_DIVERGENCE`), calcula Consensus Meter ponderado por GRADE y ejecuta meta-análisis de efectos fijos y aleatorios (DerSimonian-Laird, Q de Cochrane, $\tau^2$, $I^2$).

## Instalación rápida como Agent Skill

- **Claude Code**:
  ```bash
  claude plugin add https://github.com/andres89018-hash/paper-contradiction-finder
  ```
- **Codex CLI / Antigravity / Gemini CLI**:
  ```bash
  npx skills add https://github.com/andres89018-hash/paper-contradiction-finder
  ```
- **Cursor**:
  Copia `.cursor/rules/paperdiff.mdc` y `SKILL.md` en tu repositorio (o clona este repo).

### Prompts naturales de ejemplo

- *"Analiza los papers en `examples/papers` y `examples/creatine_corpus.bib` con `paperdiff` y dime qué contradicciones hay."*
- *"Calcula el consenso GRADE por tópico y el meta-análisis DerSimonian-Laird para estos estudios."*

## Uso directo por CLI (0 instalación)

```bash
# 1. Escanear carpeta y exportar matriz comparativa
python run.py scan examples/papers --bibtex examples/creatine_corpus.bib --report matriz.md --csv evidencia.csv

# 2. Salida JSON estructurada para agentes
python run.py scan examples/papers --json

# 3. Consensus Meter por tópico y meta-análisis DerSimonian-Laird
python run.py consensus examples/papers --json
python run.py meta-calc --effects "0.45:0.12,0.52:0.15,0.38:0.10"

# 4. Generar prompt de síntesis adversarial para LLM
python run.py prompt examples/papers
```

## Alcance y Veracidad Técnica

- **Qué verifica con exactitud determinista**:
  - Extracción estructural y léxica offline de `n=`, porcentajes (`%`), `p-values`, metadatos (`title`, `author`, `year`, `doi`) y diseño metodológico (`meta-analysis`, `systematic review`, `rct`, `cohort`, `observational`, `in vitro/animal`, `preprint`).
  - Detección de contradicciones direccionales, brechas de poder estadístico (`>= 5x` en tamaño de muestra) y meta-análisis exacto por varianza inversa (`Cohen's d`, `Hedges' g`, `DerSimonian-Laird I²`).
- **Límites honestos**:
  - No es un modelo neuronal NLI ni lee PDFs binarios directamente; para matices semánticos complejos en prosa libre genera el prompt adversarial estructurado (`paperdiff prompt`) para auditar desacuerdos sin inventar citas.

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Licencia

Apache License 2.0. Copyright 2026 Andrés Valero. Ver [LICENSE](LICENSE).
