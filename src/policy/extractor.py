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

    for element in soup.select(
        "head, title, script, style, noscript, template, nav, header, footer, "
        "menu, select, button, [role=navigation], [role=menu], [role=menubar]"
    ):
        element.decompose()

    # In-page contents links are often outside a semantic navigation element.
    # Keep inline links that form part of a sentence.
    for link in soup.select('a[href^="#"]'):
        parent = link.parent
        while parent.name in {"span", "strong", "b", "em", "i"}:
            parent = parent.parent
        if (parent.name in {"li", "p", "div", "section", "aside", "main"}
                and not link.get_text(strip=True).endswith((".", "!", "?"))
                and all(s.find_parent("a", href=re.compile("^#"))
                        for s in parent.strings if s.strip())):
            link.decompose()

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

    # Keep sentences separate even if a paragraph or list item has no full stop.
    # Leave a colon open when it introduces a list of data types.
    for block in reversed(soup.select("h1, h2, h3, h4, h5, h6, p, li, dt, dd, [role=heading]")):
        last = next((s for s in reversed(list(block.strings)) if s.strip()), None)
        if last and last.rstrip()[-1] not in ".!?:;":
            last.replace_with(last.rstrip() + ".")

    main_content = soup.select_one("main, [role=main]")

    if main_content:
        text = main_content.get_text(" ", strip=True)
    else:
        text = soup.get_text(" ", strip=True)

    return " ".join(text.split())
