from urllib.parse import urlparse

from src.alignment.cookie_evidence import (
    claim_applies_to_host, documented_cookies, print_documented_cookie_observations, related_affirmative_cookies,
)
from src.browser import consent
from src.browser.behavior_pipeline import get_website_domain, is_first_party
from src.browser.tracker_classification import (
    TRACKING_CATEGORIES,
    has_fingerprinting_signal,
)

from src.policy.action_normalizer import normalize_action
from src.policy.audit_scope import in_audit_scope


def classify_browser_evidence(
    request,
    website_domain
):
    try:
        request_domain = request.get(
            "domain"
        )

        first_party = is_first_party(
            request_domain,
            website_domain
        )

        tracker_info = request.get(
            "tracker_radar"
        )

        evidence = {
            "domain": request_domain,
            "url": request.get("url"),
            "resource_type": request.get(
                "resource_type"
            ),
            "first_party": first_party,
            "third_party": not first_party,
            "tracker_identified": False,
            "tracking_related": False,
            "tracker_owner": None,
            "tracker_categories": [],
            "fingerprinting": False
        }

        if tracker_info:

            evidence["tracker_identified"] = True

            evidence["tracker_owner"] = (
                tracker_info.get("owner")
                or tracker_info.get("display_name")
            )

            evidence["tracker_categories"] = (
                tracker_info.get("categories")
                or []
            )

            evidence["fingerprinting"] = has_fingerprinting_signal(
                tracker_info.get("fingerprinting")
            )

            normalized_categories = {
                str(category).strip().lower()
                for category in evidence["tracker_categories"]
            }

            if (
                normalized_categories.intersection(TRACKING_CATEGORIES)
                or evidence["fingerprinting"]
            ):
                evidence["tracking_related"] = True

        return evidence

    except Exception as ex:
        print(
            f"[ERROR] Browser evidence classification failed: {ex}"
        )
        return None


def collect_evidence(
    claim,
    browser_behavior
):
    try:
        website_domain = get_website_domain(
            browser_behavior.get(
                "website_url"
            )
        )

        if not website_domain:
            return []

        network = browser_behavior.get(
            "network",
            {}
        )

        requests = network.get(
            "third_party_requests",
            []
        )

        evidence = []

        for request in requests:

            classified = classify_browser_evidence(
                request,
                website_domain
            )

            if classified:
                evidence.append(
                    classified
                )

        return evidence

    except Exception as ex:
        print(
            f"[ERROR] Evidence collection failed: {ex}"
        )
        return []


