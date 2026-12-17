from urllib.parse import urlparse
from src.browser.protocol_retry import TRANSIENT_ERRORS, navigation_error, transport_options

import tldextract

from src.trackers.tracker_radar import (
    lookup_domain
)

from src.crawler.page_checks import is_verification_screen
from src.browser.cookie_observer import (
    get_cookies,
    find_new_cookies
)

from src.browser.consent import (
    click_consent,
    detect_consent_actions,
    find_preferences_control,
    open_consent_preferences,
    wait_for_consent_actions,
)

from src.browser.tracker_classification import (
    unique_likely_tracking_domains,
)


# Keep domain classification available when the machine is offline.
DOMAIN_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
)

def get_website_domain(website_url):
    try:
        parsed_url = urlparse(
            website_url
        )

        return parsed_url.hostname.lower()

    except Exception as ex:
        print(
            f"[ERROR] Could not extract website domain: {ex}"
        )
        return None


def is_first_party(
    request_domain,
    website_domain
):
    try:
        if not request_domain:
            return False

        if not website_domain:
            return False

        # A local IP or intranet name can be first-party without a public suffix.
        if request_domain.rstrip(".").lower() == website_domain.rstrip(".").lower():
            return True

        request_registered = DOMAIN_EXTRACTOR(request_domain)
        website_registered = DOMAIN_EXTRACTOR(website_domain)

        if not request_registered.domain or not request_registered.suffix:
            return False

        if not website_registered.domain or not website_registered.suffix:
            return False

        return (
            request_registered.domain == website_registered.domain
            and request_registered.suffix == website_registered.suffix
        )

    except Exception as ex:
        print(
            f"[ERROR] First-party classification failed: {ex}"
        )
        return False


def classify_requests(
    requests,
    website_url
):
    try:
        website_domain = (
            get_website_domain(
                website_url
            )
        )

        if not website_domain:
            return [], []

        first_party = []
        third_party = []

        for request in requests:

            request_domain = (
                request.get("domain")
            )

            if is_first_party(
                request_domain,
                website_domain
            ):
                first_party.append(
                    request
                )

            else:
                third_party.append(
                    request
                )

        return (
            first_party,
            third_party
        )

    except Exception as ex:
        print(
            f"[ERROR] Request classification failed: {ex}"
        )
        return [], []


def enrich_third_party_requests(
    third_party_requests
):
    enriched = []
    # Large domain records can recur hundreds of times in one visit.
    # Keep the cache local so a later audit picks up dataset changes.
    by_host = {}

    try:
        for request in third_party_requests:

            domain = request.get(
                "domain"
            )

            if domain not in by_host:
                by_host[domain] = lookup_domain(domain)
            tracker_info = by_host[domain]

            enriched.append({
                **request,
                "tracker_radar": tracker_info
            })

        return enriched

    except Exception as ex:
        print(
            f"[ERROR] Tracker enrichment failed: {ex}"
        )
        return enriched


def analyze_browser_requests(
    requests,
    website_url
):
    try:
        (
            first_party,
            third_party
        ) = classify_requests(
            requests,
            website_url
        )

        enriched_third_party = (
            enrich_third_party_requests(
                third_party
            )
        )

        return {
            "website_url": website_url,
            "first_party_requests": first_party,
            "third_party_requests": enriched_third_party
        }

    except Exception as ex:
        print(
            f"[ERROR] Browser request analysis failed: {ex}"
        )

        return {
            "website_url": website_url,
            "first_party_requests": [],
            "third_party_requests": []
        }


def audit_page_url(url):
    """Keep the landing page visible without logging query parameters."""
    parsed = urlparse(url)
    host = parsed.hostname
    if not host or parsed.scheme not in {"http", "https"}:
        return None
    if ":" in host:
        host = f"[{host}]"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}{parsed.path}"


