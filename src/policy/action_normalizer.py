"""Canonical privacy-action names used throughout PolicyTrace."""


ACTION_ALIASES = {
    "set": "set", "place": "place", "collect": "collect", "gather": "collect", "capture": "collect", "obtain": "collect",
    "receive": "collect", "share": "share", "disclose": "share",
    "sell": "sell", "use": "use", "process": "use",
    "store": "retain", "retain": "retain", "keep": "retain",
}


def normalize_action(action):
    if not action:
        return None
    return ACTION_ALIASES.get(str(action).strip().lower())


def normalize_claim_action(claim):
    """Copy a claim and normalize only its action; never invent data fields."""
    normalized_claim = dict(claim)
    normalized = normalize_action(normalized_claim.get("action"))
    if normalized:
        normalized_claim["action"] = normalized
    return normalized_claim
