# paper-contradiction-finder (`paperdiff`)

CLI offline en Python (0 dependencias externas) para estudiantes, investigadores y equipos de ciencia que analizan múltiples resúmenes/notas de papers científicos (`.md` / `.txt`).

Keyword: `PAPER`

## Qué hace

1. **Extracción cuantitativa offline (`paperdiff scan`)**:
   - Extrae porcentajes (`%`), tamaños de muestra (`n=...`), `p`-values (`p < 0.05`, `p = 0.24`) y dirección del efecto (`POSITIVE`, `NEGATIVE`, `NULL`).
   - Detecta **posibles contradicciones direccionales** entre papers sobre un mismo tema.
   - Señala **brechas metodológicas** (disparidad fuerte de tamaño de muestra `>= 5x`, ausencia de `n=` o `p-value`, o resultados no significativos `p >= 0.05`).
   - Exporta una **matriz comparativa** en Markdown (`--report out.md`) o JSON (`--json`).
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

# 2. Exportar matriz comparativa a Markdown o JSON
paperdiff scan examples/papers --report matriz-papers.md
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