def analyze_claim(
    claim,
    browser_behavior
):
    try:
        action = claim.get(
            "action"
        )

        polarity = claim.get(
            "polarity"
        )

        condition = claim.get(
            "condition"
        )

        evidence = collect_evidence(
            claim,
            browser_behavior
        )

        tracking_evidence = [
            item
            for item in evidence
            if item.get("tracking_related")
        ]

        # ----------------------------------------
        # COLLECT
        # ----------------------------------------

        if action == "collect":

            return {
                "claim": claim,
                "status": "insufficient_evidence",
                "reason": (
                    "Browser activity was observed, "
                    "but current evidence does not directly "
                    "prove collection of the policy data."
                ),
                "evidence": tracking_evidence
            }

        # ----------------------------------------
        # RETAIN
        # ----------------------------------------

        if action == "retain":

            cookies = browser_behavior.get(
                "cookies",
                {}
            )

            new_cookies = cookies.get(
                "new_after_page_load",
                []
            )

            if new_cookies:

                return {
                    "claim": claim,
                    "status": "observed_activity",
                    "reason": (
                        "Cookies were created during page load. "
                        "This is related browser activity, but "
                        "does not prove retention of the "
                        "personal data described by the claim."
                    ),
                    "evidence": []
                }

            return {
                "claim": claim,
                "status": "insufficient_evidence",
                "reason": (
                    "No browser evidence currently proves "
                    "retention of the policy data."
                ),
                "evidence": []
            }

        # ----------------------------------------
        # SHARE
        # ----------------------------------------

        if action == "share":

            if tracking_evidence:

                if polarity == "denies":

                    return {
                        "claim": claim,
                        "status": "observed_activity",
                        "reason": (
                            "Third-party tracking-related "
                            "communication was observed, but "
                            "the available evidence does not "
                            "prove that the policy data was shared."
                        ),
                        "evidence": tracking_evidence
                    }

                if condition:
                    consent = browser_behavior.get("consent", {})
                    consent_clicked = consent.get("clicked", False)
                    

                    if not consent_clicked:

                        return {
                            "claim": claim,
                            "status": "observed_activity",
                            "reason": (
                                "Third-party tracking-related "
                                "communication was observed "
                                "without a recognized consent "
                                "action. This does not prove "
                                "personal-data sharing."
                            ),
                            "evidence": tracking_evidence
                        }

                return {
                    "claim": claim,
                    "status": "observed_activity",
                    "reason": (
                        "Third-party tracking-related "
                        "communication was observed, but "
                        "the available evidence does not "
                        "prove that personal data was shared."
                    ),
                    "evidence": tracking_evidence
                }

            return {
                "claim": claim,
                "status": "insufficient_evidence",
                "reason": (
                    "No relevant browser evidence was observed "
                    "for the sharing claim."
                ),
                "evidence": []
            }

        # ----------------------------------------
        # USE
        # ----------------------------------------

        if action == "use":

            if tracking_evidence:

                return {
                    "claim": claim,
                    "status": "observed_activity",
                    "reason": (
                        "Tracking-related browser activity "
                        "was observed, but it does not prove "
                        "the specific use described by the "
                        "policy claim."
                    ),
                    "evidence": tracking_evidence
                }

            return {
                "claim": claim,
                "status": "insufficient_evidence",
                "reason": (
                    "No browser evidence currently proves "
                    "the specific use described by the claim."
                ),
                "evidence": []
            }

        # ----------------------------------------
        # SELL
        # ----------------------------------------

        if action == "sell":

            return {
                "claim": claim,
                "status": "insufficient_evidence",
                "reason": (
                    "Current browser evidence cannot establish "
                    "that personal data was sold."
                ),
                "evidence": []
            }

        return {
            "claim": claim,
            "status": "insufficient_evidence",
            "reason": (
                "Current evidence is insufficient to align "
                "this policy action."
            ),
            "evidence": evidence
        }

    except Exception as ex:
        print(
            f"[ERROR] Claim analysis failed: {ex}"
        )

        return {
            "claim": claim,
            "status": "analysis_error",
            "reason": str(ex),
            "evidence": []
        }


def match_pre_consent_advertising_cookie(claim, browser_behavior):
    """Match a narrow cookie promise against known cookie evidence."""
    if (
        claim.get("polarity") != "denies"
        or claim.get("action") not in {"set", "place", "use", "retain"}
        or str(claim.get("data_object") or "").strip().lower()
        not in {"advertising cookies", "advertising cookie"}
        or str(claim.get("condition") or "").strip().lower()
        not in {"before consent", "before you accept them", "before you accept"}
        or claim.get("entity")
    ):
        return []

    consent = browser_behavior.get("consent") or {}
    if (
        browser_behavior.get("action") is not None
        or consent.get("status") != "not_requested"
        or "accept" not in consent.get("recognised_actions", [])
    ):
        return []

    # A name alone does not establish a cookie's purpose. This verified
    # fixture classification applies only to our local demo, not public sites.
    website = urlparse(browser_behavior.get("website_url") or "")
    if website.hostname != "127.0.0.1" or website.path not in {
        "/wait-for-consent.html", "/cookie-before-consent.html"
    }:
        return []

    return [
        {"name": item["name"], "domain": item["domain"], "path": item.get("path")}
        for item in browser_behavior.get("cookies", {}).get("new_after_page_load", [])
        if item.get("name") == "policytrace_demo_ad"
        and item.get("domain") == "127.0.0.1"
    ]


