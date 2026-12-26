"""Unit tests for paper-contradiction-finder."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from paperdiff.analyzer import (
    analyze_paper,
    format_markdown_matrix,
    format_mermaid_contradiction_graph,
    scan_papers_directory,
)
from paperdiff.cli import main
from paperdiff.prompt_builder import build_adversarial_prompt


REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_PAPERS_DIR = REPO_ROOT / "examples" / "papers"


class AnalyzerTests(unittest.TestCase):
    def test_extracts_quantitative_claims_positive(self) -> None:
        text = "# Paper 1\nTema: cafeina\nCon n=120 sujetos, mejoró en 15% (p = 0.01).\n"
        summary = analyze_paper(text, "p1.md")
        self.assertEqual(summary.topic, "cafeina")
        self.assertEqual(summary.max_n, 120)
        self.assertEqual(summary.percentages, ["15%"])
        self.assertEqual(summary.p_values, ["p = 0.01"])
        self.assertEqual(summary.effect_direction, "POSITIVE")
        self.assertEqual(summary.methodological_flags, [])

    def test_extracts_null_effect_english(self) -> None:
        text = "# Paper 2\nTopic: caffeine\nIn n=250 adults, no significant difference was found (+0.8%, p = 0.62).\n"
        summary = analyze_paper(text, "p2.txt")
        self.assertEqual(summary.effect_direction, "NULL")
        self.assertEqual(summary.max_n, 250)
        self.assertAlmostEqual(summary.min_p_value or 0.0, 0.62)

    def test_extracts_negative_effect_and_small_sample_flag(self) -> None:
        text = "# Paper 3\nTema: sueno\nEn n=18 casos, empeoró el rendimiento en 12%.\n"
        summary = analyze_paper(text, "p3.md")
        self.assertEqual(summary.effect_direction, "NEGATIVE")
        self.assertTrue(any("Muestra pequeña" in f for f in summary.methodological_flags))
        self.assertTrue(any("p-value" in f for f in summary.methodological_flags))

    def test_flags_missing_sample_size_and_nonsignificant_positive(self) -> None:
        text = "# Paper 4\nTema: dieta\nEl tratamiento mejoró el puntaje en 10% (p = 0.18).\n"
        summary = analyze_paper(text, "p4.md")
        self.assertTrue(any("Falta tamaño de muestra" in f for f in summary.methodological_flags))
        self.assertTrue(any("p >= 0.05" in f for f in summary.methodological_flags))

    def test_scan_example_papers_detects_contradiction_and_disparity(self) -> None:
        report = scan_papers_directory(EXAMPLE_PAPERS_DIR)
        self.assertEqual(report.keyword, "PAPER")
        self.assertEqual(report.papers_scanned, 3)
        self.assertGreaterEqual(report.contradictions_count, 1)
        kinds = {c.kind for c in report.contradictions}
        self.assertIn("DIRECTIONAL_CONTRADICTION", kinds)
        self.assertIn("SAMPLE_SIZE_DISPARITY", kinds)

        md = format_markdown_matrix(report)
        self.assertIn("| Archivo | Tema | Efecto |", md)
        self.assertIn("DIRECTIONAL_CONTRADICTION", md)

    def test_positive_vs_negative_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "a.md").write_text("# A\nTema: modelo\nCon n=100, mejoró 20% (p = 0.01).\n", encoding="utf-8")
            (root / "b.md").write_text("# B\nTema: modelo\nCon n=110, empeoró el rendimiento 15% (p = 0.02).\n", encoding="utf-8")
            rep = scan_papers_directory(root)
            self.assertEqual(rep.contradictions_count, 1)
            self.assertEqual(rep.contradictions[0].kind, "DIRECTIONAL_CONTRADICTION")

    def test_empty_directory_returns_zero_papers(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            rep = scan_papers_directory(tmpdir)
            self.assertEqual(rep.papers_scanned, 0)
            self.assertEqual(rep.contradictions_count, 0)


class PromptAndCliTests(unittest.TestCase):
    def test_adversarial_prompt_contains_rules_and_findings(self) -> None:
        report = scan_papers_directory(EXAMPLE_PAPERS_DIR)
        prompt = build_adversarial_prompt(report)
        self.assertIn("Revisor Científico Adversarial", prompt)
        self.assertIn("NO inventes citas", prompt)
        self.assertIn("DIRECTIONAL_CONTRADICTION", prompt)
        self.assertIn("PAPER", prompt)

    def test_cli_scan_json_and_report_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_md = Path(tmpdir) / "out" / "matrix.md"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["scan", str(EXAMPLE_PAPERS_DIR), "--json", "--report", str(out_md)])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["papers_scanned"], 3)
            self.assertGreaterEqual(payload["contradictions_count"], 1)
            self.assertTrue(out_md.is_file())
            self.assertIn("Matriz de Claims Cuantitativos", out_md.read_text(encoding="utf-8"))

    def test_cli_prompt(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["prompt", str(EXAMPLE_PAPERS_DIR)])
        self.assertEqual(rc, 0)
        self.assertIn("Revisor Científico Adversarial", buf.getvalue())

    def test_cli_missing_directory_returns_1(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = main(["scan", "carpeta-inexistente-papers"])
        self.assertEqual(rc, 1)
        self.assertIn("Error:", err.getvalue())

    def test_cli_graph_mermaid_and_fail_on_contradiction(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["scan", str(EXAMPLE_PAPERS_DIR), "--graph", "--fail-on-contradiction"])
        self.assertEqual(rc, 2)
        out = buf.getvalue()
        self.assertIn("```mermaid", out)
        self.assertIn("CONTRADICTS", out)
        self.assertIn("Limitaciones y Falsos Positivos Conocidos", out)

    def test_mermaid_graph_renders_nodes(self) -> None:
        report = scan_papers_directory(EXAMPLE_PAPERS_DIR)
        g = format_mermaid_contradiction_graph(report)
        self.assertIn("flowchart LR", g)
        self.assertIn("P1[", g)


if __name__ == "__main__":
    unittest.main()
