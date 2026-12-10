from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

from src.alignment.alignment_engine import analyze_claim_evidence_aware
from src.alignment.cookie_evidence import documented_cookies, print_documented_cookie_observations


def behavior(host, cookies, action="reject", applied=True):
    return {
        "website_url": f"https://{host}/",
        "consent": {"action": action, "clicked": applied, "status": "clicked" if applied else "not_found",
                    "post_click_controls": "recognised_controls_no_longer_visible" if applied else None},
        "cookies": {"new_after_action": cookies},
    }


CLAIM = {"actor": "we", "action": "use", "polarity": "denies", "data_object": "advertising cookies",
         "condition": "if you reject advertising cookies"}


class DocumentedCookieTests(unittest.TestCase):
    def test_exact_cookie_name_and_domain(self):
        b = behavior("claude.ai", [{"name": "_fbp", "domain": ".other.test"},
                                   {"name": "anthropic-consent-preferences", "domain": ".claude.ai"},
                                   {"name": "_fbp", "domain": ".claude.ai", "value": "DO_NOT_PRINT"}])
        found = documented_cookies(b, "new_after_action")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["source_type"], "site policy")
        self.assertEqual(found[0]["purpose"], "targeted marketing")
        output = StringIO()
        with redirect_stdout(output):
            print_documented_cookie_observations({"reject": b})
        self.assertIn("First observed after Reject: _fbp", output.getvalue())
        self.assertNotIn("DO_NOT_PRINT", output.getvalue())

    def test_vendor_reference_does_not_make_mismatch(self):
        b = behavior("claude.ai", [{"name": "_fbp", "domain": ".claude.ai"}])
        claim = {**CLAIM, "source_url": "https://www.anthropic.com/legal/cookies"}
        key = ("claude.ai", "_fbp", "claude.ai")
        from src.alignment.cookie_evidence import CATALOG, META_DOC
        with patch.dict(CATALOG, {key: ("vendor reference", META_DOC, "advertising measurement")}):
            self.assertEqual(analyze_claim_evidence_aware(claim, {}, b)["status"],
                             "not_verifiable_with_current_test")

    def test_site_documented_cookie_can_make_narrow_mismatch(self):
        cookies = [{"name": "_uetvid", "domain": ".chatgpt.com"}]
        documented_claim = {**CLAIM, "source_url": "https://openai.com/policies/cookie-policy/"}
        self.assertEqual(analyze_claim_evidence_aware(documented_claim, {}, behavior("chatgpt.com", cookies))["status"],
                         "potential_mismatch")
        unrelated_claim = {**CLAIM, "source_url": "https://unrelated.test/cookies"}
        self.assertEqual(analyze_claim_evidence_aware(unrelated_claim, {}, behavior("chatgpt.com", cookies))["status"],
                         "not_verifiable_with_current_test")
        for b in (behavior("chatgpt.com", [], applied=True), behavior("chatgpt.com", cookies, applied=False)):
            self.assertEqual(analyze_claim_evidence_aware(CLAIM, {}, b)["status"],
                             "not_verifiable_with_current_test")

    def test_affirmative_link_keeps_evidence_and_phase_separate(self):
        b = behavior("claude.ai", [{"name": "_fbp", "domain": ".claude.ai"}], action="accept")
        affirmative = {**CLAIM, "polarity": "affirms", "condition": None,
                       "source_url": "https://www.anthropic.com/legal/cookies"}
        result = analyze_claim_evidence_aware(affirmative, {}, accept_behavior=b)
        self.assertEqual(result["status"], "observed_related_cookie")
        self.assertEqual(result["evidence"][0]["phase"], "first observed after Accept")
        broad = {**affirmative, "data_object": "cookies"}
        self.assertNotEqual(analyze_claim_evidence_aware(broad, {}, accept_behavior=b)["status"],
                            "observed_related_cookie")
