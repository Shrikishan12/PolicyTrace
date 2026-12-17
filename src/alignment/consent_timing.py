"""Match a negative advertising cookie promise to three independent visits."""
from urllib.parse import urlsplit

from src.alignment.cookie_evidence import CATALOG, claim_applies_to_host


def _eligible(claim):
    def field(key):
        return str(claim.get(key) or "").strip(" ,.;").casefold()

    return (
        field("actor") in {"we", "us", "our company"}
        and field("action") in {"set", "place", "use"}
        and field("polarity") == "denies"
        and field("data_object") in {
            "advertising cookie", "advertising cookies", "marketing cookie", "marketing cookies"
        }
        and field("condition") in {
            "before consent", "before you accept", "before you accept them",
            "before you consent", "without your consent", "without consent",
        }
        and not any(claim.get(k) for k in ("entity", "permission", "qualifier"))
    )


def _complete(phase, action):
    consent = phase.get("consent") or {}
    status = phase.get("http_status")
    if not isinstance(status, int) or not 200 <= status < 300:
        return False
    required = ["before", "after_page_load", "new_after_page_load"]
    if action is None:
        if (phase.get("action") or consent.get("clicked")
                or consent.get("status") != "not_requested"
                or "accept" not in (consent.get("recognised_actions") or [])):
            return False
    else:
        required += ["after_action", "new_after_action"]
        if (consent.get("action") != action or consent.get("clicked") is not True
                or consent.get("status") != "clicked"
                or consent.get("post_click_controls") != "recognised_controls_no_longer_visible"):
            return False
    cookies = phase.get("cookies") or {}
    return all(isinstance(cookies.get(k), list) for k in required)


def _advertising(phase, snapshot):
    page = urlsplit(phase.get("final_page") or phase["website_url"])
    # Restrict this comparison to exact site, cookie and domain entries.
    # Vendor references and analytics records do not establish an advertising purpose.
    host = (page.hostname or "").removeprefix("www.")
    matches = []
    for cookie in phase["cookies"][snapshot]:
        name = cookie.get("name")
        domain = str(cookie.get("domain") or "").lstrip(".").lower()
        entry = CATALOG.get((host, name, domain))
        if not entry or entry[0] != "site policy":
            continue
        if entry[2] in {"targeted marketing", "marketing measurement", "advertising measurement"}:
            matches.append({"name": name, "domain": domain, "purpose": entry[2],
                            "source_type": entry[0], "purpose_source": entry[1]})
    return matches


def observed_after_accept(claim, baseline, accept, reject):
    """Return a timing observation only. Otherwise let the normal matcher decide."""
    if not _eligible(claim) or not baseline or not accept or not reject:
        return None
    url = baseline.get("website_url")
    landing = baseline.get("final_page") or url
    if not url or not landing or not claim_applies_to_host(claim, baseline):
        return None
    page = urlsplit(landing)
    if page.hostname == "127.0.0.1":
        if urlsplit(claim.get("source_url") or "").netloc != page.netloc:
            return None
    for action, phase in ((None, baseline), ("accept", accept), ("reject", reject)):
        if (phase.get("website_url") != url or (phase.get("final_page") or url) != landing
                or not _complete(phase, action)):
            return None
        if any(_advertising(phase, key) for key in ("before", "after_page_load", "new_after_page_load")):
            return None
    if any(_advertising(reject, key) for key in ("after_action", "new_after_action")):
        return None

    present = {(c["name"], c["domain"]) for c in _advertising(accept, "after_action")}
    evidence = [
        {**c, "phase": "after Accept"} for c in _advertising(accept, "new_after_action")
        if (c["name"], c["domain"]) in present
    ]
    if not evidence:
        return None
    return {
        "claim": claim,
        "status": "observed_related_cookie",
        "reason": (
            "The matching advertising cookie appeared only after Accept. It was absent "
            "before a choice and after Reject. This timing is consistent with the promise "
            "during these visits. It does not establish compliance."
        ),
        "evidence_phase": "after Accept",
        "evidence": evidence,
        "evidence_tiers": {"cookie_activity": evidence},
    }
