"""Compare cookie identities from independent visits without exposing cookie values."""
import re
from urllib.parse import urlsplit


# Public documentation checked 2026-12-15. Exact names only, never wildcard guesses.
GOV_REFERENCE = "https://www.gov.uk/help/cookie-details"
GA_REFERENCE = "https://support.google.com/analytics/answer/11397207"
GOV_NAMES = {
    "JS-Detection": "JavaScript detection",
    "cookies_policy": "consent settings",
    "cookies_preferences_set": "preference saved indicator",
    "_ga": "Google Analytics",
    "_gid": "Google Analytics",
    "_ga_S5RQ7FTGVR": "Google Analytics",
    "lux_uid": "SpeedCurve performance measurement",
    "analytics_next_page_call": "navigation measurement",
}


def cookie_phases(visits):
    """None means no usable measurement. Empty lists mean zero new cookies."""
    result = {}
    for phase in ("pre_consent", "accept", "reject"):
        visit = (visits or {}).get(phase) or {}
        consent = visit.get("consent") or {}
        result[phase] = None
        if consent.get("status") in {"BLOCKED", "browser_test_failed"}:
            continue
        if phase != "pre_consent" and not (
            consent.get("clicked") is True and consent.get("action") == phase
            and consent.get("status") == "clicked"
        ):
            continue
        key = "new_after_page_load" if phase == "pre_consent" else "new_after_action"
        cookies = (visit.get("cookies") or {}).get(key)
        if not isinstance(cookies, list):
            continue
        host = urlsplit(visit.get("final_page") or visit.get("website_url") or "").hostname
        rows = []
        for name, domain in sorted({
            (c["name"], c["domain"].lower().lstrip("."))
            for c in cookies if c.get("name") and c.get("domain")
        }):
            row = {"name": name, "domain": domain}
            if host in {"www.gov.uk", "gov.uk"} and domain in {"www.gov.uk", "gov.uk"} and name in GOV_NAMES:
                row.update(documented_as=GOV_NAMES[name], reference=GOV_REFERENCE)
            elif (host and domain in {host, host.removeprefix("www.")}
                  and re.fullmatch(r"_ga(?:_[A-Z0-9]+)?", name)):
                row.update(documented_as="Google Analytics", reference=GA_REFERENCE)
            rows.append(row)
        result[phase] = rows
    return result


def _measurement_category(wording):
    """A direct statement of cookie use, separate from statements about data use."""
    wording = wording.replace("real user monitoring (rum) cookie from speedcurve",
                              "lux cookie from speedcurve")
    if re.search(r"\b(?:not|never|unless|except|if|only|until|before|after|once|without)\b", wording):
        return None
    if re.match(
        r"^(?:we|gov\.uk|our website|this website|our site|this site) "
        r"(?:also )?(?:uses?|sets?|places?) (?:the following )?"
        r"(?:google analytics cookies?|cookies? (?:from|provided by) google analytics)\b",
        wording,
    ):
        return "Google Analytics"
    if re.match(
        r"^(?:we (?:also )?use|gov\.uk (?:also )?uses) "
        r"(?:lux (?:real user monitoring )?(?:software )?cookies? from speedcurve|"
        r"speedcurve (?:lux |rum )?cookies?)\b", wording
    ):
        return GOV_NAMES["lux_uid"]
    return None


def related_analytics_cookies(claim, baseline, accept, reject):
    """Relate a declared measurement cookie to observations for the same provider."""
    source = urlsplit(claim.get("source_url") or "")
    wording = " ".join((claim.get("sentence") or "").lower().split())
    category = _measurement_category(wording)
    data_object = str(claim.get("data_object") or "").lower()
    if (
        not source.hostname or source.scheme not in {"http", "https"}
        or claim.get("polarity") != "affirms"
        or claim.get("action") not in {"use", "set", "place"}
        or claim.get("condition")
        or str(claim.get("actor") or "").strip().lower() not in {
            "we", "gov.uk", "our website", "this website", "our site", "this site"
        }
        or any(claim.get(k) for k in ("permission", "qualifier"))
        or not re.search(r"\bcookies?\b", data_object)
        or category is None
        or (category == "Google Analytics" and re.search(r"\b(?:speedcurve|lux)\b", data_object))
        or (category != "Google Analytics" and "google" in data_object)
    ):
        return []
    visits = {"pre_consent": baseline, "accept": accept, "reject": reject}
    def same_site(visit):
        visit = visit or {}
        hostname = urlsplit(visit.get("final_page") or visit.get("website_url") or "").hostname
        if str(claim.get("actor")).strip().lower() == "gov.uk" and source.hostname.removeprefix("www.") != "gov.uk":
            return False
        return hostname and hostname.removeprefix("www.") == source.hostname.removeprefix("www.")

    phases = cookie_phases({key: visit for key, visit in visits.items() if same_site(visit)})
    return [
        {"name": item["name"], "domain": item["domain"], "phase": phase,
         "purpose_source": item["reference"],
         "source_type": "vendor name pattern" if item["reference"] == GA_REFERENCE else "site cookie list"}
        for phase, rows in phases.items() for item in rows or []
        if item.get("documented_as") == category
    ]


def print_observations_only(visits):
    """Describe the initial visit independently of any policy verdict."""
    print("\nAUDIT RESULT: OBSERVATIONS_ONLY")
    initial = cookie_phases(visits)["pre_consent"]
    categories = sorted({row["documented_as"] for row in initial or [] if "documented_as" in row})
    if categories:
        print("Cookie names matched before any consent click:", ", ".join(categories))
    if not any(((visits.get(key) or {}).get("consent") or {}).get("clicked")
               for key in ("accept", "reject")):
        print("Neither consent action was confirmed. The effect of a choice is unknown.")
    print("No policy agreement or mismatch was established.")


def print_cookie_phases(visits):
    phases = cookie_phases(visits)
    print("\nCOOKIE OBSERVATIONS BY VISIT")
    for phase, label in (("pre_consent", "Initial load"), ("accept", "After Accept"),
                         ("reject", "After Reject")):
        rows = phases[phase]
        if rows is None:
            print(label, "was not measured.")
            continue
        print(f"{label}: {len(rows)} new cookie name and domain pairs")
        for item in rows:
            note = item.get("documented_as", "purpose unconfirmed")
            print(f"  {ascii(item['name'])} on {ascii(item['domain'])} ({note})")
    for reference in sorted({item["reference"] for rows in phases.values()
                             for item in rows or [] if "reference" in item}):
        print("Cookie name reference:", reference)
    print("Each visit starts fresh. Only newly observed cookies are shown.")
    print("Cookie names do not establish actual use, data sharing or saved consent.")
