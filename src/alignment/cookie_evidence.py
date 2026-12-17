"""Source-backed cookie annotations; deliberately not a universal cookie registry."""
from urllib.parse import urlsplit

META_DOC = "https://developers.facebook.com/documentation/ads-commerce/conversions-api/parameters/fbp-and-fbc"
OPENAI_DOC = "https://openai.com/policies/cookie-policy/"
ANTHROPIC_TABLE = "https://privacy.claude.com/en/articles/10023541-what-cookies-does-anthropic-use"

# Exact (audited host, cookie name, cookie domain) triples. A vendor reference
# corroborates the identifier but cannot confirm the site's own declared use.
CATALOG = {
    ("claude.ai", "_fbp", "claude.ai"): ("site policy", ANTHROPIC_TABLE, "targeted marketing"),
    ("openai.com", "_fbp", "openai.com"): ("site policy", OPENAI_DOC, "marketing measurement"),
    ("chatgpt.com", "_uetvid", "chatgpt.com"): ("site policy", OPENAI_DOC, "marketing measurement"),
}
# Analytics documentation is separate from marketing evidence. Neither
# a Google Analytics cookie nor a consent preference proves advertising.
GOV_DETAILS = "https://www.gov.uk/help/cookie-details"
ANALYTICS_CATALOG = {
    ("gov.uk", name, domain): ("site policy", GOV_DETAILS, "Google Analytics")
    for name in ("_ga", "_ga_S5RQ7FTGVR")
    for domain in ("gov.uk", "www.gov.uk")
}
ANALYTICS_OBJECTS = {"google analytics cookies", "google analytics cookie"}
AD_OBJECTS = {"advertising cookie", "advertising cookies", "marketing cookie", "marketing cookies"}


def claim_applies_to_host(claim, behavior):
    """Check the policy source against the audited site and its known policy hosts."""
    behavior = behavior or {}
    host = (urlsplit(behavior.get("final_page") or behavior.get("website_url") or "").hostname or "").removeprefix("www.")
    source_host = (urlsplit(claim.get("source_url") or "").hostname or "").removeprefix("www.")
    policy_hosts = {"claude.ai": {"anthropic.com", "privacy.claude.com"}, "chatgpt.com": {"openai.com"}}
    return bool(host and source_host in ({host} | policy_hosts.get(host, set())))


def documented_cookies(behavior, snapshot, claim=None):
    behavior = behavior or {}
    host = (urlsplit(behavior.get("final_page") or behavior.get("website_url") or "").hostname or "").removeprefix("www.")
    cookies = behavior.get("cookies", {}).get(snapshot, [])
    observed = {}
    for cookie in cookies:
        name = cookie.get("name")
        domain = str(cookie.get("domain") or "").lstrip(".").lower()
        key = host, name, domain
        category = str((claim or {}).get("data_object") or "").strip().lower()
        if category in ANALYTICS_OBJECTS:
            entry = ANALYTICS_CATALOG.get(key)
        elif claim:
            entry = CATALOG.get(key)
        else:
            entry = CATALOG.get(key) or ANALYTICS_CATALOG.get(key)
        if (claim and category in AD_OBJECTS and host == domain and claim_applies_to_host(claim, behavior)
                and name in claim.get("advertising_cookie_names", [])):
            entry = ("site policy", claim["source_url"], "advertising")
        if entry:
            observed[(name, domain)] = {
                "name": name, "domain": domain, "purpose": entry[2],
                "source_type": entry[0], "purpose_source": entry[1],
            }
    return list(observed.values())


def clicked(behavior, action):
    consent = (behavior or {}).get("consent", {})
    return consent.get("action") == action and consent.get("clicked") is True and consent.get("status") == "clicked"


def related_affirmative_cookies(claim, baseline, accept, reject):
    """Relate purpose-matched evidence without asserting actual purpose or consent."""
    if (
        claim.get("polarity") != "affirms"
        or claim.get("action") not in {"set", "place", "use"}
        or str(claim.get("data_object") or "").strip().lower() not in (AD_OBJECTS | ANALYTICS_OBJECTS)
        or str(claim.get("actor") or "").strip().lower() not in {"we", "us", "our company"}
        or claim.get("condition") or claim.get("entity") or claim.get("permission") or claim.get("qualifier")
    ):
        return []

    matches = [
        {**item, "phase": "page load (no consent click)"}
        for item in documented_cookies(baseline, "new_after_page_load", claim)
        if claim_applies_to_host(claim, baseline)
    ]
    for action, behavior in (("accept", accept), ("reject", reject)):
        if clicked(behavior, action) and claim_applies_to_host(claim, behavior):
            matches.extend(
                {**item, "phase": f"first observed after {action.title()}"}
                for item in documented_cookies(behavior, "new_after_action", claim)
            )
    return matches


def print_documented_cookie_observations(behavior_results):
    phases = [("Page load (no consent click)", behavior_results.get("pre_consent"), "new_after_page_load")]
    for action in ("accept", "reject"):
        behavior = behavior_results.get(action)
        if clicked(behavior, action):
            phases.append((f"First observed after {action.title()}", behavior, "new_after_action"))
    rows = [(label, item) for label, behavior, key in phases for item in documented_cookies(behavior, key)]
    if not rows:
        return
    print("\nDOCUMENTED COOKIE OBSERVATIONS")
    for label, item in rows:
        print(f"  {label}: {item['name']} ({item['domain']}); documented purpose: {item['purpose']}")
        print(f"    {item['source_type']}: {item['purpose_source']}")
    print("  Cookie presence alone does not show data transmission, saved consent, or a violation.")
