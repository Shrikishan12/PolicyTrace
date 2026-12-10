import unittest
from unittest.mock import patch

from src.alignment.alignment_engine import claim_interpretation
from src.policy import analysis_pipeline as pipeline


class ClaimActorTests(unittest.TestCase):
    def test_third_party_attribution_and_unknown_actor(self):
        for sentence, expected in (
            ("Third parties use cookies to measure ads.", "third parties"),
            ("Our analytics providers collect usage information.", "our analytics providers"),
            ("Riverside Market collects account information.", "riverside market"),
        ):
            with self.subTest(sentence=sentence):
                claims = pipeline.analyze_policy_claims(sentence, review_limit=0)
                self.assertTrue(claims)
                self.assertEqual(claims[0]["actor"].casefold(), expected)
                self.assertIn(expected, claim_interpretation(claims[0]).casefold())
        self.assertIn("Actor not specified", claim_interpretation({
            "action": "use", "data_object": "cookies", "polarity": "affirms"
        }))

    def test_cookie_help_is_not_relabelled_as_collection(self):
        examples = (
            "The Help feature on most browsers will tell you how to prevent your browser from accepting new cookies, how to have the browser notify you when you receive a new cookie, or how to block cookies altogether.",
            "Browser settings can notify you when you receive a cookie.",
            "If you use your browser settings, you may keep cookies blocked.",
        )
        with patch.object(pipeline, "review_with_groq") as review:
            for sentence in examples:
                with self.subTest(sentence=sentence):
                    self.assertEqual(pipeline.analyze_policy_claims(sentence), [])
            review.assert_not_called()

    def test_mixed_sentence_preserves_organisation_clause_only(self):
        claims = pipeline.analyze_policy_claims(
            "You can use your browser settings, but we collect analytics data.",
            review_limit=0,
        )
        self.assertEqual([(c["actor"], c["action"]) for c in claims], [("we", "collect")])

    def test_browser_condition_kept_on_company_statement(self):
        claims = pipeline.analyze_policy_claims(
            "If you block all cookies on your browser, we do not use advertising cookies.",
            review_limit=0,
        )
        self.assertEqual([(c["actor"], c["action"], c["polarity"]) for c in claims],
                         [("we", "use", "denies")])
        self.assertIn("If you block all cookies", claims[0]["condition"])
