"""Unit tests for paper-contradiction-finder."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from paperdiff import __version__
from paperdiff.analyzer import (
    analyze_bibtex_file,
    analyze_paper,
    export_evidence_csv,
    format_markdown_matrix,
    format_mermaid_contradiction_graph,
    parse_bibtex_entries,
    scan_papers_directory,
)
from paperdiff.cli import main
from paperdiff.prompt_builder import build_adversarial_prompt


REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_PAPERS_DIR = REPO_ROOT / "examples" / "papers"
EXAMPLE_BIB = REPO_ROOT / "examples" / "creatine_corpus.bib"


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


class V2FeaturesTests(unittest.TestCase):
    def test_version_is_3_0_0(self) -> None:
        self.assertEqual(__version__, "3.0.0")

    def test_parse_bibtex_entries_extracts_metadata(self) -> None:
        bib = (
            '@article{smith2024,\n'
            '  title = {Effects of {Creatine} on Memory},\n'
            '  author = "Smith, Jane and Doe, John",\n'
            '  year = 2024,\n'
            '  doi = {10.1000/test.2024},\n'
            '  abstract = {Topic: creatine. RCT with n=120 improved recall by 14% (p = 0.01).}\n'
            '}\n'
        )
        entries = parse_bibtex_entries(bib)
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["key"], "smith2024")
        self.assertEqual(e["title"], "Effects of Creatine on Memory")
        self.assertEqual(e["author"], "Smith, Jane and Doe, John")
        self.assertEqual(e["year"], "2024")
        self.assertEqual(e["doi"], "10.1000/test.2024")

    def test_analyze_example_creatine_bibtex(self) -> None:
        summaries = analyze_bibtex_file(EXAMPLE_BIB)
        self.assertEqual(len(summaries), 3)
        keys = {s.citation_key for s in summaries}
        self.assertEqual(keys, {"avgerinos2018creatine", "rawson2008pilot", "gordji2024elderly"})
        meta = next(s for s in summaries if s.citation_key == "avgerinos2018creatine")
        self.assertEqual(meta.study_design, "meta-analysis")
        self.assertEqual(meta.year, "2018")
        self.assertEqual(meta.doi, "10.1016/j.exger.2018.04.013")
        self.assertGreaterEqual(meta.evidence_weight, 0.9)

    def test_scan_directory_auto_ingests_bib_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "corpus.bib").write_text(EXAMPLE_BIB.read_text(encoding="utf-8"), encoding="utf-8")
            report = scan_papers_directory(root)
            self.assertEqual(report.papers_scanned, 3)
            self.assertGreaterEqual(report.contradictions_count, 1)
            subtypes = {c.subtype for c in report.contradictions}
            self.assertIn("UNDERPOWERED_NULL", subtypes)

    def test_study_design_detection_all_categories(self) -> None:
        cases = [
            ("This meta-analysis of 10 trials...", "meta-analysis"),
            ("A systematic review of clinical outcomes...", "systematic review"),
            ("A double-blind randomized controlled trial (n=120)...", "rct"),
            ("A prospective longitudinal cohort study...", "cohort"),
            ("An observational cross-sectional survey...", "observational"),
            ("An in vitro study using murine mice cells...", "in vitro/animal"),
            ("Posted as a medRxiv preprint, not peer-reviewed.", "preprint"),
        ]
        for text, expected in cases:
            summary = analyze_paper(text, "sample.md")
            self.assertEqual(summary.study_design, expected, msg=f"Failed for: {text}")

    def test_evidence_weight_ranking_and_bounds(self) -> None:
        strong = analyze_paper(
            "# Strong\nTopic: x\nMeta-analysis with n=600 improved outcome by 10% (p = 0.001).\n",
            "strong.md",
        )
        weak = analyze_paper(
            "# Weak\nTopic: x\nIn vitro mice pilot with n=12.\n",
            "weak.md",
        )
        self.assertGreater(strong.evidence_weight, weak.evidence_weight)
        self.assertLessEqual(strong.evidence_weight, 1.0)
        self.assertGreaterEqual(weak.evidence_weight, 0.0)

    def test_conflict_subtype_underpowered_null(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "rct.md").write_text(
                "# RCT\nTopic: vitamin_d\nRandomized controlled trial (n=200) improved mood by 14% (p = 0.01).\n",
                encoding="utf-8",
            )
            (root / "pilot.md").write_text(
                "# Pilot\nTopic: vitamin_d\nSmall study (n=20) found no significant difference (p = 0.55).\n",
                encoding="utf-8",
            )
            rep = scan_papers_directory(root)
            dir_conflicts = [c for c in rep.contradictions if c.kind == "DIRECTIONAL_CONTRADICTION"]
            self.assertEqual(len(dir_conflicts), 1)
            self.assertEqual(dir_conflicts[0].subtype, "UNDERPOWERED_NULL")

    def test_conflict_subtype_moderator_divergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "high_dose.md").write_text(
                "# High\nTopic: omega3\nIn n=80 elderly adults given 3000mg/day, improved cognition by 11% (p = 0.02).\n",
                encoding="utf-8",
            )
            (root / "low_dose.md").write_text(
                "# Low\nTopic: omega3\nIn n=75 athletes given 500mg/day, no significant difference was found (p = 0.41).\n",
                encoding="utf-8",
            )
            rep = scan_papers_directory(root)
            dir_conflicts = [c for c in rep.contradictions if c.kind == "DIRECTIONAL_CONTRADICTION"]
            self.assertEqual(len(dir_conflicts), 1)
            self.assertEqual(dir_conflicts[0].subtype, "MODERATOR_DIVERGENCE")

    def test_conflict_subtype_direct_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "a.md").write_text(
                "# A\nTopic: drug_x\nIn n=120 healthy adults given 10mg/day, improved score by 15% (p = 0.01).\n",
                encoding="utf-8",
            )
            (root / "b.md").write_text(
                "# B\nTopic: drug_x\nIn n=115 healthy adults given 10mg/day, worsened performance by 12% (p = 0.02).\n",
                encoding="utf-8",
            )
            rep = scan_papers_directory(root)
            dir_conflicts = [c for c in rep.contradictions if c.kind == "DIRECTIONAL_CONTRADICTION"]
            self.assertEqual(len(dir_conflicts), 1)
            self.assertEqual(dir_conflicts[0].subtype, "DIRECT_CONTRADICTION")

    def test_export_evidence_csv_columns_and_rows(self) -> None:
        report = scan_papers_directory(EXAMPLE_PAPERS_DIR, bibtex_files=[EXAMPLE_BIB])
        csv_text = export_evidence_csv(report)
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 6)
        for col in ("paper", "design", "n", "evidence_weight", "claims", "conflicts"):
            self.assertIn(col, rows[0])
        meta_row = next(r for r in rows if "avgerinos2018creatine" in r["paper"])
        self.assertEqual(meta_row["design"], "meta-analysis")
        self.assertEqual(meta_row["n"], "281")
        self.assertIn("UNDERPOWERED_NULL", meta_row["conflicts"])

    def test_cli_bibtex_and_csv_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_csv = Path(tmpdir) / "evidence.csv"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([
                    "scan",
                    str(EXAMPLE_PAPERS_DIR),
                    "--bibtex",
                    str(EXAMPLE_BIB),
                    "--csv",
                    str(out_csv),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["papers_scanned"], 6)
            self.assertTrue(out_csv.is_file())
            csv_rows = list(csv.DictReader(io.StringIO(out_csv.read_text(encoding="utf-8"))))
            self.assertEqual(len(csv_rows), 6)


class V3FeaturesTests(unittest.TestCase):
    def test_parse_ris_text_extracts_fields(self) -> None:
        from paperdiff.importers import parse_ris_text

        ris = (
            "TY  - JOUR\n"
            "ID  - smith2025\n"
            "TI  - Creatine improves working memory\n"
            "AU  - Smith, J.\n"
            "PY  - 2025\n"
            "DO  - 10.1000/test.1\n"
            "AB  - In n = 120 adults, creatine improved recall by 14% (p = 0.01).\n"
            "ER  - \n"
        )
        refs = parse_ris_text(ris)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0].ref_id, "smith2025")
        self.assertEqual(refs[0].year, "2025")
        self.assertEqual(refs[0].doi, "10.1000/test.1")

    def test_parse_nbib_text_extracts_fields(self) -> None:
        from paperdiff.importers import parse_nbib_text

        nbib = (
            "PMID- 12345678\n"
            "TI  - Sleep deprivation impairs reaction time.\n"
            "FAU - Doe, Jane\n"
            "DP  - 2024 Jan\n"
            "LID - 10.1000/nbib.2 [doi]\n"
            "AB  - Reaction time decreased by 18% in n = 80 subjects (p < 0.01).\n\n"
        )
        refs = parse_nbib_text(nbib)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0].ref_id, "PMID12345678")
        self.assertEqual(refs[0].year, "2024")
        self.assertEqual(refs[0].doi, "10.1000/nbib.2")

    def test_scan_directory_auto_ingests_ris_and_nbib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.ris").write_text(
                "TY  - JOUR\nTI  - Omega-3 supplementation\nPY  - 2024\n"
                "AB  - Omega-3 supplementation improved cognition by 12% (n = 90, p = 0.02).\nER  - \n",
                encoding="utf-8",
            )
            (root / "b.nbib").write_text(
                "PMID- 999\nTI  - Omega-3 supplementation\nDP  - 2024\n"
                "AB  - Omega-3 supplementation impaired cognition by 10% (n = 85, p = 0.03).\n",
                encoding="utf-8",
            )
            report = scan_papers_directory(root)
            self.assertEqual(report.papers_scanned, 2)
            self.assertGreaterEqual(report.contradictions_count, 1)

    def test_compute_cohens_d_and_hedges_g(self) -> None:
        from paperdiff.meta_stats import compute_cohens_d, compute_hedges_g

        d, se_d = compute_cohens_d(12.0, 2.0, 20, 10.0, 2.0, 20)
        g, se_g = compute_hedges_g(12.0, 2.0, 20, 10.0, 2.0, 20)
        self.assertAlmostEqual(d, 1.0, places=4)
        self.assertGreater(se_d, 0.0)
        self.assertLess(g, d)
        self.assertLess(se_g, se_d)

    def test_meta_stats_invalid_inputs_raise(self) -> None:
        from paperdiff.meta_stats import compute_cohens_d, pool_effect_sizes

        with self.assertRaises(ValueError):
            compute_cohens_d(10.0, 1.0, 1, 9.0, 1.0, 10)
        with self.assertRaises(ValueError):
            pool_effect_sizes([])
        with self.assertRaises(ValueError):
            pool_effect_sizes([(0.5, 0.0)])

    def test_pool_effect_sizes_low_heterogeneity(self) -> None:
        from paperdiff.meta_stats import pool_effect_sizes

        res = pool_effect_sizes([(0.40, 0.15), (0.42, 0.14), (0.39, 0.16)])
        self.assertEqual(res.k_studies, 3)
        self.assertEqual(res.heterogeneity_level, "LOW")
        self.assertAlmostEqual(res.i_squared_pct, 0.0, places=4)

    def test_pool_effect_sizes_high_heterogeneity(self) -> None:
        from paperdiff.meta_stats import pool_effect_sizes

        res = pool_effect_sizes([(0.10, 0.05), (1.20, 0.05), (-0.40, 0.05)])
        self.assertEqual(res.heterogeneity_level, "HIGH")
        self.assertGreater(res.i_squared_pct, 75.0)
        self.assertGreater(res.tau_squared, 0.0)

    def test_consensus_meter_strong_and_contested(self) -> None:
        from types import SimpleNamespace
        from paperdiff.meta_stats import compute_consensus_meter

        strong = compute_consensus_meter("creatine", [
            SimpleNamespace(evidence_weight=0.9, effect_direction="POSITIVE"),
            SimpleNamespace(evidence_weight=0.8, effect_direction="POSITIVE"),
            SimpleNamespace(evidence_weight=0.7, effect_direction="POSITIVE"),
        ])
        self.assertEqual(strong.verdict, "STRONG_CONSENSUS")
        self.assertAlmostEqual(strong.supporting_pct, 100.0, places=2)

        contested = compute_consensus_meter("creatine", [
            SimpleNamespace(evidence_weight=0.8, effect_direction="POSITIVE"),
            SimpleNamespace(evidence_weight=0.8, effect_direction="NEGATIVE"),
            SimpleNamespace(evidence_weight=0.5, effect_direction="NULL"),
        ])
        self.assertEqual(contested.verdict, "CONTESTED")

    def test_cli_scan_with_ris_and_nbib_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            papers_dir = root / "papers"
            papers_dir.mkdir()
            ris_file = root / "extra.ris"
            ris_file.write_text("TY  - JOUR\nTI  - Test RIS\nAB  - Improved by 10% (n=50, p=0.01).\nER  - \n", encoding="utf-8")
            nbib_file = root / "extra.nbib"
            nbib_file.write_text("PMID- 1\nTI  - Test NBIB\nAB  - Decreased by 10% (n=50, p=0.01).\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["scan", str(papers_dir), "--ris", str(ris_file), "--nbib", str(nbib_file), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["papers_scanned"], 2)

    def test_cli_consensus_json_and_markdown(self) -> None:
        examples_dir = Path(__file__).resolve().parents[1] / "examples" / "papers"
        buf_json = io.StringIO()
        with redirect_stdout(buf_json):
            rc = main(["consensus", str(examples_dir), "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf_json.getvalue())
        self.assertTrue(len(data) >= 1)
        self.assertIn("verdict", data[0])

        buf_md = io.StringIO()
        with redirect_stdout(buf_md):
            rc2 = main(["consensus", str(examples_dir)])
        self.assertEqual(rc2, 0)
        self.assertIn("| Topic | Papers |", buf_md.getvalue())

    def test_cli_meta_calc_effects_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["meta-calc", "--effects", "0.45:0.12,0.52:0.15,0.38:0.10", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["k_studies"], 3)
        self.assertIn("random_effect", data)

    def test_cli_meta_calc_study_table(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([
                "meta-calc",
                "--study", "12.0,2.0,20,10.0,2.0,20",
                "--study", "11.5,2.2,25,10.0,2.1,25",
            ])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Meta-Analysis Summary (k=2)", out)
        self.assertIn("I² (%)", out)


    def test_run_py_launcher(self) -> None:
        import subprocess
        import sys

        root = Path(__file__).resolve().parent.parent
        run_py = root / "run.py"
        self.assertTrue(run_py.exists())
        proc = subprocess.run(
            [sys.executable, str(run_py), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("paperdiff", proc.stdout)

    def test_skill_and_plugin_manifests(self) -> None:
        root = Path(__file__).resolve().parent.parent
        for rel in ("SKILL.md", "skills/paperdiff/SKILL.md", ".agents/skills/paperdiff/SKILL.md"):
            content = (root / rel).read_text(encoding="utf-8")
            self.assertIn("name: paperdiff", content)
            self.assertIn("run.py", content)
        plugin = json.loads((root / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "paper-contradiction-finder")
        self.assertEqual(plugin["version"], "3.0.0")
        self.assertEqual(plugin["skills"], "./skills")


if __name__ == "__main__":
    unittest.main()
