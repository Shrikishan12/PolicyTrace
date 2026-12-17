import re


# Flattening a settings form can join opposite radio labels and a section
# heading into one apparent sentence. Require the same object on both sides.
_PAIRED_CHOICES = re.compile(
    r"^use (?P<object>cookies?(?: [\w'’\-]+){0,18}?) "
    r"do not use (?P=object)"
    r"(?: (?:cookies? (?:that|for|to) [\w'’ \-]{1,90}|"
    r"(?:strictly )?(?:necessary|essential|optional|analytics|marketing) cookies?))?[.]?$",
    re.I,
)


def is_cookie_choice_pair(text):
    """Recognize mirrored visitor options without excluding policy denials."""
    normalized = " ".join((text or "").split())
    return len(normalized) <= 500 and bool(_PAIRED_CHOICES.fullmatch(normalized))


def in_audit_scope(text, scope):
    """Cookie scope requires an explicit cookie reference, not just consent."""
    if is_cookie_choice_pair(text):
        return False
    return scope == "all" or bool(re.search(r"\bcookies?\b", text or "", re.I))