def assess_after_reject_cookie_claim(claim, reject_behavior):
    """Use post-click cookie evidence only for an explicit advertising-cookie denial."""
    if (
        claim.get("polarity") != "denies"
        or claim.get("action") not in {"set", "place", "use"}
        or str(claim.get("data_object") or "").strip().lower()
        not in {"advertising cookies", "advertising cookie"}
        or str(claim.get("condition") or "").strip(" ,.;").lower()
        not in {
            "after you reject advertising cookies",
            "after rejecting advertising cookies",
            "if you reject advertising cookies",
        }
        or claim.get("entity")
        or str(claim.get("actor") or "").strip().lower() not in {"", "we", "us", "our company"}
    ):
        return None

    def finding(status, reason, cookies=None):
        cookies = cookies or []
        return {
            "claim": claim,
            "status": status,
            "reason": reason,
            "evidence": cookies,
            "evidence_phase": "after Reject",
            "evidence_tiers": {"cookie_activity": cookies},
        }

    behavior = reject_behavior or {}
    consent = behavior.get("consent") or {}
    if (
        consent.get("action") != "reject"
        or not consent.get("clicked")
        or consent.get("status") != "clicked"
        or consent.get("post_click_controls") != "recognised_controls_no_longer_visible"
    ):
        return finding(
            "not_verifiable_with_current_test",
            "The Reject click and subsequent disappearance of the consent controls were not both observed.",
        )

    # The controlled fixture has a known purpose. On public sites require the
    # site's own documentation, not a vendor-name inference, for a mismatch.
    page = urlparse(behavior.get("website_url") or "")
    if page.hostname != "127.0.0.1" or page.path != "/cookie-after-reject.html":
        matches = documented_cookies(behavior, "new_after_action")
        site_documented = [item for item in matches if item["source_type"] == "site policy"]
        known_actor = str(claim.get("actor") or "").strip().lower() in {"we", "us", "our company"}
        if site_documented and known_actor and claim_applies_to_host(claim, behavior):
            return finding(
                "potential_mismatch",
                "A site-documented advertising measurement cookie was first observed after the Reject click. The saved consent state was not verified.",
                site_documented,
            )
        return finding(
            "not_verifiable_with_current_test",
            "No new site-documented advertising cookie with a matched policy actor was observed after Reject. This does not prove compliance.",
            matches,
        )

    cookies = [
        {"name": item["name"], "domain": item["domain"]}
        for item in behavior.get("cookies", {}).get("new_after_action", [])
        if item.get("name") == "policytrace_demo_ad"
        and item.get("domain") == "127.0.0.1"
    ]
    if cookies:
        return finding(
            "potential_mismatch",
            "Known demo advertising cookie first observed after clicking Reject: policytrace_demo_ad.",
            cookies,
        )
    return finding(
        "not_verifiable_with_current_test",
        "No new known advertising cookie was observed after Reject in this run. This does not prove compliance.",
    )


