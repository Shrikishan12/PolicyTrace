import re


def in_audit_scope(text, scope):
    """Cookie scope requires an explicit cookie reference, not just consent."""
    return scope == "all" or bool(re.search(r"\bcookies?\b", text or "", re.I))
