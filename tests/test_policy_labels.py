import unittest

from src.policy.analysis_pipeline import analyze_policy_claims
from src.policy.extractor import extract_policy_text


class PolicyLabelTests(unittest.TestCase):
    def test_inline_list_label_is_not_the_actor(self):
        text = extract_policy_text(
            "<main><ul><li>Cookies &amp; Similar Technologies: "
            "We and our service providers use cookies.</li></ul></main>"
        )
        self.assertIn("Technologies. We", text)
        claim = next(c for c in analyze_policy_claims(text, review_limit=0)
                     if c["action"] == "use")
        self.assertEqual(claim["actor"], "We and our service providers")

    def test_bold_label_and_ordinary_colon(self):
        text = extract_policy_text(
            "<p><strong>Advertising:</strong> Third parties use cookies.</p>"
            "<p>We collect the following data: Email and name.</p>"
        )
        self.assertIn("Advertising. Third parties use cookies.", text)
        self.assertIn("We collect the following data: Email and name.", text)