def analyze_claim_evidence_aware(claim, browser_behavior, reject_behavior=None, accept_behavior=None):
    """Align conservatively: requests and cookies are not personal data."""
    normalized_claim = dict(claim)
    action = normalize_action(normalized_claim.get("action"))
    if action:
        normalized_claim["action"] = action

    after_reject = assess_after_reject_cookie_claim(normalized_claim, reject_behavior)
    if after_reject is not None:
        return after_reject

    related = related_affirmative_cookies(normalized_claim, browser_behavior, accept_behavior, reject_behavior)
    if related:
        return {
            "claim": normalized_claim,
            "status": "observed_related_cookie",
            "reason": "Browser cookie presence matches the documented category. Actual use or transmission was not verified.",
            "evidence": related,
            "evidence_tiers": {"cookie_activity": related},
        }
    network_evidence = collect_evidence(normalized_claim, browser_behavior)
    tracking_evidence = [
        item for item in network_evidence
        if item.get("tracking_related")
    ]
    cookie_evidence = browser_behavior.get("cookies", {}).get(
        "new_after_page_load", []
    )

    # Payload inspection is intentionally disabled in this demo. This list is
    # reserved for future explicit, action-labelled evidence only.
    payload_evidence = browser_behavior.get("payload_evidence", [])
    evidence_tiers = {
        "network_activity": network_evidence,
        "cookie_activity": cookie_evidence,
        "personal_data_payload": payload_evidence,
    }

    matching_cookies = match_pre_consent_advertising_cookie(
        normalized_claim, browser_behavior
    )
    if matching_cookies:
        return {
            "claim": normalized_claim,
            "status": "potential_mismatch",
            "reason": (
                "Known demo advertising cookie set before consent: "
                + ", ".join(item["name"] for item in matching_cookies)
                + "."
            ),
            "evidence": matching_cookies,
            "evidence_tiers": evidence_tiers,
        }

    direct_action_evidence = [
        item for item in payload_evidence
        if isinstance(item, dict) and item.get("action") == action
    ]

    if (
        normalized_claim.get("polarity") == "denies"
        and direct_action_evidence
    ):
        return {
            "claim": normalized_claim,
            "status": "potential_mismatch",
            "reason": (
                "Direct, action-labelled personal-data evidence was observed "
                "for an action the policy denies."
            ),
            "evidence": direct_action_evidence,
            "evidence_tiers": evidence_tiers,
        }

    if direct_action_evidence:
        return {
            "claim": normalized_claim,
            "status": "verified",
            "reason": (
                "Direct, action-labelled personal-data evidence supports "
                "this policy claim."
            ),
            "evidence": direct_action_evidence,
            "evidence_tiers": evidence_tiers,
        }

    if action == "retain" and cookie_evidence:
        return {
            "claim": normalized_claim,
            "status": "not_verifiable_with_current_test",
            "reason": (
                "Cookies were created during page load. This does not prove "
                "retention of the personal data described by the policy."
            ),
            "evidence": [],
            "evidence_tiers": evidence_tiers,
        }

    if action in {"collect", "share", "use"}:
        return {
            "claim": normalized_claim,
            "status": "not_verifiable_with_current_test",
            "reason": (
                "The current audit observed page-load traffic only. It did "
                "not submit data or inspect a matching personal-data payload, "
                f"so {action} cannot be verified."
            ),
            "evidence": [],
            "evidence_tiers": evidence_tiers,
        }

    if tracking_evidence:
        return {
            "claim": normalized_claim,
            "status": "observed_activity",
            "reason": (
                "Third-party tracking-related network activity was observed, "
                "but it does not prove personal-data collection, sharing, "
                "retention, or use."
            ),
            "evidence": tracking_evidence,
            "evidence_tiers": evidence_tiers,
        }

    return {
        "claim": normalized_claim,
        "status": "insufficient_evidence",
        "reason": (
            "No direct personal-data evidence was observed for this policy "
            "claim."
        ),
        "evidence": [],
        "evidence_tiers": evidence_tiers,
    }


def align_claims(
    policy_claims,
    browser_behavior,
    reject_behavior=None,
    accept_behavior=None,
):
    try:
        findings = []

        for claim in policy_claims:

            finding = analyze_claim_evidence_aware(
                claim,
                browser_behavior,
                reject_behavior,
                accept_behavior,
            )

            findings.append(
                finding
            )

        return findings

    except Exception as ex:
        print(
            f"[ERROR] Alignment failed: {ex}"
        )
        return []


def summarize_findings(findings):
    try:
        summary = {
            "supported": 0,
            "potential_mismatch": 0,
            "observed_activity": 0,
            "insufficient_evidence": 0,
            "analysis_error": 0
        }

        for finding in findings:

            status = finding.get(
                "status"
            )

            if status in summary:
                summary[status] += 1

        return summary

    except Exception as ex:
        print(
            f"[ERROR] Finding summary failed: {ex}"
        )
        return {}


