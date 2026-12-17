"""Explain why an unlinked cookie claim remains inconclusive."""

import re


def cookie_gap(claim):
    """A generic request cannot show that the claimed party set a cookie."""
    action = claim.get("action")
    obj = str(claim.get("data_object") or "").lower()
    if (action not in {"use", "set", "place"} or claim.get("polarity") != "affirms"
            or not re.search(r"\bcookies?\b", obj)):
        return None

    text = " ".join((claim.get("sentence") or "").lower().split())
    if claim.get("cookie_component"):
        text = obj
    actor = str(claim.get("actor") or "").strip().lower()
    if claim.get("condition") or re.search(r"\b(?:when|if|unless|until|once|before|after)\b", text):
        return ("This statement depends on a specific action or page. The audit could not "
                "establish that the condition was met and the stated cookie was set.")
    if re.search(r"\b(?:youtube|flickr|embedded|other websites|third.party websites)\b", text):
        return ("This claim concerns an external site or embedded service. A page request "
                "alone cannot establish which service set a cookie.")
    if re.search(r"\b(?:other|third.party|services?|partners?)\b", actor):
        return ("The policy names another actor. Cookies on this page cannot by themselves "
                "be attributed to that actor.")
    if "google analytics" in text and "speedcurve" not in text:
        return ("No Google Analytics cookie could be linked to this claim. A Tag Manager "
                "request alone cannot establish that Google Analytics ran.")
    if re.search(r"\b(?:preferences?|settings|remember|seen it)\b", text):
        return ("The audit cannot confirm what a cookie remembers. Testing this claim "
                "requires checking whether the stated choice persists on a later visit.")
    if re.search(r"\b(?:following|named|called|name purpose|speedcurve)\b", text):
        return ("No matching cookie could be linked to this declaration in the measured "
                "visits. Other cookies or requests cannot establish this specific claim.")
    return ("The audit could not link a specific cookie to this statement. Cookie names "
            "and network requests alone cannot confirm who set a cookie or why.")
