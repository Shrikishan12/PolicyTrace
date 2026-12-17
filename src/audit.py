"""Shared audit workflow and an allowlisted, serializable report."""
from datetime import datetime, timezone
import re
from urllib.parse import parse_qs, urlsplit

from src.alignment.alignment_engine import align_claims, claim_interpretation
from src.alignment.cookie_phases import cookie_phases
from src.browser.behavior_pipeline import audit_page_url, run_all_behavior_tests
from src.browser.tracker_classification import tracker_details, unique_likely_tracking_domains
from src.policy.audit_scope import in_audit_scope
from src.policy.pipeline import analyze_website_policy, normalize_web_url


def policy_link(url):
    """Preserve one numeric WordPress page locator without retaining arbitrary parameters."""
    base = audit_page_url(url)
    ids = parse_qs(urlsplit(url).query, keep_blank_values=True).get("page_id", [])
    if base and len(ids) == 1 and re.fullmatch(r"[1-9][0-9]{0,9}", ids[0]):
        return f"{base}?page_id={ids[0]}"
    return base


def run_audit(target, policy_url=None, scope="cookies", groq=False, headless=True):
    target = normalize_web_url(target)
    if scope not in {"cookies", "all"}:
        raise ValueError("Choose a valid audit scope.")
    policy = analyze_website_policy(
        target, policy_url=normalize_web_url(policy_url) if policy_url else None,
        scope=scope, multi_document=True, review_limit=3 if groq else 0,
    )
    behavior = None if policy.get("policy_only") else run_all_behavior_tests(target, headless=headless)
    return policy, behavior


def phase_report(key, phase, baseline_status):
    consent = phase.get("consent", {})
    baseline = key == "pre_consent"
    status = consent.get("status", "not_run")
    clicked = (consent.get("clicked") is True and consent.get("action") == key
               and status == "clicked")
    if not phase and baseline_status == "NOT_TESTABLE":
        status = "NOT_TESTABLE"
    row = {"phase": key, "http": phase.get("http_status"), "status": status,
           "error": phase.get("error"), "button": consent.get("matched_label"),
           "controls": consent.get("post_click_controls"), "page": audit_page_url(phase.get("final_page") or "")}
    if phase.get("error_stage"):
        row["error_stage"] = phase["error_stage"]
    if phase.get("retry_reason"):
        row["retry_reason"] = phase["retry_reason"]
        if phase.get("retry_transport") == "HTTP/1.1":
            row["retry_transport"] = "HTTP/1.1"
    if baseline and status in {"not_requested", "NOT_TESTABLE"}:
        row["status"] = "OBSERVED"
        row["choices"] = consent.get("recognised_actions", [])
    elif baseline and status == "PARTIAL":
        # Display observed counts without qualifying this visit for alignment.
        row["partial"] = True
    elif not clicked:
        if status == "clicked":
            row["status"] = "NOT_TESTABLE"
        return row
    network = phase.get("network")
    if network is not None:
        prefix = "" if baseline else "post_action_"
        first = network.get(prefix + "first_party_requests")
        third = network.get(prefix + "third_party_requests")
        if isinstance(first, list):
            row["first_party"] = len(first)
        if isinstance(third, list):
            row["tracker_details"] = tracker_details(third)
            row.update(third_party=len(third), tracking_domains=unique_likely_tracking_domains(third),
                       third_party_domains=sorted({r["domain"] for r in third if r.get("domain")}))
    snapshot = "new_after_page_load" if baseline else "new_after_action"
    captured = phase.get("cookies", {}).get(snapshot)
    if isinstance(captured, list):
        row["cookies"] = [{"name": c["name"], "domain": c["domain"]} for c in captured]
        annotations = cookie_phases({key: phase})[key] or []
        row["cookie_details"] = [item for item in annotations if "documented_as" in item]
    if not baseline:
        cookies = phase.get("cookies", {})
        if "after_page_load" in cookies and "after_action" in cookies:
            def identity(cookie):
                return tuple(cookie.get(k) for k in ("name", "domain", "path", "partitionKey"))
            before = {identity(c) for c in cookies["after_page_load"]}
            row["still_present"] = [
                {"name": c["name"], "domain": c["domain"]}
                for c in cookies["after_action"] if identity(c) in before
            ]
        if network is not None:
            earlier = network.get("pre_action_third_party_requests")
            if earlier is not None and "tracking_domains" in row:
                prior_domains = set(unique_likely_tracking_domains(earlier))
                row["continued_tracking_domains"] = sorted(prior_domains.intersection(row["tracking_domains"]))
    return row


