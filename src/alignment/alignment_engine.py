from src.alignment.cookie_evidence import (
    claim_applies_to_host, documented_cookies, print_documented_cookie_observations, related_affirmative_cookies,
)
from src.browser.behavior_pipeline import get_website_domain, is_first_party
from src.browser.tracker_classification import (
    is_likely_tracking_request,
    tracker_details,
    has_fingerprinting_signal,
)

from src.alignment.consent_timing import observed_after_accept
from src.alignment.named_cookies import named_cookie_observations
from src.alignment.listed_cookies import listed_cookie_match
from src.alignment.cookie_gaps import cookie_gap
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

            evidence["tracking_related"] = is_likely_tracking_request(request)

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
        if not browser_behavior.get("website_url"):
            return []
        website_domain = get_website_domain(browser_behavior["website_url"])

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


def assess_cookie_denial(claim, baseline, reject):
    """Only link explicit denials, the relevant phase and a named, documented cookie."""
    if (claim.get("permission") or claim.get("qualifier") or claim.get("polarity") != "denies" or claim.get("action") not in {"set", "place", "use"}
            or str(claim.get("data_object") or "").strip().lower() not in {
                "advertising cookie", "advertising cookies", "marketing cookie", "marketing cookies"}
            or claim.get("entity")):
        return None

    condition = str(claim.get("condition") or "").strip(" ,.;").lower()
    if condition in {"before consent", "before your consent", "before you accept them",
                     "before you accept", "without consent", "without your consent"}:
        behavior = baseline or {}
        consent = behavior.get("consent", {})
        phase, snapshot = "before consent", "new_after_page_load"
        ready = (behavior.get("action") is None and not consent.get("clicked")
                 and consent.get("status") == "not_requested"
                 and "accept" in consent.get("recognised_actions", []))
    elif condition in {"after you reject advertising cookies", "after rejecting advertising cookies",
                       "if you reject advertising cookies"}:
        behavior = reject or {}
        consent = behavior.get("consent", {})
        phase, snapshot = "after Reject", "new_after_action"
        ready = (consent.get("action") == "reject" and consent.get("clicked") is True
                 and consent.get("status") == "clicked"
                 and consent.get("post_click_controls") == "recognised_controls_no_longer_visible")
    else:
        return None

    matched = []
    reason = "The required consent state was not observed. No conclusion can be drawn."
    if ready:
        reason = ("No new advertising cookie matched the policy source, actor and documented purpose "
                  "in this phase. This does not establish compliance.")
        if (str(claim.get("actor") or "").strip().lower() in {"we", "us", "our company"}
                and claim_applies_to_host(claim, behavior)):
            matched = [item for item in documented_cookies(behavior, snapshot, claim)
                       if item["source_type"] == "site policy"]
        if matched:
            names = ", ".join(item["name"] for item in matched)
            reason = f"Documented advertising cookie first observed {phase}: {names}. "
            reason += "The saved choice and actual data use were not verified."
    return {"claim": claim, "status": "potential_mismatch" if matched else "not_verifiable_with_current_test",
            "reason": reason, "evidence_phase": phase, "evidence": matched,
            "evidence_tiers": {"cookie_activity": matched}}


def matches_direct_evidence(claim, item):
    """Synthetic direct evidence must match every field, including provenance."""
    if claim.get("qualifier") or claim.get("permission"):
        return False
    if not isinstance(item, dict) or claim.get("polarity") not in {"affirms", "denies"}:
        return False
    required = ("actor", "action", "data_object", "source_url")
    return (all(isinstance(claim.get(k), str) and claim[k].strip() for k in required)
            and all(k in item and item[k] == claim.get(k) for k in (*required, "condition", "entity")))