def summarize_consent_comparison(results):
    """Compare action states without claiming an action that did not occur."""
    comparison = {
        "pre_consent_likely_tracking_domains": (
            unique_likely_tracking_domains(
                results.get("pre_consent", {})
                .get("network", {})
                .get("third_party_requests", [])
            )
        ),
        "actions": {},
    }

    for action in ("accept", "reject"):
        behavior = results.get(action, {})
        consent = behavior.get("consent", {})

        if not (consent.get("clicked") is True and consent.get("status") == "clicked"
                and consent.get("action") == action):
            if consent.get("status") == "NOT_TESTABLE":
                message = (
                    "No recognised consent banner was found; this action "
                    "was not applicable."
                )
            else:
                message = (
                    f"{action.title()} was not confirmed; no post-{action} "
                    "privacy conclusion is made."
                )

            comparison["actions"][action] = {
                "confirmed": False,
                "status": consent.get("status", "not_run"),
                "message": message,
                "new_likely_tracking_domains": [],
            }
            continue

        before_action = behavior.get("network", {}).get(
            "pre_action_third_party_requests", []
        )
        after_action = behavior.get("network", {}).get(
            "post_action_third_party_requests", []
        )

        post_action_domains = unique_likely_tracking_domains(after_action)
        new_domains = sorted(
            set(post_action_domains)
            - set(unique_likely_tracking_domains(before_action))
        )

        new_cookies = behavior.get("cookies", {}).get("new_after_action", [])
        comparison["actions"][action] = {
            "confirmed": True,
            "status": "clicked",
            "message": (
                f"{action.title()} was clicked; domains below were first "
                "observed after that action in this browser session."
            ),
            "post_action_likely_tracking_domains": post_action_domains,
            "new_likely_tracking_domains": new_domains,
            "new_cookies_after_action": len(new_cookies),
            "new_cookie_details": [
                {"name": cookie.get("name"), "domain": cookie.get("domain")}
                for cookie in new_cookies
            ],
        }

    return comparison


FIRST_RESPONSE = "waiting for the first page response"
DOM_WAIT_MS = 20000


def run_behavior_test(website_url, action=None, headless=False):
    visit = _run_behavior_attempt(website_url, action, headless, 40000)
    if (visit.get("error_stage") == FIRST_RESPONSE
            and visit.get("http_status") is None
            and visit.get("error") in TRANSIENT_ERRORS
            and visit.get("consent", {}).get("status") == "browser_test_failed"):
        # Discard the entire failed session, including partial request records.
        retry = _run_behavior_attempt(
            website_url, action, headless, 20000,
            http1=visit["error"] == "ERR_HTTP2_PROTOCOL_ERROR",
        )
        retry["retry_reason"] = visit["error"]
        if visit["error"] == "ERR_HTTP2_PROTOCOL_ERROR":
            retry["retry_transport"] = "HTTP/1.1"
        return retry
    return visit