def print_alignment_results(findings):
    try:
        print("\n")
        print("=" * 60)
        print("ALIGNMENT FINDINGS")
        print("=" * 60)

        for index, finding in enumerate(
            findings,
            start=1
        ):

            claim = finding.get(
                "claim",
                {}
            )

            print("\n" + "-" * 60)
            print(f"CLAIM {index}")
            print("-" * 60)

            print(
                "Action       :",
                claim.get("action")
            )

            print(
                "Polarity     :",
                claim.get("polarity")
            )

            print(
                "Data object  :",
                claim.get("data_object")
            )

            print(
                "Condition    :",
                claim.get("condition")
            )

            print(
                "Entity       :",
                claim.get("entity")
            )

            print(
                "\nStatus       :",
                finding.get("status", "").upper()
            )

            print(
                "Reason       :",
                finding.get("reason")
            )

            evidence_tiers = finding.get("evidence_tiers", {})
            print(
                "Evidence tiers: network={}, cookies={}, direct payload={}".format(
                    len(evidence_tiers.get("network_activity", [])),
                    len(evidence_tiers.get("cookie_activity", [])),
                    len(evidence_tiers.get("personal_data_payload", [])),
                )
            )

            evidence = finding.get(
                "evidence",
                []
            )

            if evidence:

                print("\nEvidence:")

                shown = set()

                for item in evidence:

                    domain = item.get(
                        "domain"
                    )

                    if domain in shown:
                        continue

                    shown.add(domain)

                    print(
                        f"  - {domain}"
                    )

                    owner = item.get(
                        "tracker_owner"
                    )

                    categories = item.get(
                        "tracker_categories",
                        []
                    )

                    if owner:
                        print(
                            f"    Owner      : {owner}"
                        )

                    if categories:
                        print(
                            "    Categories : "
                            + ", ".join(categories)
                        )

            else:
                print(
                    "\nEvidence      : None"
                )

        print("\n")
        print("=" * 60)
        print("SUMMARY")
        print("=" * 60)

        summary = summarize_findings(
            findings
        )

        for status, count in summary.items():

            print(
                f"{status.replace('_', ' ').title():25}: {count}"
            )

    except Exception as ex:
        print(
            f"[ERROR] Could not print alignment results: {ex}"
        )

if __name__ == "__legacy_report__":

    from src.policy.pipeline import analyze_website_policy
    from src.browser.behavior_pipeline import run_all_behavior_tests

    website_url = "https://vtpoddar.com"

    print("\n")
    print("=" * 60)
    print("POLICY ANALYSIS")
    print("=" * 60)

    policy_result = analyze_website_policy(
        website_url
    )

    policy_claims = policy_result.get(
        "claims",
        []
    )

    print(
        "\nPrivacy Policy:",
        policy_result.get("privacy_policy_url")
    )

    print(
        "\nNormalized Policy Claims:",
        len(policy_claims)
    )

    # Print claims ONLY
    for index, claim in enumerate(
        policy_claims,
        start=1
    ):
        print(
            f"\nClaim {index}:"
        )

        print(
            f"  Policy statement: {claim.get('sentence')}"
        )

        print(
            f"  Action          : {claim.get('action')}"
        )

        print(
            f"  Polarity        : {claim.get('polarity')}"
        )

        print(
            f"  Data object     : {claim.get('data_object')}"
        )

        print(
            f"  Condition       : {claim.get('condition')}"
        )

        print(
            f"  Entity          : {claim.get('entity')}"
        )

    # ------------------------------------------
    # BROWSER BEHAVIOR
    # ------------------------------------------

    print("\n")
    print("=" * 60)
    print("BROWSER BEHAVIOR")
    print("=" * 60)

    behavior_results = run_all_behavior_tests(
        website_url
    )

    for state in ("pre_consent", "accept", "reject"):

        browser_behavior = behavior_results.get(
            state,
            {}
        )

        print("\n")
        print("=" * 60)
        print(f"BROWSER BEHAVIOR: {state.upper()}")
        print("=" * 60)

        print(
            "First-party requests:",
            len(
                browser_behavior["network"]["first_party_requests"]
            )
        )

        print(
            "Third-party requests:",
            len(
                browser_behavior["network"]["third_party_requests"]
            )
        )

        print(
            "Cookies after page load:",
            len(
                browser_behavior["cookies"]["after_page_load"]
            )
        )

        consent = browser_behavior.get(
            "consent",
            {}
        )

        print(
            "Consent status:",
            consent.get("status")
        )

        print(
            "Consent clicked:",
            consent.get("clicked")
        )

        if consent.get("matched_label"):
            print(
                "Matched button:",
                consent.get("matched_label")
            )

        # ------------------------------------------
        # ALIGNMENT
        # ------------------------------------------

        print("\n")
        print("=" * 60)
        print(f"ALIGNMENT: {state.upper()}")
        print("=" * 60)

        findings = align_claims(
            policy_claims,
            browser_behavior
        )

        print_alignment_results(
            findings
        )

    # ------------------------------------------
    # CONSENT-STATE COMPARISON
    # ------------------------------------------

    comparison = behavior_results.get(
        "comparison",
        {}
    )

    print("\n" + "=" * 60)
    print("CONSENT-STATE COMPARISON")
    print("=" * 60)

    print(
        "Likely tracking domains before consent:",
        ", ".join(
            comparison.get(
                "pre_consent_likely_tracking_domains",
                []
            )
        ) or "None observed",
    )

    for action, result in comparison.get(
        "actions",
        {}
    ).items():

        print(
            f"\n{action.upper()}: {result.get('message')}"
        )

        domains = result.get(
            "new_likely_tracking_domains",
            []
        )

        print(
            "New likely tracking domains after action:",
            ", ".join(domains) or "None observed",
        )


