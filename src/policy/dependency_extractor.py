import re

import spacy

PRIVACY_ACTIONS = {
    "collect", "capture", "gather", "obtain", "receive",
    "share", "disclose", "sell", "use", "process",
    "store", "retain", "keep", "set", "place", "transfer", "provide",
}

RECIPIENT_NOUNS = {
    "party", "partner", "vendor", "provider", "advertiser", "affiliate",
    "processor", "subsidiary", "authority", "company", "contractor", "agency",
    "organization", "organisation", "entity", "supplier", "recipient",
}


def direct_object(action):
    return next((c for c in action.children if c.dep_ in {"dobj", "obj", "nsubjpass"}), None)


def negative_object(action):
    obj = direct_object(action)
    if obj is None:
        for conjunct in action.conjuncts:
            if conjunct.i > action.i and not find_direct_actor(conjunct):
                obj = direct_object(conjunct)
                if obj is not None:
                    break
    return obj is not None and any(c.dep_ == "det" and c.lower_ == "no" for c in obj.children)


def load_nlp_model():
    try:
        return spacy.load("en_core_web_sm")
    except Exception as ex:
        print(f"[ERROR] Could not load spaCy model: {ex}")
        return None


def get_phrase(token, keep_conjunction=False):
    try:
        # Include nested compounds, such as Google in Google Analytics cookies.
        token_indices = set()
        pending = [token, *token.conjuncts]
        while pending:
            word = pending.pop()
            if word.i not in token_indices:
                token_indices.add(word.i)
                pending.extend(c for c in word.children if c.dep_ in {"det", "amod", "compound", "poss"})
        if keep_conjunction and token.conjuncts:
            for member in (token, *token.conjuncts):
                token_indices.update(child.i for child in member.children if child.dep_ == "cc")
        token_indices = sorted(token_indices)
        return " ".join(token.doc[i].text for i in token_indices)
    except Exception as ex:
        print(f"[ERROR] Phrase extraction failed: {ex}")
        return token.text


def find_direct_actor(action_token):
    try:
        for child in action_token.children:
            if child.dep_ == "nsubj":
                return get_phrase(child, keep_conjunction=True)
            if child.dep_ == "agent" and child.lower_ == "by":
                for agent in child.children:
                    if agent.dep_ == "pobj" and (
                        agent.lemma_.lower() in RECIPIENT_NOUNS
                        or agent.pos_ == "PROPN" or agent.lower_ in {"us", "them", "you"}
                    ):
                        return get_phrase(agent, keep_conjunction=True)
        return None
    except Exception as ex:
        print(f"[ERROR] Direct actor extraction failed: {ex}")
        return None


def find_actor(action_token):
    try:
        actor = find_direct_actor(action_token)
        if actor:
            return actor
        current = action_token
        visited = set()
        while current.dep_ == "conj":
            if current.i in visited:
                break
            visited.add(current.i)
            parent = current.head
            actor = find_direct_actor(parent)
            if actor:
                return actor
            current = parent
        return None
    except Exception as ex:
        print(f"[ERROR] Actor extraction failed: {ex}")
        return None


