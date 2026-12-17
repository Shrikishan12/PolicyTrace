import re
from functools import lru_cache
import spacy
from groq import RateLimitError
from src.policy.audit_scope import in_audit_scope, is_cookie_choice_pair
from src.policy.cookie_declarations import split_cookie_claims


MAX_GROQ_REVIEWS = 3

from src.policy.relevance_filter import (
    is_policy_label,
    is_privacy_relevant
)

from src.policy.dependency_extractor import (
    find_privacy_actions,
    is_visitor_instruction,
    extract_claim
)

from src.policy.claim_validator import (
    validate_claim
)

from src.policy.action_normalizer import (
    normalize_claim_action
)

from src.llm.groq_client import (
    call_groq
)


@lru_cache(maxsize=1)
def load_nlp_model():
    try:
        return spacy.load(
            "en_core_web_sm"
        )

    except Exception as ex:
        print(
            f"[ERROR] Could not load spaCy model: {ex}"
        )
        return None


def extract_spacy_claims(sentence):
    try:
        claims = []

        actions = find_privacy_actions(
            sentence
        )

        for action_token in actions:

            claim = extract_claim(
                sentence,
                action_token
            )

            if claim:
                claims.append(
                    claim
                )

        return claims

    except Exception as ex:
        print(
            f"[ERROR] spaCy claim extraction failed: {ex}"
        )
        return []


def validate_spacy_claims(claims):
    try:
        valid_claims = []
        problems = []

        for claim in claims:

            validation = validate_claim(
                claim
            )

            if validation["valid"]:
                valid_claims.append(
                    normalize_claim_action(claim)
                )

            problems.extend(
                validation.get(
                    "problems",
                    []
                )
            )

        return (
            valid_claims,
            problems
        )

    except Exception as ex:
        print(
            f"[ERROR] spaCy claim validation failed: {ex}"
        )

        return (
            [],
            [f"validation error: {str(ex)}"]
        )


def review_with_groq(sentence, spacy_claims, problems, verbose=False):
    try:
        if verbose:
            print("\n[Groq] Reviewing sentence:")
            print(sentence)
            print("[Groq] spaCy claims:")
            print(spacy_claims)
            print("[Groq] Problems:")
            print(problems)

        result = call_groq(
            sentence=sentence,
            spacy_claims=spacy_claims,
            problems=problems
        )

        if not result:
            if verbose:
                print("[Groq] No result returned.")
            return None

        claims = result.get(
            "claims",
            []
        )

        if verbose:
            print("[Groq] Claims returned:")
            print(claims)

        return [
            normalize_claim_action(claim)
            for claim in claims
            if isinstance(claim, dict)
        ]

    except RateLimitError:
        raise
    except Exception as ex:
        print(
            f"[ERROR] Groq review failed: {type(ex).__name__}"
        )
        return None


def deduplicate_claims(claims):
    """Keep one stable copy of each structured policy claim."""
    unique_claims = []
    seen = set()

    for claim in claims:
        if is_cookie_choice_pair(claim.get("sentence")):
            continue
        key = tuple(
            str(claim.get(field) or "").strip().lower()
            for field in (
                "sentence", "actor", "action", "polarity", "data_object",
                "condition", "entity", "qualifier", "permission",
            )
        )

        if key not in seen:
            seen.add(key)
            unique_claims.append(claim)

    return unique_claims


def explicit_consent_denials(sentence):
    """Preserve explicit negative consent clauses for simple coordinated verbs."""
    text = re.sub(r"^privacy (?:policy|notice)\s+", "", sentence, flags=re.I)
    verb = r"(?:collect|store|retain|share|use|set|place)"
    match = re.fullmatch(
        rf"we do not (?P<verbs>{verb}(?:(?:\s*,\s*(?:or\s+)?|\s+or\s+){verb})*)"
        r"\s+(?P<object>[\w -]+?)\s+(?P<condition>(?:before|without) "
        r"(?:(?:(?:their|your) )?(?:explicit )?consent|you accept(?: them)?))\.?",
        text.strip(), flags=re.I,
    )
    if not match:
        return []
    data = re.sub(r" from (?:visitors|users)$", "", match["object"], flags=re.I)
    if re.search(r"\b(?:with|to|if|unless|but)\b", data, re.I):
        # Let the dependency parser separate recipients from the data phrase.
        return []
    return [
        normalize_claim_action(dict(sentence=sentence, actor="We", action=action,
                                    data_object=data, polarity="denies",
                                    condition=match["condition"], entity=None))
        for action in re.findall(verb, match["verbs"].lower())
    ]


def review_needed(sentence, claims, problems):
    if problems or any(not claim.get("data_object") for claim in claims):
        return True
    # A conditional or purpose-limited sentence can have scope the parser missed.
    return bool(re.search(r"\b(?:if|unless|only if|only for|except|provided that)\b", sentence, re.I))