def build_report(target, policy, behavior, demo=None):
    """Never persist raw requests, cookie values, arbitrary query parameters or browser logs."""
    scope = policy["scope"]
    claims = [c for c in policy["claims"] if in_audit_scope(c.get("data_object"), scope)]
    phases, findings = [], []
    status = "POLICY_ONLY"
    if behavior is not None:
        base = behavior.get("pre_consent", {})
        status = base.get("consent", {}).get("status", "browser_test_failed")
        phases = [phase_report(key, behavior.get(key, {}), status)
                  for key in ("pre_consent", "accept", "reject")]
        if status in {"NOT_TESTABLE", "not_requested"}:
            findings = align_claims(claims, base, behavior.get("reject"), behavior.get("accept"))
            if len(findings) != len(claims):
                status = "ANALYSIS_ERROR"
            elif status == "not_requested" or any(p["status"] == "clicked" for p in phases[1:]):
                status = "OBSERVED"
    rows = []
    for index, claim in enumerate(claims):
        row = {k: claim.get(k) for k in ("sentence", "actor", "action", "polarity", "data_object",
                                        "condition", "entity", "qualifier", "permission")}
        row.update(id=f"C{index+1:02d}", source=policy_link(claim.get("source_url") or policy.get("privacy_policy_url")),
                   interpretation=claim_interpretation(claim), status="NOT_ASSESSED", evidence=[])
        if index < len(findings):
            finding = findings[index]
            row.update(status=finding["status"].upper(), reason=finding["reason"],
                       phase=finding.get("evidence_phase"))
            for item in finding["evidence"]:
                evidence = {k: item[k] for k in ("domain", "name", "phase", "purpose") if k in item}
                if item.get("purpose_source"):
                    evidence["reference"] = policy_link(item["purpose_source"])
                if evidence and evidence not in row["evidence"]:
                    row["evidence"].append(evidence)
        rows.append(row)
    if behavior is None:
        mode = "policy_only"
    elif status == "PARTIAL":
        mode = "partial_baseline"
    elif not phases or phases[0]["status"] != "OBSERVED":
        mode = "baseline_unavailable"
    elif not rows or policy["policy_status"] != "ANALYZED":
        mode = "observations_only"
    elif status == "ANALYSIS_ERROR" or any(
        row["status"] in {"ANALYSIS_ERROR", "NOT_ASSESSED"} for row in rows
    ):
        mode = "alignment_incomplete"
    else:
        mode = "claims_compared"
    return {
        "mode": mode,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": audit_page_url(target), "scope": scope, "demo": demo,
        "policy_status": policy["policy_status"], "policy_error": policy.get("policy_error"),
        "documents": [{"url": policy_link(doc["url"]), "kind": doc["kind"], "claims": doc["claims"]}
                      for doc in policy.get("policy_documents", [])],
        "skipped": [{"url": policy_link(doc["url"]), "reason": doc["reason"]}
                    for doc in policy.get("policy_documents_skipped", [])],
        "discovery": policy.get("policy_discovery"), "total_claims": len(policy["claims"]),
        "browser_status": status, "phases": phases, "claims": rows,
        "potential_mismatches": sum(row["status"] == "POTENTIAL_MISMATCH" for row in rows),
    }