def is_visitor_instruction(action_token):
    """Ignore visitor-side actions, including nested browser help directions."""
    actor = (find_actor(action_token) or "").strip().casefold()
    visitor = actor in {"you", "yourself"} or actor.startswith(("your browser", "your device"))
    if visitor:
        return True
    if action_token.lemma_ in {"provide", "transfer"}:
        # A visitor's request to export their data does not assert routine sharing.
        if any(p.lemma_ in {"request", "wish", "ask"} and
               (find_actor(p) or "").lower() == "you" for p in action_token.ancestors):
            return True
        if not actor and not find_passive_subject(action_token) and any(
            (find_actor(p) or "").lower() == "you" for p in action_token.ancestors
        ):
            return True
    # A visitor using the site is different from the site using visitor data.
    obj = direct_object(action_token)
    if (action_token.lemma_ == "use" and obj is not None
            and re.fullmatch(r"(?:(?:this|our|the|these) )?(?:sites?|websites?|apps?|applications?|"
                             r"services?|platforms?)", get_phrase(obj), re.I)):
        return True

    # A named site inside a notification example is still part of browser help.
    # Limit this to the nested clause so a separate site statement survives.
    current = action_token
    for parent in action_token.ancestors:
        if current.dep_ == "conj" and find_direct_actor(current):
            break
        if parent.lemma_ == "configure" and any(
            child.lower_ == "browser" for child in parent.children
        ):
            return True
        current = parent

    if not actor and action_token.dep_ == "xcomp":
        parent = action_token.head
        if parent.lemma_ in {"ask", "instruct", "advise", "encourage"}:
            if any(c.lower_ == "you" and c.dep_ in {"dobj", "obj"} for c in parent.children):
                return True
        if parent.lemma_ in {"choose", "decide", "want", "wish", "like", "agree", "need"}:
            if (find_actor(parent) or "").casefold() == "you":
                return True

    # A named party's assertion is not excluded by nearby instructional words.
    # Only unresolved/browser-side actions need the surrounding grammar check.
    if actor and actor not in {"browser", "the browser", "browsers", "device", "the device"}:
        return False
    instruction_verbs = {
        "tell", "show", "instruct", "notify", "explain", "prevent", "block",
        "disable", "configure", "manage", "learn",
    }
    current = action_token
    for _ in range(8):
        if current.head == current:
            break
        current = current.head
        if current.lemma_.casefold() in instruction_verbs:
            return True
    return False


def find_direct_data_object(action_token):
    try:
        for child in action_token.children:
            if child.dep_ in {"dobj", "obj"}:
                return get_phrase(child)

        # FIX 1: participial modifier — the action is a child of the noun
        # it describes ("information collected"), not the other way round.
        if action_token.dep_ == "acl":
            return get_phrase(action_token.head)

        return None
    except Exception as ex:
        print(f"[ERROR] Data-object extraction failed: {ex}")
        return None


def find_passive_subject(action_token):
    try:
        for child in action_token.children:
            if child.dep_ == "nsubjpass":
                return child
        return None
    except Exception as ex:
        print(f"[ERROR] Passive-subject extraction failed: {ex}")
        return None


def find_data_object(action_token, visited=None):
    try:
        if visited is None:
            visited = set()
        if action_token.i in visited:
            return None
        visited.add(action_token.i)

        data_object = find_direct_data_object(action_token)
        if data_object:
            return data_object

        passive_subject = find_passive_subject(action_token)
        if passive_subject:
            return get_phrase(passive_subject)

        for conjunct in action_token.conjuncts:
            data_object = find_data_object(conjunct, visited)
            if data_object:
                return data_object

        if action_token.dep_ == "conj":
            parent = action_token.head
            data_object = find_data_object(parent, visited)
            if data_object:
                return data_object

        return None
    except Exception as ex:
        print(f"[ERROR] Data-object extraction failed: {ex}")
        return None


def recipient_token(action_token):
    try:
        # A recipient belongs to this action, not to a coordinated verb.
        heads = [action_token]
        obj = direct_object(action_token)
        if obj is not None and action_token.lemma_ in {"share", "disclose", "provide", "transfer", "sell"}:
            # The parser may attach "with advertisers" to the data noun.
            heads.append(obj)
        for head in heads:
            for token in head.children:
                if token.dep_ != "prep" or token.lower_ not in {"with", "to"}:
                    continue
                for child in token.children:
                    if child.dep_ != "pobj" or child.lemma_.lower() in {"consent", "permission"}:
                        continue
                    if head != action_token and child.lemma_.lower() not in RECIPIENT_NOUNS:
                        continue
                    return child

        return None
    except Exception as ex:
        print(f"[ERROR] Entity extraction failed: {ex}")
        return None


def find_entity(action_token):
    recipient = recipient_token(action_token)
    return get_phrase(recipient, keep_conjunction=True) if recipient is not None else None


