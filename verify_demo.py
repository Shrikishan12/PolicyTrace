"""Run local cookie-consent cases without Groq or manual clicks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import tldextract

from src.alignment.alignment_engine import align_claims, print_detailed_audit_report
from src.browser.behavior_pipeline import (
    run_all_behavior_tests,
    run_behavior_test,
    summarize_consent_comparison,
)


DEMO_DIR = Path(__file__).resolve().parent / "tests" / "demo_sites"
CLAIM = {
    "sentence": "We do not set advertising cookies before you accept them.",
    "action": "use",
    "data_object": "advertising cookies",
    "polarity": "denies",
    "condition": "before consent",
}
CASES = (
    ("wait-for-consent.html", False, "not_verifiable_with_current_test"),
    ("cookie-before-consent.html", True, "potential_mismatch"),
)


class DemoHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/blocked":
            self.send_error(403)
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


def has_demo_cookie(behavior, phase):
    return any(
        cookie.get("name") == "policytrace_demo_ad"
        for cookie in behavior.get("cookies", {}).get(phase, [])
    )


def check_consent_click(page, action, behavior, early_cookie):
    consent = behavior.get("consent", {})
    if not consent.get("clicked") or consent.get("status") != "clicked":
        raise SystemExit(f"FAIL: {page}: {action} was not clicked: {consent}")

    # Each action runs in a fresh browser context.
    expected_new_cookie = not early_cookie and action == "accept"
    expected_cookie_after_click = early_cookie or action == "accept"
    if (
        has_demo_cookie(behavior, "new_after_page_load") != early_cookie
        or has_demo_cookie(behavior, "new_after_action") != expected_new_cookie
        or has_demo_cookie(behavior, "after_action") != expected_cookie_after_click
    ):
        raise SystemExit(f"FAIL: {page}: incorrect demo cookie timing for {action}")


def check_blocked(url):
    results = run_all_behavior_tests(url, headless=True)
    baseline = results.get("pre_consent", {})
    if baseline.get("http_status") != 403 or baseline.get("consent", {}).get("status") != "BLOCKED":
        raise SystemExit("FAIL: HTTP 403 was not recorded as BLOCKED")
    if "accept" in results or "reject" in results:
        raise SystemExit("FAIL: consent was tested on a blocked page")

    report = StringIO()
    with redirect_stdout(report):
        print_detailed_audit_report(url, {"claims": [CLAIM]}, results)
    output = report.getvalue()
    if "Status: BLOCKED (HTTP 403)" not in output or any(
        marker in output for marker in ("Cookies created:", "Audit result:", "None observed", "NOT_TESTABLE")
    ):
        raise SystemExit("FAIL: a blocked report was not clearly distinguished")
    print(output, end="")
    print("PASS: local HTTP 403 reported as BLOCKED")


def check_post_reject_claim(base_url):
    """Discover a claim and compare two real browser Reject clicks."""
    from unittest.mock import patch
    from src.policy.pipeline import analyze_website_policy

    url = base_url + "/cookie-after-reject.html"
    with patch("src.policy.analysis_pipeline.MAX_GROQ_REVIEWS", 0):
        policy = analyze_website_policy(url, scope="cookies")
    claims = policy.get("claims", [])
    assert claims, f"No claims from demo policy: {policy.get('privacy_policy_url')}"

    with ThreadPoolExecutor(max_workers=3) as pool:
        baseline_future = pool.submit(run_behavior_test, url, headless=True)
        normal_future = pool.submit(run_behavior_test, url, "reject", headless=True)
        mismatch_url = url + "?mode=mismatch"
        mismatch_future = pool.submit(run_behavior_test, mismatch_url, "reject", headless=True)
        baseline = baseline_future.result()
        cases = (
            (url, normal_future.result(), "not_verifiable_with_current_test"),
            (mismatch_url, mismatch_future.result(), "potential_mismatch"),
        )
    assert baseline["network"]["first_party_requests"], "Baseline browser did not load the fixture"
    for case_url, reject, expected in cases:
        assert not has_demo_cookie(reject, "after_page_load"), "Cookie was already present before Reject"
        assert has_demo_cookie(reject, "new_after_action") == (expected == "potential_mismatch")
        expected_findings = align_claims(claims, baseline, reject)
        phase_findings = [item for item in expected_findings if item.get("evidence_phase") == "after Reject"]
        assert len(phase_findings) == 1, expected_findings
        assert phase_findings[0]["status"] == expected, phase_findings
        results = {"pre_consent": baseline, "reject": reject}
        results["comparison"] = summarize_consent_comparison(results)
        report = StringIO()
        with redirect_stdout(report):
            print_detailed_audit_report(case_url, policy, results)
        output = report.getvalue()
        assert f"Audit result: {expected.upper()}" in output and "Evidence phase: after Reject" in output
        print(f"PASS: post-Reject demo: {expected.upper()}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--end-to-end", action="store_true", help="Discover and extract the linked policy before checking browser evidence")
    parser.add_argument("--post-reject-only", action="store_true", help="Check only the new post-Reject matcher")
    options = parser.parse_args()
    # Use the bundled domain-suffix list, so the demo needs no external lookup.
    tldextract.extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
    handler = partial(DemoHandler, directory=str(DEMO_DIR))
    # Port 0 picks a free port. Only this PC can reach the server.
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            if options.post_reject_only:
                check_post_reject_claim(base_url)
                return
            for page, expect_cookie, expected_verdict in CASES:
                if not (DEMO_DIR / page).is_file():
                    raise SystemExit(f"Missing demo page: {page}")
                url = f"http://127.0.0.1:{server.server_port}/{page}"
                print(f"\nChecking {page}: no click, Accept and Reject...", flush=True)
                policy = {"claims": [CLAIM]}
                if options.end_to_end:
                    from src.policy.pipeline import analyze_website_policy
                    policy = analyze_website_policy(url)
                    if not policy.get("privacy_policy_url") or not policy.get("claims"):
                        raise SystemExit(f"FAIL: {page}: missing policy or claims")
                # Run the three independent browser sessions together.
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = {
                        key: pool.submit(run_behavior_test, url, action, headless=True)
                        for key, action in (
                            ("pre_consent", None), ("accept", "accept"), ("reject", "reject")
                        )
                    }
                    results = {key: future.result() for key, future in futures.items()}
                baseline = results["pre_consent"]
                consent = baseline.get("consent", {})
                if consent.get("status") != "not_requested" or (
                    "accept" not in consent.get("recognised_actions", [])
                ):
                    raise SystemExit(f"Could not verify {page}: {consent}")

                for action in ("accept", "reject"):
                    check_consent_click(page, action, results[action], expect_cookie)
                results["comparison"] = summarize_consent_comparison(results)
                print_detailed_audit_report(url, policy, results)
                network = baseline["network"]
                if not network["first_party_requests"] or network["third_party_requests"]:
                    raise SystemExit(f"FAIL: {page}: expected only first-party network requests")
                found = has_demo_cookie(baseline, "new_after_page_load")
                findings = align_claims(policy["claims"], baseline)
                verdict = findings[0]["status"] if findings else "no finding"
                if found != expect_cookie or verdict != expected_verdict:
                    raise SystemExit(
                        f"FAIL: {page}: expected cookie={expect_cookie} and "
                        f"verdict={expected_verdict}; got cookie={found}, verdict={verdict}"
                    )
                print(f"PASS: {page}")
            check_blocked(base_url + "/blocked")
            check_post_reject_claim(base_url)
        finally:
            server.shutdown()
    print("\nPASS: both PolicyTrace demo checks.")


if __name__ == "__main__":
    main()