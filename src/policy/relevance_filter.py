import re


def is_policy_label(sentence):
    """Ignore prompts and topic labels without an independent assertion."""
    text = " ".join(sentence.text.split()).rstrip(".?!: ")
    if re.search(r"\b(?:but|however)\b|[;:]", text, re.I):
        return False
    if re.match(r"^(?:learn more|find out more|read more) (?:about|on|how|here)\b", text, re.I):
        return True
    if re.match(r"^this (?:privacy )?(?:notice|policy) (?:explains|describes|"
                r"is meant to help you understand) (?:how|why|what|when)\b", text, re.I):
        return True
    if len(text.split()) > 16 or "," in text:
        return False
    # Do not suppress a full assertion such as "Information collected from
    # visitors is stored for 30 days" or "Data we collect includes emails".
    if not re.search(r"\b(?:is|are|was|were|includes?|contains?|will|must|shall|has|have|"
                     r"never|not|no|unless|if|only|without)\b", text, re.I):
        if re.match(r"^(?:(?:types of |your |personal )?(?:information|data) "
                    r"(?:(?:that )?we (?:may )?(?:automatically )?(?:collect|share|use|process)|"
                    r"(?:automatically )?(?:collected|shared|disclosed|processed))|"
                    r"(?:legal )?(?:basis|bases|purposes) for (?:collecting|using|sharing|processing)|"
                    r"sharing (?:information|with)|how (?:and why )?we (?:use|share|collect))\b",
                    text, re.I):
            if not any(t.tag_ in {"VBP", "VBZ", "VBD"} and t.lemma_ not in
                       {"collect", "use", "share", "disclose", "process"} for t in sentence):
                return True
    if re.fullmatch(r"we (?:may )?(?:collect|share|use)(?: (?:to|from third parties))?", text, re.I):
        return True
    # A heading can also be parsed as a sentence with a root verb in title case.
    return bool(re.fullmatch(
        r"(?:(?:the |your )?(?:personal )?(?:information|data)(?: that)?|how|why|what)"
        r" (?:we|[A-Z][\w.-]*) (?:collect|use|share|store|retain|process|disclose)s?"
        r"(?: (?:from you|automatically|about you|as you use our services|"
        r"(?:your |personal |your personal )?(?:information|data|cookies)))*", text, re.I
    ))


PRIVACY_TERMS = [
    r"\b(?:keep|keeps|kept|keeping|capture|captures|captured|capturing)\b",
    r"\bcollect\b",
    r"\bcollects\b",
    r"\bcollecting\b",
    r"\bcollection\b",

    r"\bgather\b",
    r"\bgathers\b",
    r"\bgathering\b",

    r"\bobtain\b",
    r"\bobtains\b",
    r"\bobtaining\b",

    r"\breceive\b",
    r"\breceives\b",
    r"\breceiving\b",

    r"\bshare\b",
    r"\bshares\b",
    r"\bsharing\b",

    r"\bdisclose\b",
    r"\bdiscloses\b",
    r"\bdisclosure\b",

    r"\bsell\b",
    r"\bsells\b",
    r"\bselling\b",

    r"\buse\b",
    r"\buses\b",
    r"\busing\b",
    r"\bprocess\b",
    r"\bprocesses\b",
    r"\bprocessing\b",

    r"\bstore\b",
    r"\bstores\b",
    r"\bstoring\b",
    r"\bstored\b",

    r"\bretain\b",
    r"\bretains\b",
    r"\bretaining\b",
    r"\bretention\b",

    r"\bdelete\b",
    r"\bdeletes\b",
    r"\bdeleting\b",
    r"\bdeletion\b",

    r"\berase\b",
    r"\berases\b",
    r"\berasing\b",

    r"\btransfer\b",
    r"\btransfers\b",
    r"\btransferring\b",

    r"\bcookie\b",
    r"\bcookies\b",

    r"\btracking\b",
    r"\btrack\b",
    r"\btracker\b",
    r"\banalytics\b",

    r"\bpersonal data\b",
    r"\bpersonal information\b",
    r"\bprivate information\b",

    r"\bthird[- ]party\b",
    r"\bthird[- ]parties\b",

    r"\bdata broker\b",
    r"\bdata brokers\b",
]


def is_privacy_relevant(sentence):
    try:
        sentence_lower = sentence.lower()

        for pattern in PRIVACY_TERMS:
            if re.search(pattern, sentence_lower):
                return True

        return False

    except Exception as ex:
        print(f"[ERROR] Privacy relevance check failed: {ex}")
        return False


def filter_relevant_sentences(sentences):
    relevant_sentences = []

    try:
        for sentence in sentences:
            if is_privacy_relevant(sentence):
                relevant_sentences.append(sentence)

        return relevant_sentences

    except Exception as ex:
        print(
            f"[ERROR] Privacy relevance filtering failed: {ex}"
        )
        return []
