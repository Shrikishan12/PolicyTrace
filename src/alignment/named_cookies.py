import re
from urllib.parse import urlsplit

from src.alignment.cookie_phases import cookie_phases


# A name is useful evidence only when the site explicitly describes setting
# that cookie. Avoid inferring identifiers from arbitrary words or examples.
_NAMED = re.compile(
    r"^(?:we|our (?:site|website)|this (?:site|website)) (?:also )?"
    r"(?:uses?|sets?|places?) (?:the |a |an )?"
    r"(?:cookie (?:named|called) [‘'\"“\x60]?(?P<after>[\w.-]+)[’'\"”\x60]?"
    r"|[‘'\"“\x60]?(?P<before>[\w.-]+)[’'\"”\x60]? cookie)"
    r"(?: to [^.;!?]+| for [^.;!?]+)?[.]?$",
    re.I | re.ASCII,
)
_RESTRICTED = re.compile(
    r"\b(?:no|not|never|only|before|after|if|unless|until|once|except|without|"
    r"consent|agree|accept|reject|when|provided|subject to|instead|may|might)\b",
    re.I,
)


def named_cookie_observations(claim, baseline, accept, reject):
    """Return name matches only, without inferring purpose or consent."""
    if (claim.get("polarity") != "affirms"
            or claim.get("action") not in {"use", "set", "place"}
            or str(claim.get("actor") or "").strip().lower() not in
            {"we", "our site", "our website", "this site", "this website"}
            or any(claim.get(k) for k in ("condition", "qualifier", "permission", "entity"))
            or not re.search(r"\bcookies?\b", str(claim.get("data_object") or ""), re.I)):
        return []
    text = " ".join((claim.get("sentence") or "").split())
    match = _NAMED.fullmatch(text)
    if not match or _RESTRICTED.search(text):
        return []
    name = (match["after"] or match["before"]).removesuffix(".")
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{1,79}", name):
        return []
    if match["before"] and not re.search(r"[_0-9.-]", name):
        return []
    try:
        source = urlsplit(claim.get("source_url") or "")
    except ValueError:
        return []
    if source.scheme not in {"http", "https"} or not source.hostname or source.username is not None:
        return []
    site = source.hostname.removeprefix("www.")
    visits = {"pre_consent": baseline, "accept": accept, "reject": reject}
    matches = []
    for phase, visit in visits.items():
        visit = visit or {}
        status = visit.get("http_status")
        if not isinstance(status, int) or not 200 <= status < 300:
            continue
        try:
            page = urlsplit(visit.get("final_page") or visit.get("website_url") or "")
        except ValueError:
            continue
        if page.scheme not in {"http", "https"} or (page.hostname or "").removeprefix("www.") != site:
            continue
        for cookie in cookie_phases({phase: visit})[phase] or []:
            if cookie["name"] == name and cookie["domain"] in {site, page.hostname}:
                matches.append({
                    "name": name, "domain": cookie["domain"], "phase": phase,
                    "source_type": "explicit cookie name in policy",
                    "purpose_source": claim["source_url"],
                })
    return matches