def detect_polarity(action_token, sentence):
    try:
        if negative_object(action_token):
            return "denies"
        for child in action_token.children:
            if child.dep_ == "neg" or (child.dep_ == "advmod" and child.lower_ == "never"):
                return "denies"
            if child.dep_ == "advmod" and child.lower_ == "longer" and any(
                c.lower_ == "no" for c in child.children
            ):
                return "denies"
            if child.dep_ == "nsubj" and any(c.lower_ == "no" and c.dep_ == "det" for c in child.children):
                return "denies"

        if action_token.dep_ in {"ccomp", "xcomp"} and action_token.head.lemma_ in {"allow", "permit"}:
            if any(child.dep_ == "neg" for child in action_token.head.children):
                return "denies"

        if action_token.dep_ == "conj":
            # A contrast or a new subject starts another assertion.
            if (any(c.dep_ in {"nsubj", "nsubjpass"} for c in action_token.children)
                    or any(t.lower_ in {"but", "however"} for t in sentence.doc[action_token.head.i:action_token.i])):
                return "affirms"
            parent_polarity = detect_polarity(action_token.head, sentence)
            if parent_polarity == "denies":
                if negative_object(action_token.head) and direct_object(action_token) is not None:
                    return "affirms"
                return "denies"

        return "affirms"
    except Exception as ex:
        print(f"[ERROR] Polarity detection failed: {ex}")
        return "affirms"


def is_privacy_action(token):
    try:
        lemma = token.lemma_.lower()
        if lemma in {"set", "place"} and not any(t.lower_ in {"cookie", "cookies"} for t in token.sent):
            return False
        if lemma not in PRIVACY_ACTIONS or token.pos_ != "VERB":
            return False
        # "Kept confidential" describes protection, not a retention promise.
        if lemma == "keep" and any(
            c.dep_ in {"oprd", "acomp"} and c.lower_ in {"confidential", "private", "secure", "safe"}
            for c in token.children
        ):
            return False
        if lemma in {"transfer", "provide"}:
            # Geography alone and ordinary service provision do not imply disclosure.
            obj = direct_object(token)
            if obj is None or obj.lemma_.lower() not in {
                "data", "datum", "information", "detail", "address", "email", "identifier", "record", "pii"
            }:
                return False
            recipient = recipient_token(token)
            return recipient is not None and recipient.lemma_.lower() in RECIPIENT_NOUNS
        return True
    except Exception as ex:
        print(f"[ERROR] Privacy-action detection failed: {ex}")
        return False


def find_privacy_actions(sentence):
    actions = []
    try:
        for token in sentence:
            if is_privacy_action(token):
                actions.append(token)
        return actions
    except Exception as ex:
        print(f"[ERROR] Privacy action search failed: {ex}")
        return []


def resolve_data_reference(data_object, sentence):
    try:
        if not data_object:
            return None
        if data_object.lower() not in {"it", "this", "that"}:
            return data_object

        action_index = None
        for token in sentence:
            if token.text.lower() in {"it", "this", "that"}:
                action_index = token.i
                break
        if action_index is None:
            return data_object

        candidates = []
        paren_depth = 0
        for token in sentence:
            # FIX 2: track parenthetical depth and skip nouns inside one —
            # "(e.g., via forms or email)" sits closer to "it" than the
            # real antecedent "information", so an un-scoped nearest-noun
            # search picks the wrong word.
            if token.text == "(":
                paren_depth += 1
            elif token.text == ")":
                paren_depth = max(0, paren_depth - 1)

            if token.i >= action_index:
                continue
            if token.pos_ in {"NOUN", "PROPN"} and paren_depth == 0:
                phrase = get_phrase(token)
                if phrase:
                    candidates.append((token.i, phrase))

        if not candidates:
            return data_object
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]
    except Exception as ex:
        print(f"[ERROR] Reference resolution failed: {ex}")
        return data_object


def find_leading_condition(sentence, action):
    """Keep leading conditions on the actions they govern."""
    offset = 3 if sentence[:3].text.lower() == "for example," else 0
    if len(sentence) <= offset:
        return None
    marker = sentence[offset]
    if marker.lower_ not in {"if", "unless", "when"} or marker.dep_ not in {"mark", "advmod"}:
        return None

    condition_verb = marker.head
    if condition_verb.dep_ != "advcl":
        return None

    # The condition can also apply to a coordinated action with the same subject.
    governing_action = condition_verb.head
    current = action
    while current != governing_action and current.dep_ == "conj":
        if any(child.dep_ in {"nsubj", "nsubjpass", "csubj"} for child in current.children):
            return None
        current = current.head
    if current != governing_action:
        return None

    end = condition_verb.right_edge.i + 1
    if not marker.i < end <= action.i:
        return None
    return sentence.doc[marker.i:end].text.rstrip(" ,;")


