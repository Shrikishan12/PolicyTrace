"""Explain a saved audit without exposing page content or changing its findings."""
import json
import os
import re
from collections import Counter


def _count(n, singular, plural=None):
    return f"{n} {singular if n == 1 else plural or singular + 's'}"


def _observations(phase):
    parts = []
    if isinstance(phase.get("cookies"), list):
        parts.append(_count(len(phase["cookies"]), "new cookie"))
    if type(phase.get("third_party")) is int:
        parts.append(_count(phase["third_party"], "request to outside services",
                            "requests to outside services"))
    if isinstance(phase.get("third_party_domains"), list) and phase["third_party_domains"]:
        parts.append(_count(len(phase["third_party_domains"]), "outside domain"))
    return ", ".join(parts) or "measurements unavailable"


def _policy_example(claims):
    """Translate supported structured claims without including quotes or free text."""
    actions = {"collect": "collect", "retain": "store", "share": "share", "use": "use"}
    objects = {"any personal data", "personal data", "personal information", "any personal information"}
    conditions = {"without their explicit consent", "without your explicit consent",
                  "without explicit consent", "without your consent", "without consent"}
    for claim in claims:
        def field(name):
            return str(claim.get(name) or "").casefold().strip(" .;,")
        if (field("actor") in {"we", "our website", "our company"} and field("polarity") == "denies"
                and field("action") in actions and field("data_object") in objects
                and field("condition") in conditions and not any(
                    claim.get(k) for k in ("entity", "qualifier", "permission"))):
            consent = "explicit consent" if "explicit" in field("condition") else "consent"
            return ("The policy says the site will not " + actions[field("action")] +
                    " personal data without " + consent + ".")
    return None


def evidence_cards(report):
    """Only counts and fixed vocabulary can enter a provider request."""
    visits = {p["phase"]: p for p in report.get("phases", [])}
    base = visits.get("pre_consent", {})
    status = base.get("status")
    cards = {}

    def add(key, title, fact, limit):
        cards[key] = {"title": title, "fact": fact, "meaning": limit}

    if status == "PARTIAL":
        add("visit", "What loaded", "Before the page timed out, the browser recorded " +
            _observations(base) + ".",
            "Only part of the page loaded. Later activity may be missing.")
    elif status == "OBSERVED":
        add("visit", "What loaded", "Initial visit recorded " + _observations(base) + ".",
            "A request shows contact with a service. It does not identify what information was sent.")
    elif not visits or report.get("mode") == "policy_only":
        add("visit", "What was tested", "This was a policy text review only.",
            "The browser did not visit the website to check its behavior.")
    else:
        add("visit", "What was tested", "The website blocked the visit." if status == "BLOCKED"
            else "The browser could not capture a usable visit.",
            "Missing measurements cannot tell us whether cookies were created.")

    if status == "OBSERVED":
        choices = []
        for key, label in (("accept", "Accept"), ("reject", "Reject")):
            visit = visits.get(key, {})
            if visit.get("status") == "clicked":
                choices.append("After " + label + ", the browser recorded " + _observations(visit) + ".")
        if choices:
            add("choice", "What changed after a click", " ".join(choices),
                "Each click used a fresh visit. These measurements cannot confirm that the site saved the choice.")
        else:
            add("choice", "Consent choices", "No consent click was confirmed.",
                "We cannot compare what happens after accepting or rejecting cookies.")
    elif status == "PARTIAL":
        add("choice", "Consent choices", "PolicyTrace skipped Accept and Reject.",
            "The incomplete visit cannot tell us what the website would do after either choice.")

    claims = report.get("claims", [])
    example = _policy_example(claims)
    if example:
        add("promise", "One policy promise", example,
            "A browser request alone cannot show whether the site carried out this practice.")
    statuses = Counter(c.get("status") for c in claims)
    unassessed = statuses["NOT_ASSESSED"] + statuses["ANALYSIS_ERROR"]
    related = statuses["OBSERVED_RELATED_COOKIE"]
    unknown = statuses["INSUFFICIENT_EVIDENCE"] + statuses["NOT_VERIFIABLE_WITH_CURRENT_TEST"]
    flags = statuses["POTENTIAL_MISMATCH"]
    if not claims:
        fact = ("No readable policy was available." if report.get("policy_status") in {"BLOCKED", "NOT_FOUND"}
                else "No extracted policy claims were in the selected scope.")
        limit = "There is no policy statement here to compare with browser activity."
    else:
        fact = _count(len(claims), "policy claim") + " in scope. "
        if len(claims) == unassessed:
            fact += "None could be assessed."
        else:
            fact += f"{related} with related cookies, {unknown} inconclusive, {unassessed} unassessed."
        if flags:
            fact += " " + _count(flags, "possible mismatch", "possible mismatches") + " for review."
            limit = "Review the flagged statements against the original evidence before drawing conclusions."
        elif related:
            limit = "A related cookie supports a connection to a statement. It cannot confirm how the site used data."
        else:
            limit = "These results cannot establish whether the website followed its policy."
    add("policy", "What the policy comparison means", fact, limit)
    return cards