def analyze_claim_evidence_aware(claim, browser_behavior, reject_behavior=None, accept_behavior=None):
    """Align conservatively: requests and cookies are not personal data."""
    normalized_claim = dict(claim)
    action = normalize_action(normalized_claim.get("action"))
    if action:
        normalized_claim["action"] = action

    timing = observed_after_accept(
        normalized_claim, browser_behavior, accept=accept_behavior, reject=reject_behavior
    )
    if timing is not None:
        return timing

    denial = assess_cookie_denial(normalized_claim, browser_behavior, reject_behavior)
    if denial is not None:
        return denial

    from src.alignment.cookie_phases import related_analytics_cookies
    listed = listed_cookie_match(normalized_claim, browser_behavior, accept_behavior, reject_behavior)
    if listed is not None:
        return listed
    # For a split object the full quote also names its siblings. Never use
    # a sentence-wide fallback to assign another object's cookie to this one.
    component = normalized_claim.get("cookie_component")
    related = [] if component else related_affirmative_cookies(
        normalized_claim, browser_behavior, accept_behavior, reject_behavior)
    if not related and not component:
        related = related_analytics_cookies(normalized_claim, browser_behavior, accept_behavior, reject_behavior)
    if not related and not component:
        related = named_cookie_observations(normalized_claim, browser_behavior, accept_behavior, reject_behavior)
        if related:
            return {
                "claim": normalized_claim,
                "status": "observed_related_cookie",
                "reason": "The browser observed the exact cookie name stated in the policy. "
                          "Its purpose, data use and transmission remain unverified.",
                "evidence": related,
                "evidence_tiers": {"cookie_activity": related},
            }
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

    direct_action_evidence = [
        item for item in payload_evidence
        if matches_direct_evidence(normalized_claim, item)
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

    gap = cookie_gap(normalized_claim)
    if gap:
        return {
            "claim": normalized_claim,
            "status": "not_verifiable_with_current_test" if action == "use" else "insufficient_evidence",
            "reason": gap,
            "evidence": [],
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
                "The browser test did "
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
            "verified": 0,
            "not_verifiable_with_current_test": 0,
            "observed_related_cookie": 0,
            "observed_activity": 0,
            "insufficient_evidence": 0,
            "analysis_error": 0
        }

        for finding in findings:

            status = finding.get(
                "status"
            )

            if isinstance(status, str) and status:
                summary[status] = summary.get(status, 0) + 1
            else:
                summary["analysis_error"] = summary.get("analysis_error", 0) + 1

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

    if claim.get("qualifier"):
        phrase += " " + claim["qualifier"]
    denial = claim.get("polarity") == "denies"
    if claim.get("permission"):
        verb = "does not allow" if denial else "allows"
        text = f"The policy {verb} {actor or 'the named party'} to {phrase}."
    elif actor.casefold() in {"we", "us", "our company"}:
        text = f"The website says it {'does not' if denial else 'may'} {phrase}."
    elif not actor:
        text = f"The policy {'denies the practice' if denial else 'describes a practice'}: {phrase}. Actor not specified."
    elif denial:
        text = f"The policy denies this practice for {actor}: {phrase}."
    else:
        text = f"The policy says {actor} may {phrase}."

    if condition:
        if condition.startswith(("If ", "Unless ", "Before ", "After ", "Without ")):
            condition = condition[0].lower() + condition[1:]
        text += f" This statement applies {condition}."

    return text


def print_tracker_details(visits):
    """Use the same per-visit domain summary as the dashboard."""
    for phase, label in (("pre_consent", "Page load"), ("accept", "After Accept"),
                         ("reject", "After Reject")):
        visit = visits.get(phase) or {}
        consent = visit.get("consent") or {}
        if consent.get("status") in {"BLOCKED", "browser_test_failed"}:
            continue
        if phase != "pre_consent" and not (
            consent.get("clicked") is True and consent.get("status") == "clicked"
            and consent.get("action") == phase
        ):
            continue
        key = "third_party_requests" if phase == "pre_consent" else "post_action_third_party_requests"
        requests = (visit.get("network") or {}).get(key)
        if not isinstance(requests, list) or not requests:
            continue
        print(f"\n{label} | Tracker Radar domain references")
        for row in tracker_details(requests):
            owner = row.get("owner") or ("Owner unknown" if row["matched"] else "No record available")
            categories = ", ".join(row.get("categories", [])) or "Category unknown"
            print(f"  {row['domain']} ({row['requests']}) | {owner} | {categories}")
        print("Domain categories alone do not establish what data was sent.")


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
    baseline_available = baseline_status in {"NOT_TESTABLE", "not_requested"}
    print("\n" + "=" * 68)
    print("POLICYTRACE POLICY ANALYSIS" if policy_only else "POLICYTRACE AUDIT REPORT")
    print("=" * 68)
    if not policy_only:
        print("Website:", website_url)
    print(f"{policy_result.get('policy_kind', 'Privacy policy')}:", policy_result.get("privacy_policy_url") or "Not found")
    if policy_result.get("policy_status"):
        print("Policy status:", policy_result["policy_status"], policy_result.get("policy_error", ""))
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
        if baseline and baseline.get("http_status") is not None:
            print("Landing page HTTP status:", baseline["http_status"])
        if baseline_available or baseline_status == "PARTIAL":
            if baseline_status == "PARTIAL":
                print("PARTIAL: Page loading timed out. Only activity captured so far is shown.")
                print("Consent tests and policy comparison skipped.")
            if baseline_status == "NOT_TESTABLE":
                print("Consent: NOT_TESTABLE (no recognised consent controls)")
            network = baseline.get("network", {})
            cookies = baseline.get("cookies", {})
            def measured(items):
                return len(items) if isinstance(items, list) else "Unavailable"
            print("First-party requests:", measured(network.get("first_party_requests")))
            print("Third-party requests:", measured(network.get("third_party_requests")))
            print("Cookies created:", measured(cookies.get("new_after_page_load")))
            third_parties = sorted({
                item["domain"] for item in network.get("third_party_requests", [])
                if item.get("domain")
            })
            if third_parties:
                print("Third party domains (purpose unconfirmed):", ", ".join(third_parties))
            comparison = behavior_results.get("comparison", {})
            domains = comparison.get("pre_consent_likely_tracking_domains", [])
            if "third_party_requests" in network:
                print("Likely tracking domains on initial load:", ", ".join(domains) or "None observed")
            print("Direct personal-data evidence: Not collected")
        elif baseline_status == "BLOCKED":
            if baseline["consent"].get("reason"):
                print("Reason:", baseline["consent"]["reason"])
            print(f"Status: BLOCKED (HTTP {baseline.get('http_status', 'unknown')})")
        elif baseline_status == "browser_test_failed":
            http_status = baseline.get("http_status")
            print(f"Status: Browser test failed (HTTP {http_status})" if http_status else "Status: Browser test failed")
        else:
            print("Status: Browser results unavailable")

        print_consent_comparison(behavior_results, baseline_status)
        if baseline_available or baseline_status == "PARTIAL":
            print_tracker_details(behavior_results)
        from src.alignment.cookie_phases import print_cookie_phases
        print_cookie_phases(behavior_results)
        if baseline_available:
            print_documented_cookie_observations(behavior_results)
            if not policy_claims:
                from src.alignment.cookie_phases import print_observations_only
                print_observations_only(behavior_results)
            else:
                print("\nPOLICY CLAIMS AND AUDIT RESULTS")
        else:
            print("\nPOLICY CLAIMS (baseline assessment unavailable)")

    if not policy_claims:
        if not policy_result.get("privacy_policy_url") and not policy_result.get("claims"):
            print("Alignment skipped. No readable policy was available for comparison.")
            return
        if outside_scope:
            print("No extracted claims matched this scope; this is not a pass or fail.")
        elif not policy_result.get("policy_error"):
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
            if claim.get("qualifier"):
                print("Scope limit:", claim["qualifier"])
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
    return findings


def run_coverage_audit(website_url, *, policy_url=None, scope="cookies", headless=False):
    """Run the same live pipeline for a single report or a batch coverage check."""
    from src.policy.pipeline import analyze_website_policy, normalize_web_url
    website_url = normalize_web_url(website_url)
    policy = analyze_website_policy(
        website_url, policy_url=policy_url, scope=scope, multi_document=True, review_limit=0,
    )
    behavior = None
    if not policy.get("policy_only"):
        from src.browser.behavior_pipeline import run_all_behavior_tests
        behavior = run_all_behavior_tests(website_url, headless=headless)
    findings = print_detailed_audit_report(website_url, policy, behavior) or []
    return policy, behavior, findings


def main():
    import argparse

    from src.policy.pipeline import normalize_web_url

    parser = argparse.ArgumentParser(
        description="Audit a live website or analyse a policy document.",
        epilog="Example: python -m src.alignment.alignment_engine www.gov.uk --scope cookies",
    )
    parser.add_argument(
        "target",
        nargs="?",
        help="Use a homepage for browser testing. A direct policy URL runs text analysis only.",
    )
    parser.add_argument(
        "--url",
        help="Website domain or direct privacy policy URL.",
    )
    parser.add_argument(
        "--policy-url",
        help="Use this policy while keeping the homepage as the browser target.",
    )
    parser.add_argument(
        "--scope", choices=("cookies", "all"), default="cookies",
        help="Show cookie-related claims by default, or use all for the full report.",
    )
    parser.add_argument("--groq", action="store_true", help="Enable selective external review of policy sentences.")
    parser.add_argument("--explain", action="store_true",
                        help="Ask Groq to explain aggregate audit counts and outcomes in plain language.")
    parser.add_argument("--headed", action="store_true", help="Show Chromium while testing.")
    parser.add_argument("--json", metavar="FILE", help="Write a redacted JSON report.")
    args = parser.parse_args()

    if args.target is not None and args.url is not None:
        parser.error("Use either the positional target or --url.")
    try:
        target = args.target if args.target is not None else args.url
        website_url = normalize_web_url(target if target is not None else "https://vtpoddar.com")
        policy_url = normalize_web_url(args.policy_url) if args.policy_url is not None else None
    except ValueError as ex:
        parser.error(str(ex))

    from src.audit import run_audit, build_report
    policy_result, behavior = run_audit(website_url, policy_url, args.scope, args.groq, not args.headed)
    print_detailed_audit_report(website_url, policy_result, behavior)
    if args.json or args.explain:
        report = build_report(website_url, policy_result, behavior)
    if args.explain:
        from src.llm.evidence_summary import explain_report
        explanation = report["explanation"] = explain_report(report)
        print("\nEVIDENCE EXPLAINED")
        if explanation["notice"]:
            print(explanation["notice"])
        for card in explanation["cards"]:
            print(f"\n{card['title']} ({card['source']})")
            print(card["fact"])
            print(card["meaning"])
    if args.json:
        from pathlib import Path
        import json
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
