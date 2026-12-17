"""Classify third-party services conservatively for audit reporting."""


# These categories indicate advertising, audience measurement, or analytics.
# Other Tracker Radar categories (for example CDN or Embedded Content) remain
# useful evidence, but are not called tracking activity by PolicyTrace.
TRACKING_CATEGORIES = {
    "ad motivated tracking",
    "advertising",
    "analytics",
    "audience measurement",
    "third-party analytics marketing",
    "action pixels",
}


def has_fingerprinting_signal(value):
    """Interpret Tracker Radar's numeric/string fingerprinting field safely."""
    if isinstance(value, bool):
        return value

    if isinstance(value, (int, float)):
        return value == 1

    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}

    return False


def is_likely_tracking_request(request):
    """Return True only for high-signal tracking or fingerprinting evidence."""
    tracker_info = request.get("tracker_radar") or {}
    categories = tracker_info.get("categories") or []

    normalized_categories = {
        str(category).strip().lower()
        for category in categories
    }

    fingerprinting = has_fingerprinting_signal(
        tracker_info.get("fingerprinting")
    )

    return bool(
        normalized_categories.intersection(TRACKING_CATEGORIES)
        or fingerprinting
    )


def _public_policy_link(value):
    from urllib.parse import urlsplit

    if not isinstance(value, str) or "\\" in value or any(c.isspace() for c in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.hostname and url.username is None and url.port != 0:
            return url._replace(query="", fragment="").geturl()
    except ValueError:
        pass
    return None


def tracker_details(requests):
    """Summarize observed hostnames, keeping only report-safe Tracker Radar fields."""
    grouped = {}
    for request in requests:
        host = request.get("domain")
        if not isinstance(host, str) or not host:
            continue
        row = grouped.setdefault(host, {
            "domain": host, "requests": 0, "matched": False, "likely_tracking": False,
        })
        row["requests"] += 1
        info = request.get("tracker_radar")
        if not isinstance(info, dict) or not info or row["matched"]:
            continue
        categories = info.get("categories")
        sources = info.get("source")
        if isinstance(sources, str):
            sources = [sources]
        prevalence = info.get("prevalence")
        signal = info.get("fingerprinting")
        row.update(
            matched=True,
            matched_domain=info.get("tracker_radar_domain"),
            owner=info.get("owner") or info.get("display_name"),
            owner_policy=_public_policy_link(info.get("owner_policy")),
            categories=[x for x in categories if isinstance(x, str)] if isinstance(categories, list) else [],
            sources=[x for x in sources if isinstance(x, str)] if isinstance(sources, list) else [],
            prevalence=(prevalence if type(prevalence) in (int, float) and 0 <= prevalence <= 1 else None),
            fingerprinting=(has_fingerprinting_signal(signal) if signal is not None else None),
            likely_tracking=is_likely_tracking_request(request),
        )
    return sorted(grouped.values(), key=lambda r: (not r["likely_tracking"], -r["requests"], r["domain"]))


def unique_likely_tracking_domains(requests):
    """Return sorted domains with high-signal tracking evidence."""
    return sorted({
        request.get("domain")
        for request in requests
        if request.get("domain") and is_likely_tracking_request(request)
    })
