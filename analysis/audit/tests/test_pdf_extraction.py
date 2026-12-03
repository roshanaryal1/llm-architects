"""Reproduce the Gate 5 report without changing the paper or its mappings.

The review lists the first 30 of 33 unused entries. Reading-order extraction
reproduces those exact locations; layout extraction preserves the table cells.
This comparison is diagnostic. CI runs unmodified osaudit separately first.
"""
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from osaudit import _config, _numbers, _pdf


ROOT = Path(__file__).resolve().parents[3]
REPORTED_LINES = [
    2508, 3677, 3691, 3705, 3719, 3733, 3747, 3754, 4566, 4573,
    4580, 4657, 4671, 4685, 4706, 4727, 4755, 4783, 4804, 4811,
    4839, 4867, 4888, 4895, 4902, 4916, 4923, 4951, 4965, 4972,
]


class PdfExtractionCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = _config.load(ROOT)
        exe = shutil.which("pdftotext")
        if exe is None:
            raise RuntimeError("Install Poppler's pdftotext before running this test")
        help_run = subprocess.run([exe, "-h"], capture_output=True, text=True)
        help_text = help_run.stdout + help_run.stderr
        # New Poppler versions remove line-end hyphens by default. Preserve the
        # classic reading-order output for the controlled comparison.
        classic = ["-remove-hyphens", "none"] if "-remove-hyphens" in help_text else []
        cls.texts = {
            "layout": _pdf.text_of(cls.cfg.pdf),
            "reading_order": subprocess.check_output(
                [exe, *classic, str(cls.cfg.pdf), "-"], text=True),
        }
        cls.findings = {}
        for name, text in cls.texts.items():
            # Only the PDF text is substituted for this controlled comparison.
            # The checker, configuration, published PDF, and results stay intact.
            with patch.object(_pdf, "text_of", return_value=text):
                cls.findings[name] = _numbers.check(cls.cfg)
        version = subprocess.run([exe, "-v"], capture_output=True, text=True)
        print((version.stdout + version.stderr).splitlines()[0], flush=True)
        print("Numeric findings: " + ", ".join(
            f"{name}={len(found)}" for name, found in cls.findings.items()), flush=True)

    def test_layout_has_no_numeric_findings(self):
        self.assertEqual([], self.findings["layout"])

    def test_reading_order_reproduces_the_review(self):
        findings = self.findings["reading_order"]
        self.assertEqual(33, len(findings))
        self.assertTrue(all(f.rule == "numbers/unused" for f in findings))
        self.assertEqual(REPORTED_LINES, [f.line for f in findings[:30]])

    def test_layout_keeps_the_repeated_table_value(self):
        counts = {}
        for name, text in self.texts.items():
            counts[name] = sum(
                n.line == 20 and n.text == "0.84"
                for n in _pdf.numbers("paper/published.pdf", text))
        self.assertEqual({"layout": 2, "reading_order": 1}, counts)


if __name__ == "__main__":
    unittest.main()
