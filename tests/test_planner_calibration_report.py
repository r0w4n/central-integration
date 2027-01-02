import importlib.util
import unittest
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1] / ".github/scripts/report_planner_calibration.py"
spec = importlib.util.spec_from_file_location("report_planner_calibration", MODULE)
reporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reporter)


class CalibrationReportTests(unittest.TestCase):
    def test_full_trace_outcome_and_no_untrusted_content(self):
        log = (
            "private query PRIVATE_SECRET and path private.py\n"
            "Exploration: tool=search category=new-information calls=1 stalled=0 bytes=32 inspected=1\n"
            "Exploration: tool=search category=empty-result calls=2 stalled=1 bytes=32 inspected=1\n"
            "Exploration: tool=read category=new-information calls=3 stalled=0 bytes=57 inspected=2\n"
            "Exploration: tool=search category=empty-result calls=4 stalled=1 bytes=57 inspected=2\n"
            "Analysis: 234 tracked readable paths; 2 inspected; 57 repository bytes; "
            "4 tool calls; 2 model calls; 900 input and 80 output tokens; 124 microdollars reserved.\n"
            "issue-planner analysis: exploration made no progress\n"
        )
        report = reporter.render(log, issue="200", run="400", conclusion="failure")
        self.assertEqual(report.count("- Exploration:"), 4)
        self.assertIn("category=empty-result calls=4 stalled=1", report)
        self.assertIn("Quality not verified; reason: exploration made no progress", report)
        self.assertIn("2 inspected; 57 repository bytes", report)
        self.assertNotIn("PRIVATE_SECRET", report)
        self.assertNotIn("private.py", report)

    def test_green_requires_explicit_quality_line(self):
        with_quality = reporter.render("Calibration quality verified", issue="200", run="400",
                                       conclusion="success")
        self.assertIn("### Outcome\nCalibration quality verified", with_quality)
        without_quality = reporter.render("", issue="200", run="400", conclusion="success")
        self.assertIn("Quality not verified", without_quality)
