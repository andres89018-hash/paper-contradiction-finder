# paper-contradiction-finder (`paperdiff`)

CLI offline en Python (0 dependencias externas, v2.0.0) para estudiantes, investigadores y equipos de ciencia que analizan múltiples resúmenes/notas de papers científicos (`.md`, `.txt` y `.bib`).

Keyword: `PAPER`

## Qué hace

1. **Extracción cuantitativa y BibTeX offline (`paperdiff scan`)**:
   - Ingesta nativa de archivos `.md`, `.txt` y **BibTeX (`.bib`)** dentro de la carpeta escaneada o mediante `--bibtex <archivo.bib>` (repetible), extrayendo `title`, `author`, `year`, `doi` y `abstract`/`annote`/`note`.
   - Extrae porcentajes (`%`), tamaños de muestra (`n=...`), `p`-values (`p < 0.05`, `p = 0.24`), **diseño metodológico** (`meta-analysis`, `systematic review`, `rct`, `cohort`, `observational`, `in vitro/animal`, `preprint`), **peso de evidencia** (`evidence_weight` 0.0–1.0) y dirección del efecto (`POSITIVE`, `NEGATIVE`, `NULL`).
   - Detecta **contradicciones direccionales** clasificadas por subtipo: `DIRECT_CONTRADICTION`, `UNDERPOWERED_NULL` (estudio nulo con `n < 35` frente a `n >= 100` o RCT/meta-análisis) y `MODERATOR_DIVERGENCE` (dosis o poblaciones explícitas distintas).
   - Señala **brechas metodológicas** (disparidad fuerte de tamaño de muestra `>= 5x`, ausencia de `n=` o `p-value`, o resultados no significativos `p >= 0.05`).
   - Exporta una **matriz comparativa** en Markdown (`--report out.md`), JSON (`--json`) o **CSV sistemático** (`--csv out.csv`).
2. **Prompt de síntesis adversarial (`paperdiff prompt`)**:
   - Genera un prompt estructurado listo para pegar en cualquier LLM para auditar desacuerdos, variables confusoras y validez externa sin inventar citas.

## Instalación

Requiere Python 3.9+ (solo biblioteca estándar).

```bash
pip install -e .
```

O sin instalar:

```bash
PYTHONPATH=src python -m paperdiff scan examples/papers
```

## Uso

```bash
# 1. Escanear carpeta de papers y ver matriz comparativa
paperdiff scan examples/papers

# 2. Exportar matriz comparativa a Markdown, CSV o JSON (incluyendo BibTeX)
paperdiff scan examples/papers --bibtex examples/creatine_corpus.bib --report matriz-papers.md --csv evidencia.csv
paperdiff scan examples/papers --json

# 3. Generar prompt de síntesis adversarial para LLM
paperdiff prompt examples/papers
```

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Licencia

Apache License 2.0 — Copyright 2026 Andrés Valero. Ver [LICENSE](LICENSE).