def claim_interpretation(claim):
    """Render structured extraction as fixed, non-LLM explanatory text."""
    action_words = {
        "collect": "collect",
        "retain": "retain or store",
        "share": "share",
        "use": "use",
        "sell": "sell",
    }
    action = action_words.get(claim.get("action"), claim.get("action"))
    data_object = claim.get("data_object") or "the relevant information"
    entity = claim.get("entity")
    condition = claim.get("condition")
    actor = " ".join(str(claim.get("actor") or "").split())

    phrase = f"{action} {data_object}"
    if entity and claim.get("action") == "share":
        phrase += f" with {entity}"

    denial = claim.get("polarity") == "denies"
    if actor.casefold() in {"we", "us", "our company"}:
        text = f"The website says it {'does not' if denial else 'may'} {phrase}."
    elif not actor:
        text = f"The policy {'denies the practice' if denial else 'describes a practice'}: {phrase}. Actor not specified."
    elif denial:
        text = f"The policy denies this practice for {actor}: {phrase}."
    else:
        text = f"The policy says {actor} may {phrase}."

    if condition:
        text += f" This statement applies {condition}."

    return text


def print_consent_comparison(behavior_results, baseline_status):
    comparison = behavior_results.get("comparison", {})
    actions = comparison.get("actions", {})

    print("\nCONSENT COMPARISON")
    for action, label in (("accept", "Accept"), ("reject", "Reject")):
        result = actions.get(action, {})
        phase = behavior_results.get(action, {})
        consent = phase.get("consent", {})
        if result.get("confirmed"):
            print(f"{label}: Click confirmed (saved choice not verified)")
            print_consent_diagnostics(phase, consent)
            observed = ", ".join(result["post_action_likely_tracking_domains"])
            new = ", ".join(result["new_likely_tracking_domains"])
            print("  Likely tracking domains observed after click:", observed or "None observed")
            print("  First observed after click in this session:", new or "None observed")
            print("  New cookies observed after click:", result["new_cookies_after_action"])
            for cookie in result.get("new_cookie_details", []):
                print(f"    {cookie['name']} ({cookie['domain']})")
            continue

        status = result.get("status", "not_run")
        if baseline_status == "BLOCKED" and status == "not_run":
            print(f"{label}: Not run (baseline blocked)")
            continue
        if baseline_status == "NOT_TESTABLE" and status == "not_run":
            status = "NOT_TESTABLE"
        http_status = behavior_results.get(action, {}).get("http_status")
        explanation = {
            "BLOCKED": f"BLOCKED (HTTP {http_status})" if http_status else "BLOCKED",
            "NOT_TESTABLE": "NOT_TESTABLE (no recognised consent controls)",
            "not_found": "NOT_TESTABLE (consent button not found)",
            "preference_choice_not_found": "NOT_TESTABLE (no explicit choice in preferences)",
            "click_failed": "NOT_TESTABLE (consent choice unconfirmed)",
            "browser_test_failed": "Browser test failed",
            "not_run": "Not run",
        }.get(status, "Consent click unconfirmed")
        print(f"{label}: {explanation}")
        print_consent_diagnostics(phase, consent)


