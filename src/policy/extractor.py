import re

from bs4 import BeautifulSoup, NavigableString


def is_topic_label(text):
    # Require title-style labels, not an ordinary clause before a colon.
    words = text.split()
    return (
        1 <= len(words) <= 9
        and re.fullmatch(r"[A-Z][A-Za-z0-9 &/’'–-]*", text.strip()) is not None
        and all(word[0].isupper() or word in {"&", "and", "of", "for", "or", "to", "the", "in"}
                for word in words)
    )


def extract_policy_text(html):
    soup = BeautifulSoup(html, "html.parser")

    for element in soup([
        "script",
        "style",
        "noscript",
        "nav",
        "header",
        "footer"
    ]):
        element.decompose()

    # Headings without punctuation must not prefix the next policy
    # sentence, or a leading conditional can disappear during parsing.
    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        title = heading.get_text(" ", strip=True)
        if title and title[-1] not in ".!?":
            heading.clear()
            heading.append(title + ".")

    # Policy lists sometimes put a plain-text topic label before a
    # complete sentence. Separate the label before spaCy sees it.
    for block in soup.find_all(["p", "li"]):
        lead = next((child for child in block.children if str(child).strip()), None)
        if lead is None:
            continue
        if isinstance(lead, NavigableString):
            label, separator, body = str(lead).partition(":")
            if separator and is_topic_label(label) and re.match(r"\s+[A-Z]", body):
                lead.replace_with(label.rstrip() + "." + body)
        elif lead.name in {"strong", "b"}:
            label = lead.get_text(" ", strip=True)
            following = lead.next_sibling
            if (label.endswith(":") and is_topic_label(label[:-1])
                    and isinstance(following, NavigableString)
                    and re.match(r"\s*[A-Z]", str(following))):
                lead.clear()
                lead.append(label[:-1].rstrip() + ".")

    main_content = soup.find("main")

    if main_content:
        text = main_content.get_text(" ", strip=True)
    else:
        text = soup.get_text(" ", strip=True)

    return text