SYSTEM = """You explain privacy audit evidence to a student in simple English.
For each section, write one short sentence explaining why the measurement matters or
what a visitor cannot conclude. The app already shows the facts and counts. Do not
repeat numbers or add any. Preserve the limitation in each section. For a partial
visit explain that some activity may be missing. When comparing visits distinguish
clicks from saved preferences. Do not invent causes, site names, identities, tracking,
data transfers, specific cookies, legal judgments or policy verdicts. No advice,
headings, markdown or jargon. Use at most 26 words per section. Return only JSON."""


def _generate(cards):
    from src.llm.groq_client import create_groq_client
    if not os.getenv("GROQ_API_KEY"):
        return {}, "Groq is not configured. Set GROQ_API_KEY locally and restart the dashboard."
    client = create_groq_client()
    if client is None:
        return {}, "Groq could not start. Check the local configuration."
    schema = {"type": "object", "additionalProperties": False, "required": list(cards),
              "properties": {key: {"type": "string"} for key in cards}}
    try:
        response = client.chat.completions.create(
            model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b",
            messages=[{"role": "system", "content": SYSTEM},
                      {"role": "user", "content": json.dumps(cards)}],
            response_format={"type": "json_schema", "json_schema": {
                "name": "audit_explanation", "strict": True, "schema": schema}},
        )
        return json.loads(response.choices[0].message.content), None
    finally:
        client.close()


def _acceptable(line):
    if not isinstance(line, str) or not 4 <= len(line.split()) <= 26 or len(line) > 240:
        return False
    if re.search(r"[\d<>{}\n@:/]|www\.|\b(?:compliant|compliance|illegal|legal|violation|"
                 r"violates|safe|unsafe|guilty|breach|sold|leaked|proves|definitely|guaranteed|"
                 r"ignored|violated|respected|confirmed|tracked|stole)\b",
                 line, re.I):
        return False
    # Require an explicit limitation rather than an affirmative verdict.
    return bool(re.search(r"\b(?:cannot|can't|couldn't|not|no|unknown|unclear|may|might|"
                          r"could|incomplete|missing|unable|doesn't|don't|didn't|isn't|wasn't)\b",
                          line.replace("’", "'"), re.I))


def explain_report(report):
    cards = evidence_cards(report)
    try:
        lines, notice = _generate(cards)
    except Exception as exc:
        lines = {}
        notice = {
            "RateLimitError": "Groq is temporarily rate limited. Try again later.",
            "AuthenticationError": "Groq rejected the configured key. Check GROQ_API_KEY.",
            "APITimeoutError": "Groq took too long. Try again later.",
            "BadRequestError": "Check that GROQ_MODEL supports structured JSON responses.",
        }.get(type(exc).__name__, "Groq was unavailable or returned an unreadable answer.")
    if not isinstance(lines, dict):
        lines = {}
    used = 0
    for key, card in cards.items():
        if _acceptable(lines.get(key)):
            card["meaning"] = lines[key].strip()
            card["source"] = "Groq"
            used += 1
        else:
            card["source"] = "Local"
    if used < len(cards) and not notice:
        notice = "Local wording replaced model text that did not pass the explanation checks."
    return {"cards": list(cards.values()), "notice": notice, "generated": bool(used)}