def print_consent_diagnostics(phase, consent):
    if phase.get("final_page"):
        print("  Page:", phase["final_page"], f"(HTTP {phase['http_status']})" if phase.get("http_status") else "")
    if "recognised_actions" in consent:
        print("  Recognised choices before click:", ", ".join(consent["recognised_actions"]) or "None")
    preferences = consent.get("preferences", {})
    if preferences.get("status") in {"opened", "open_failed"}:
        result = "Clicked" if preferences["status"] == "opened" else "Could not click"
        print("  Preferences:", result, preferences.get("label") or "")
    if consent.get("matched_label"):
        print("  Matched button:", consent["matched_label"])
    if consent.get("post_click_controls"):
        remaining = consent["post_click_controls"] == "recognised_controls_still_visible"
        print("  Recognised controls after click:", "Still visible" if remaining else "No longer visible")


def print_detailed_audit_report(website_url, policy_result, behavior_results):
    """Print one report with policy claims and the available browser evidence."""
    scope = policy_result.get("scope", "all")
    all_claims = policy_result.get("claims", [])
    policy_claims = [
        claim for claim in all_claims
        if in_audit_scope(claim.get("data_object"), scope)
    ]
    outside_scope = len(all_claims) - len(policy_claims)
    policy_only = behavior_results is None
    baseline = None if policy_only else behavior_results.get("pre_consent")
    baseline_status = (baseline or {}).get("consent", {}).get("status")
    baseline_available = bool(baseline) and baseline_status not in {"BLOCKED", "browser_test_failed"}
    print("\n" + "=" * 68)
    print("POLICYTRACE POLICY ANALYSIS" if policy_only else "POLICYTRACE AUDIT REPORT")
    print("=" * 68)
    if not policy_only:
        print("Website:", website_url)
    print(f"{policy_result.get('policy_kind', 'Privacy policy')}:", policy_result.get("privacy_policy_url") or "Not found")
    if policy_result.get("policy_discovery"):
        print("Policy discovery:", policy_result["policy_discovery"])
    if policy_result.get("policy_coverage"):
        print("Policy coverage:", policy_result["policy_coverage"])
        for doc in policy_result.get("policy_documents", []):
            print(f"  {doc['kind']}: {doc['url']} ({doc['claims']} extracted claims)")
        for doc in policy_result.get("policy_documents_skipped", []):
            print(f"  Not analyzed: {doc['url']} ({doc['reason']})")
    print("Audit scope:", "Cookie claims" if scope == "cookies" else "All extracted claims")
    print(f"Claims in scope: {len(policy_claims)}/{len(all_claims)}")
    if outside_scope:
        print("\nOUT OF SCOPE")
        print(f"{outside_scope} other claim(s) were extracted but not assessed.")
        print("Use --scope all to show them.")

    if policy_only:
        print("Policy text extracted:", len(policy_result["policy_text"]), "characters")
        print("\nPOLICY CLAIMS")
    else:
        print("\nBASELINE BROWSER TEST")
        if baseline_available:
            if baseline_status == "NOT_TESTABLE":
                print("Consent: NOT_TESTABLE (no recognised consent controls)")
            network = baseline.get("network", {})
            cookies = baseline.get("cookies", {})
            print("First-party requests:", len(network.get("first_party_requests", [])))
            print("Third-party requests:", len(network.get("third_party_requests", [])))
            print("Cookies created:", len(cookies.get("new_after_page_load", [])))
            comparison = behavior_results.get("comparison", {})
            domains = comparison.get("pre_consent_likely_tracking_domains", [])
            print("Likely tracking domains before consent:", ", ".join(domains) or "None observed")
            print("Direct personal-data evidence: Not observed")
        elif baseline_status == "BLOCKED":
            print(f"Status: BLOCKED (HTTP {baseline['http_status']})")
        elif baseline_status == "browser_test_failed":
            http_status = baseline.get("http_status")
            print(f"Status: Browser test failed (HTTP {http_status})" if http_status else "Status: Browser test failed")
        else:
            print("Status: Browser results unavailable")

        print_consent_comparison(behavior_results, baseline_status)
        if baseline_available:
            print_documented_cookie_observations(behavior_results)
            print("\nPOLICY CLAIMS AND AUDIT RESULTS")
        else:
            print("\nPOLICY CLAIMS (baseline assessment unavailable)")

    if not policy_claims:
        if outside_scope:
            print("No extracted claims matched this scope; this is not a pass or fail.")
        else:
            print("No concrete privacy-practice claims could be extracted.")
        return

    findings = (
        align_claims(policy_claims, baseline, behavior_results.get("reject"), behavior_results.get("accept"))
        if baseline_available else []
    )
    # Group identical policy quotes without combining their verdicts.
    grouped = {}
    for index, claim in enumerate(policy_claims, start=1):
        quote = claim.get("sentence")
        key = claim.get("source_url"), (quote if quote else index)
        grouped.setdefault(key, []).append((index, claim))
    for (source_url, quote), entries in grouped.items():
        print("\n" + "-" * 68)
        if source_url:
            print("Policy source:", source_url)
        print("Policy wording:", quote if isinstance(quote, str) else "Not available")
        for index, claim in entries:
            print(f"\nCLAIM C{index:02d}: {claim_interpretation(claim)}")
            print("\nStructured extraction")
            print("Actor:", claim.get("actor") or "Not specified")
            print("Action:", claim.get("action") or "Not specified")
            print("Polarity:", claim.get("polarity") or "Not specified")
            print("Data object:", claim.get("data_object") or "Not specified")
            print("Condition:", claim.get("condition") or "Not specified")
            print("Entity:", claim.get("entity") or "Not specified")
            if not baseline_available:
                continue

            if index > len(findings):
                print("\nAudit result: ANALYSIS_ERROR")
                continue

            finding = findings[index - 1]
            print("\nAudit result:", finding.get("status", "unknown").upper())
            print("Why:", finding.get("reason") or "No explanation available")
            if finding.get("evidence_phase"):
                print("Evidence phase:", finding["evidence_phase"])

            evidence_tiers = finding.get("evidence_tiers", {})
            print(
                "Evidence observed: network={}, cookies={}, direct personal-data={}".format(
                    len(evidence_tiers.get("network_activity", [])),
                    len(evidence_tiers.get("cookie_activity", [])),
                    len(evidence_tiers.get("personal_data_payload", [])),
                )
            )

            domains = []
            for item in finding.get("evidence", []):
                if item.get("purpose_source"):
                    phase = item.get("phase") or finding.get("evidence_phase") or "observed"
                    print(f"  Cookie evidence ({phase}): {item['name']} ({item['domain']})")
                    print(f"  Purpose reference ({item['source_type']}): {item['purpose_source']}")
                domain = item.get("domain")
                if domain and domain not in domains:
                    domains.append(domain)
            if domains:
                print("Domains in the matching evidence:", ", ".join(domains))