def safe_review(sentence, local_claims, reviewed_claims):
    """Only fill gaps; do not drop or rewrite an already validated claim."""
    if not reviewed_claims:
        return local_claims

    valid = []
    for claim in reviewed_claims:
        if not isinstance(claim, dict):
            continue
        candidate = normalize_claim_action({**claim, "sentence": sentence})
        if validate_claim(candidate)["valid"] and candidate.get("data_object"):
            condition = (candidate.get("condition") or "").strip()
            if not condition or condition.casefold() in sentence.casefold():
                valid.append(candidate)
    if not local_claims:
        return valid
    protected = ("action", "polarity", "condition", "entity", "data_object", "actor")

    def same_value(left, right):
        return " ".join(str(left or "").lower().split()) == " ".join(str(right or "").lower().split())

    merged = []
    for local in local_claims:
        matches = [
            candidate for candidate in valid
            if all(
                same_value(local.get(field), candidate.get(field))
                for field in protected
                if field != "actor" or local.get(field)
                if field != "data_object" or local.get(field)
            )
        ]
        if len(matches) != 1:
            return local_claims
        merged.append({
            **local,
            **{field: matches[0].get(field) for field in ("actor", "data_object") if not local.get(field)},
        })
    return merged


def analyze_policy_claims(policy_text, scope="all", review_limit=None):
    try:
        if (
            not policy_text
            or not policy_text.strip()
        ):
            print(
                "[ERROR] Policy text is empty."
            )
            return []

        # --------------------------------
        # Load spaCy once
        # --------------------------------
        nlp = load_nlp_model()

        if nlp is None:
            raise RuntimeError("Install the en_core_web_sm spaCy model.")

        # --------------------------------
        # Parse complete policy once
        # --------------------------------
        doc = nlp(
            policy_text
        )

        final_claims = []
        review_budget = MAX_GROQ_REVIEWS if review_limit is None else min(MAX_GROQ_REVIEWS, review_limit)
        review_attempts = 0
        rate_limited = False
        reviewed_sentences = set()

        # --------------------------------
        # Process each sentence
        # --------------------------------
        for sentence in doc.sents:

            sentence_text = (
                sentence.text.strip()
            )

            if not sentence_text or sentence_text.endswith("?") or is_policy_label(sentence):
                continue

            # --------------------------------
            # 1. Relevance filtering
            # --------------------------------
            try:
                relevant = (
                    is_privacy_relevant(
                        sentence_text
                    )
                )

            except Exception as ex:
                print(
                    f"[ERROR] Relevance check failed: {ex}"
                )
                continue

            actions = find_privacy_actions(sentence)
            # Lemmas also cover inflections such as "shared" and "disclosed".
            if not relevant and not actions:
                continue
            has_visitor_action = any(is_visitor_instruction(action) for action in actions)
            if actions and has_visitor_action and all(is_visitor_instruction(action) for action in actions):
                # Do not allow model fallback to turn user instructions into a claim.
                continue

            denials = explicit_consent_denials(sentence_text)
            if denials:
                final_claims.extend(denials)
                continue

            # --------------------------------
            # 2. spaCy extraction
            # --------------------------------
            spacy_claims = (
                extract_spacy_claims(
                    sentence
                )
            )

            # --------------------------------
            # 3. Validate spaCy claims
            # --------------------------------
            (
                valid_spacy_claims,
                problems
            ) = validate_spacy_claims(
                spacy_claims
            )

            if (
                not rate_limited and review_attempts < review_budget
                and in_audit_scope(sentence_text, scope)
                and sentence_text not in reviewed_sentences
                and (valid_spacy_claims or not has_visitor_action)
                and review_needed(sentence_text, valid_spacy_claims, problems)
            ):
                review_attempts += 1
                reviewed_sentences.add(sentence_text)
                print(f"[Groq] Reviewing unclear sentence ({review_attempts}/{MAX_GROQ_REVIEWS}).")
                try:
                    reviewed = review_with_groq(sentence_text, valid_spacy_claims, problems)
                except RateLimitError:
                    rate_limited = True
                    reviewed = None
                    print("[Groq] Rate limit reached; remaining sentences use local rules.")
                selected = safe_review(sentence_text, valid_spacy_claims, reviewed)
                if reviewed is None:
                    print("[Groq] No usable response; retained local extraction.")
                elif selected == valid_spacy_claims:
                    print("[Groq] Review did not change the validated local claims.")
                else:
                    print("[Groq] Review supplied missing claim details.")
                final_claims.extend(selected)
            else:
                final_claims.extend(valid_spacy_claims)

        return deduplicate_claims(split_cookie_claims(final_claims))

    except Exception as ex:
        raise RuntimeError("Policy extraction failed. Check the spaCy model and document size.") from ex