def _run_behavior_attempt(website_url, action, headless, timeout_ms, *, http1=False):
    stage = "starting Playwright"
    http_status = None
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright
        from src.browser.network_monitor import (
            create_request_record
        )

        with sync_playwright() as p:

            stage = "launching Chromium"
            browser = p.chromium.launch(
                headless=headless, **transport_options(http1)
            )

            stage = "creating a browser session"
            context = browser.new_context()

            page = context.new_page()

            requests = []

            def handle_request(request):
                try:
                    record = create_request_record(
                        request
                    )

                    requests.append(record)

                except Exception as ex:
                    print(
                        f"[ERROR] Request capture failed: {ex}"
                    )

            page.on(
                "request",
                handle_request
            )

            cookies_before = get_cookies(
                context
            )

            stage = FIRST_RESPONSE
            response = page.goto(
                website_url,
                wait_until="commit",
                timeout=timeout_ms
            )
            http_status = response.status if response is not None else None
            if response is not None and response.status >= 400:
                # An error page is not evidence about the target.
                status = "BLOCKED" if response.status in {401, 403, 429} else "browser_test_failed"
                final_page = audit_page_url(page.url)
                browser.close()
                return {
                    "website_url": website_url,
                    "action": action,
                    "http_status": http_status,
                    "final_page": final_page,
                    "consent_clicked": False,
                    "consent": {"action": action, "clicked": False, "status": status},
                    "cookies": {},
                    "network": {},
                }

            stage = f"waiting for the page DOM ({DOM_WAIT_MS / 1000:g} seconds)"
            partial = False
            try:
                page.wait_for_load_state("domcontentloaded", timeout=DOM_WAIT_MS)
            except PlaywrightTimeout:
                # Only an initial visit can supply partial evidence. A stalled
                # action visit has no post-click observations to report.
                if action is not None or http_status != 200:
                    raise
                partial = True
            if not partial:
                stage = "checking consent controls"
                page.wait_for_timeout(5000)

            # Some verification pages return HTTP 200 and set their own cookies.
            # Exclude those visits before any interaction or claim comparison.
            body = page.locator("body").inner_text(timeout=2000 if partial else 5000)
            if is_verification_screen(page.title(), body):
                final_page = audit_page_url(page.url)
                browser.close()
                return {
                    "website_url": website_url, "action": action,
                    "http_status": http_status, "final_page": final_page,
                    "consent_clicked": False,
                    "consent": {"action": action, "clicked": False, "status": "BLOCKED",
                                "reason": "A verification screen replaced the target page."},
                    "cookies": {}, "network": {},
                }
            if partial:
                # A blank shell or unrelated redirect cannot establish a visit.
                final_page = audit_page_url(page.url)
                if (not final_page or not body.strip() or not is_first_party(
                        get_website_domain(final_page), get_website_domain(website_url))):
                    raise PlaywrightTimeout("No readable page for the requested site")
                cookies = {}
                try:
                    current = get_cookies(context)
                    cookies["new_after_page_load"] = find_new_cookies(cookies_before, current)
                except Exception:
                    # Leave the snapshot absent. A failed read is not zero cookies.
                    pass
                # Freeze the request list before closing the incomplete document.
                captured = list(requests)
                network = analyze_browser_requests(captured, website_url) if captured else {}
                browser.close()
                return {
                    "website_url": website_url, "action": None, "http_status": http_status,
                    "final_page": final_page, "consent_clicked": False,
                    "consent": {"action": None, "clicked": False, "status": "PARTIAL"},
                    "error_stage": stage, "error": "TimeoutError",
                    "cookies": cookies, "network": network,
                }
            recognised_actions = wait_for_consent_actions(page, action, check_preferences=True)
            preferences_available = find_preferences_control(page) is not None
            preferences = {"status": "not_requested", "label": None}
            if action in {"accept", "reject"} and action not in recognised_actions:
                preferences = open_consent_preferences(page)
                if preferences["status"] == "opened":
                    recognised_actions = wait_for_consent_actions(page, action, timeout_ms=3000)
            final_page = audit_page_url(page.url)

            stage = "reading page load cookies"
            cookies_after_load = get_cookies(
                context
            )

            new_cookies_after_load = (
                find_new_cookies(
                    cookies_before,
                    cookies_after_load
                )
            )

            consent = {
                "action": action,
                "clicked": False,
                "status": (
                    "NOT_TESTABLE"
                    if not recognised_actions
                    else "not_requested"
                ),
                "matched_label": None,
                "recognised_actions": recognised_actions,
            }

            request_count_after_load = len(requests)

            if action in {
                "accept",
                "reject"
            }:

                stage = "checking the consent choice"
                if recognised_actions:
                    consent = click_consent(
                        page,
                        action
                    )
                    consent["recognised_actions"] = recognised_actions

                if consent["clicked"]:
                    page.wait_for_timeout(
                        5000
                    )
                    remaining_actions = detect_consent_actions(page)
                    consent["post_click_controls"] = (
                        "recognised_controls_still_visible"
                        if remaining_actions
                        else "recognised_controls_no_longer_visible"
                    )

            consent["preferences_available"] = preferences_available
            consent["preferences"] = preferences
            if action and not consent["clicked"] and preferences["status"] == "opened":
                consent["status"] = "preference_choice_not_found" if action not in recognised_actions else consent["status"]

            stage = "reading final cookies"
            cookies_after_action = get_cookies(
                context
            )

            new_cookies_after_action = (
                find_new_cookies(
                    cookies_after_load,
                    cookies_after_action
                )
            )

            browser_requests = (
                analyze_browser_requests(
                    requests,
                    website_url
                )
            )

            pre_action_requests = requests[:request_count_after_load]
            post_action_requests = requests[request_count_after_load:]

            pre_action_analysis = analyze_browser_requests(
                pre_action_requests,
                website_url
            )
            post_action_analysis = analyze_browser_requests(
                post_action_requests,
                website_url
            )

            stage = "closing Chromium"
            browser.close()

            return {
                "website_url": website_url,
                "action": action,
                "consent_clicked": consent["clicked"],
                "consent": consent,
                "http_status": http_status,
                "final_page": final_page,

                "cookies": {
                    "before": cookies_before,  # A missing snapshot cannot establish absence.
                    "after_page_load": cookies_after_load,
                    "new_after_page_load": (
                        new_cookies_after_load
                    ),
                    "after_action": cookies_after_action,  # Includes cookies present before the click.
                    "new_after_action": (
                        new_cookies_after_action
                    )
                },

                "network": {
                    "first_party_requests": (
                        browser_requests[
                            "first_party_requests"
                        ]
                    ),
                    "third_party_requests": (
                        browser_requests[
                            "third_party_requests"
                        ]
                    ),
                    "pre_action_first_party_requests": (
                        pre_action_analysis["first_party_requests"]
                    ),
                    "pre_action_third_party_requests": (
                        pre_action_analysis["third_party_requests"]
                    ),
                    "post_action_first_party_requests": (
                        post_action_analysis["first_party_requests"]
                    ),
                    "post_action_third_party_requests": (
                        post_action_analysis["third_party_requests"]
                    ),
                }
            }

    except Exception as ex:

        print(
            f"[ERROR] {type(ex).__name__} while {stage}"
        )

        return {
            "website_url": website_url,
            "action": action,
            "consent_clicked": False,
            "error": navigation_error(ex) if stage == FIRST_RESPONSE else type(ex).__name__,
            "error_stage": stage,
            "http_status": http_status,
            "consent": {
                "action": action,
                "clicked": False,
                "status": "browser_test_failed",
                "matched_label": None,
                "recognised_actions": [],
            },

            "cookies": {
                "before": [],
                "after_page_load": [],
                "new_after_page_load": [],
                "after_action": [],
                "new_after_action": []
            },

            "network": {
                "first_party_requests": [],
                "third_party_requests": [],
                "pre_action_first_party_requests": [],
                "pre_action_third_party_requests": [],
                "post_action_first_party_requests": [],
                "post_action_third_party_requests": [],
            }
        }

