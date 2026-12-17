"""Match explicit cookie declarations to observations from the same site."""

from urllib.parse import urlsplit

from src.alignment.cookie_phases import _measurement_category, cookie_phases
from src.policy.cookie_declarations import declared_parts


def _site(url):
    try:
        parts = urlsplit(url or "")
        if parts.scheme in {"http", "https"} and parts.hostname and parts.username is None:
            return parts.hostname.removeprefix("www.")
    except ValueError:
        pass
    return None


def listed_cookie_match(claim, baseline, accept, reject):
    """Match one extracted object or the observed subset of an older combined claim."""
    parts = declared_parts(claim)
    site = _site(claim.get("source_url"))
    if not site or not parts:
        return None
    obj = str(claim.get("data_object") or "").strip()
    selected = [part for part in parts if part.label == obj]
    if selected:
        parts = selected
    elif claim.get("cookie_component"):
        return None
    elif not parts[0].name and obj.lower().count("cookie") < 2 and obj.lower() != "cookies":
        return None

    names = {part.name for part in parts if part.name}
    categories = set()
    if not names:
        for part in parts:
            category = _measurement_category("we use " + part.label.lower())
            if not category:
                return None
            categories.add(category)

    visits = {"pre_consent": baseline, "accept": accept, "reject": reject}
    matches = []
    seen = set()
    for phase, visit in visits.items():
        if not visit:
            continue
        status = visit.get("http_status")
        url = visit.get("final_page") or visit.get("website_url")
        if not isinstance(status, int) or not 200 <= status < 300 or _site(url) != site:
            continue
        for row in cookie_phases({phase: visit})[phase] or []:
            if row["domain"] not in {site, urlsplit(url).hostname}:
                continue
            key = row.get("documented_as") if categories else row["name"]
            if key not in (categories or names):
                continue
            seen.add(key)
            item = {"name": row["name"], "domain": row["domain"], "phase": phase,
                    "purpose_source": row["reference"] if categories else claim["source_url"]}
            if categories:
                item["purpose"] = key
            matches.append(item)
    if not matches:
        return None
    missing = sorted((categories or names) - seen)
    reason = "Related cookies observed for " + ", ".join(sorted(seen)) + "."
    if missing:
        reason += " No matching cookie was recorded for " + ", ".join(missing) + "."
    reason += " Cookie presence cannot confirm purpose or data transmission."
    return {"claim": claim, "status": "observed_related_cookie", "reason": reason,
            "evidence": matches, "evidence_tiers": {"cookie_activity": matches}}