def action_condition(sentence, action):
    leading = find_leading_condition(sentence, action)
    if leading:
        return leading
    for child in action.children:
        if child.i <= action.i or child.dep_ not in {"advcl", "prep"}:
            continue
        clause = sentence.doc[child.left_edge.i:child.right_edge.i + 1].text.rstrip(" .;,")
        if re.match(r"^(?:only )?(?:if|unless|when)\b", clause, re.I):
            return clause
        if re.fullmatch(
            r"(?:only )?(?:before|after|with|without) (?:you (?:consent|agree|accept(?: them)?)|"
            r"(?:(?:their|your) )?(?:explicit )?consent)", clause, re.I
        ):
            return clause
    return None


def action_qualifier(sentence, action):
    """Keep explicit purpose limits and retention periods with the relevant action."""
    tail = sentence.doc[action.i + 1:sentence.end]
    if not tail:
        return None
    suffix = tail.text
    if action.lemma_ in {"keep", "retain", "store"}:
        duration = re.search(
            r"\bfor (?:no more than |up to |at most )?\d+ (?:hours?|days?|months?|years?)\b",
            suffix, re.I,
        )
        if duration and not any(t.pos_ == "VERB" and t.idx < tail.start_char + duration.start() for t in tail):
            return duration.group()
    if action.lemma_ in {"use", "share", "process"}:
        purpose = re.search(
            r"\b(?:for (?:their|its|our) own purposes|only for (?:[\w-]+ ){1,7}purposes)\b",
            suffix, re.I,
        )
        if purpose:
            before = suffix[:purpose.start()].strip()
            if not re.search(r"\b(?:but|however)\b", before, re.I) and (
                not any(t.pos_ == "VERB" and t.idx < tail.start_char + purpose.start() for t in tail)
                or re.match(r"^(?:or|and) (?:use|share)\b", before, re.I)
            ):
                return purpose.group()
    return None


def extract_claim(sentence, action_token):
    try:
        if is_visitor_instruction(action_token):
            return None
        actor = find_actor(action_token)
        if actor and actor.lower().startswith("no "):
            actor = actor[3:]
        data_object = find_data_object(action_token)
        entity = find_entity(action_token)
        polarity = detect_polarity(action_token, sentence)

        if data_object:
            data_object = resolve_data_reference(data_object, sentence)
            if negative_object(action_token):
                data_object = re.sub(r"^no\s+", "", data_object, flags=re.I)

        claim = {
            "sentence": sentence.text.strip(),
            "actor": actor,
            "action": ("share" if action_token.lemma_ in {"transfer", "provide"}
                       else action_token.lemma_.lower()),
            "polarity": polarity,
            "data_object": data_object,
            "entity": entity,
            "condition": action_condition(sentence, action_token),
        }
        qualifier = action_qualifier(sentence, action_token)
        if qualifier:
            claim["qualifier"] = qualifier
        parent = action_token
        while parent.dep_ == "conj" and not find_direct_actor(parent):
            parent = parent.head
        if parent.dep_ in {"ccomp", "xcomp"} and parent.head.lemma_ in {"allow", "permit"}:
            claim["permission"] = True
        return claim
    except Exception as ex:
        print(f"[ERROR] Claim extraction failed: {ex}")
        return None


def extract_claims(text):
    claims = []
    try:
        nlp = load_nlp_model()
        if nlp is None:
            return claims
        doc = nlp(text)
        for sentence in doc.sents:
            actions = find_privacy_actions(sentence)
            for action_token in actions:
                claim = extract_claim(sentence, action_token)
                if claim:
                    claims.append(claim)
        return claims
    except Exception as ex:
        print(f"[ERROR] Dependency claim extraction failed: {ex}")
        return claims

