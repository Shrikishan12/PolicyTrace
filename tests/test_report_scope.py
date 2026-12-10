from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import unittest

from src.alignment.alignment_engine import print_detailed_audit_report
from src.policy import analysis_pipeline


class ReportScopeTests(unittest.TestCase):
    def test_scope_and_grouped_quotes(self):
        quote = "We use and share advertising cookies."
        claims = [
            dict(sentence=quote, actor="we", action=action, data_object="advertising cookies",
                 polarity="affirms")
            for action in ("use", "share")
        ] + [
            dict(sentence="We retain personal data.", action="retain",
                 data_object="personal data", polarity="affirms")
        ]
        for scope, count in (("cookies", 2), ("all", 3)):
            output = StringIO()
            with redirect_stdout(output):
                print_detailed_audit_report("https://example.org", {"claims": claims, "scope": scope},
                                            {"pre_consent": {"consent": {"status": "NOT_TESTABLE"}}})
            report = output.getvalue()
            self.assertEqual(report.count(quote), 1)
            self.assertIn("CLAIM C01: The website says it may use advertising cookies.", report)
            self.assertIn("CLAIM C02: The website says it may share advertising cookies.", report)
            self.assertEqual(report.count("Audit result:"), count)
            self.assertIn(f"Claims in scope: {count}/3", report)
            self.assertEqual("OUT OF SCOPE" in report, scope == "cookies")

    def test_cookie_scope_filters_groq_but_preserves_local_claims(self):
        sentence = "If you provide information, we use it only for research."
        with patch.object(analysis_pipeline, "review_with_groq") as review:
            claims = analysis_pipeline.analyze_policy_claims(sentence, scope="cookies")
        self.assertTrue(claims)
        review.assert_not_called()
