"""Split explicit, unconditional cookie declarations without changing the source quote."""

import re
from typing import NamedTuple


class CookiePart(NamedTuple):
    label: str
    name: str = ""


_START = re.compile(
    r"^(we|(?:this|our) (?:website|site)) (?:also )?(use|set|place)s? ", re.I
)
RESTRICTED = re.compile(
    r"\b(?:no|not|never|only|before|after|if|unless|until|once|except|without|"
    r"consent|agree|accept|reject|when|provided|subject to|instead|may|might)\b", re.I,
)
_NAME = r"[A-Za-z0-9_][a-zA-Z0-9_.-]{1,79}"
_LIST = re.compile(
    rf"(?:the )?(?:following )?cookies(?: (?:named |called )?|: )"
    rf"(?P<names>{_NAME}(?:(?:, |,? and ){_NAME})+)"
    r"(?: (?:to|for) [^.;!?]+)?", re.I | re.ASCII,
)
# Require a complete cookie noun phrase on both sides of "and".
# Neither an example nor a second verb is a second declared object.
_COOKIE_PHRASE = re.compile(
    r"(?:google analytics cookies?|cookies? (?:from|provided by) google analytics|"
    r"speedcurve (?:lux |rum )?cookies?|"
    r"(?:lux (?:real user monitoring )?(?:software )?|real user monitoring \(rum\) )"
    r"cookies? from speedcurve|"
    r"(?:analytics|advertising|marketing|functional|performance|preference|"
    r"session|essential|strictly necessary) cookies?)", re.I,
)


def declared_parts(claim):
    """Return distinct objects in source order, or no parts for an ambiguous claim."""
    text = " ".join((claim.get("sentence") or "").split())
    start = _START.match(text)
    if (not start or RESTRICTED.search(text)
            or claim.get("polarity") != "affirms"
            or claim.get("action") != start[2].lower()
            or str(claim.get("actor") or "").strip().lower() != start[1].lower()
            or any(claim.get(k) for k in ("condition", "permission", "qualifier", "entity"))
            or not re.search(r"\bcookies?\b", str(claim.get("data_object") or ""), re.I)):
        return ()
    body = text[start.end():].removesuffix(".")
    if re.search(r"[!?;]|\.\s", body):
        return ()
    listing = _LIST.fullmatch(body)
    if listing:
        names = re.split(r",? and |, ", listing["names"], flags=re.I)
        if not all(re.search(r"[_0-9.-]", name) for name in names):
            return ()
        parts = tuple(CookiePart("cookie named " + name, name) for name in names)
    else:
        objects = re.split(r" (?:to|for) ", body, maxsplit=1, flags=re.I)[0]
        phrases = re.split(r" and ", objects, flags=re.I)
        if len(phrases) != 2:
            return ()
        labels = [re.sub(r"^(?:the|a|an) ", "", p, flags=re.I) for p in phrases]
        if not all(_COOKIE_PHRASE.fullmatch(label) for label in labels):
            return ()
        parts = tuple(CookiePart(label) for label in labels)
    if len({p.label.casefold() for p in parts}) != len(parts):
        return ()
    return parts


def split_cookie_claims(claims):
    """Expand one validated declaration once. Preserve all original metadata."""
    for claim in claims:
        parts = declared_parts(claim)
        if not parts or claim.get("cookie_component"):
            yield claim
            continue
        for part in parts:
            yield {**claim, "data_object": part.label, "cookie_component": True}