def run_all_behavior_tests(
    website_url, headless=False
):
    results = {}

    try:
        print("\n==============================")
        print("BASELINE TEST")
        print("==============================")

        results["pre_consent"] = run_behavior_test(
            website_url, headless=headless
        )

        baseline_consent = results["pre_consent"].get("consent", {})
        baseline_status = baseline_consent.get("status")
        if baseline_status in {"BLOCKED", "browser_test_failed", "PARTIAL"} or (
            baseline_status == "NOT_TESTABLE" and not baseline_consent.get("preferences_available")
        ):
            results["comparison"] = summarize_consent_comparison(results)
            return results

        print("\n==============================")
        print("ACCEPT TEST")
        print("==============================")

        results["accept"] = run_behavior_test(
            website_url,
            action="accept",
            headless=headless
        )

        print("\n==============================")
        print("REJECT TEST")
        print("==============================")

        results["reject"] = run_behavior_test(
            website_url,
            action="reject",
            headless=headless
        )

        results["comparison"] = summarize_consent_comparison(results)

        return results

    except Exception as ex:
        print(
            f"[ERROR] All behavior tests failed: {ex}"
        )

        return results
if __name__ == "__main__":

    from src.browser.browser import open_page

    website_url = "https://vtpoddar.com"

    requests = open_page(
        website_url
    )

    result = analyze_browser_requests(
        requests,
        website_url
    )

    print("\nWEBSITE:")
    print(result["website_url"])

    print("\nFIRST-PARTY REQUESTS:")
    print(len(result["first_party_requests"]))

    print("\nTHIRD-PARTY REQUESTS:")
    print(len(result["third_party_requests"]))

    print("\nTRACKER RADAR RESULTS:\n")

    domains_seen = set()

    for request in result["third_party_requests"]:

        domain = request.get("domain")

        if not domain:
            continue

        if domain in domains_seen:
            continue

        domains_seen.add(domain)

        tracker_info = request.get(
            "tracker_radar"
        )

        print("DOMAIN:", domain)

        if tracker_info:
            print("OWNER:", tracker_info.get("owner"))
            print("DISPLAY NAME:", tracker_info.get("display_name"))
            print("CATEGORIES:", tracker_info.get("categories"))
            print("FINGERPRINTING:", tracker_info.get("fingerprinting"))
            print("PREVALENCE:", tracker_info.get("prevalence"))
        else:
            print("TRACKER RADAR: NOT FOUND")

        print()
