import unittest
from unittest.mock import patch

from src.policy import analysis_pipeline


class PolicyConditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nlp = analysis_pipeline.load_nlp_model()
        if cls.nlp is None:
            raise RuntimeError("Install the project's en_core_web_sm spaCy model.")

    def extract(self, text):
        with patch.object(analysis_pipeline, "load_nlp_model", return_value=self.nlp):
            with patch.object(analysis_pipeline, "review_with_groq", return_value=None):
                return analysis_pipeline.analyze_policy_claims(text)

    def test_condition_applies_to_use_and_share(self):
        clause = "If you voluntarily provide information (e.g., via forms or email)"
        sentence = (
            clause + ", it will be used only for academic or administrative "
            "purposes and will not be shared with any third party."
        )
        claims = {claim["action"]: claim for claim in self.extract(sentence)}
        self.assertEqual(claims["use"]["condition"], clause)
        self.assertEqual(claims["share"]["condition"], clause)
        self.assertEqual(claims["share"]["polarity"], "denies")
        self.assertIsNone(claims["use"]["entity"])
        self.assertIn("third party", claims["share"]["entity"])

    def test_no_condition_is_invented(self):
        claims = self.extract("We share personal data with our service providers.")
        self.assertTrue(claims)
        self.assertTrue(all(not claim.get("condition") for claim in claims))

    def test_existing_consent_denial_is_preserved(self):
        claims = self.extract("We do not collect personal data without your consent.")
        self.assertTrue(claims)
        self.assertEqual(claims[0]["condition"], "without your consent")


if __name__ == "__main__":
    unittest.main()