def main():
    import argparse

    from src.policy.pipeline import analyze_website_policy, normalize_web_url

    parser = argparse.ArgumentParser(
        description="Analyze a privacy policy or audit a website.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        help="Website domain or direct privacy policy URL.",
    )
    parser.add_argument(
        "--url",
        help="Website domain or direct privacy policy URL.",
    )
    parser.add_argument(
        "--policy-url",
        help="Privacy policy URL to use for a website audit.",
    )
    parser.add_argument(
        "--scope", choices=("cookies", "all"), default="cookies",
        help="Show cookie-related claims by default, or use all for the full report.",
    )
    args = parser.parse_args()

    if args.target is not None and args.url is not None:
        parser.error("Use either the positional target or --url.")
    try:
        target = args.target if args.target is not None else args.url
        website_url = normalize_web_url(target if target is not None else "https://vtpoddar.com")
        policy_url = normalize_web_url(args.policy_url) if args.policy_url is not None else None
    except ValueError as ex:
        parser.error(str(ex))

    policy_result = analyze_website_policy(
        website_url, policy_url=policy_url, scope=args.scope, multi_document=True,
    )
    if policy_result.get("policy_only"):
        print_detailed_audit_report(website_url, policy_result, None)
        return

    from src.browser.behavior_pipeline import run_all_behavior_tests

    behavior_results = run_all_behavior_tests(website_url)
    print_detailed_audit_report(website_url, policy_result, behavior_results)


if __name__ == "__main__":
    main()
