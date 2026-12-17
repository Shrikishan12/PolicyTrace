import re

from bs4 import BeautifulSoup
from urllib.parse import urldefrag, urljoin, urlsplit


def find_links(html, base_url):
    soup = BeautifulSoup(html, "html.parser")

    links = []

    for a in soup.find_all("a", href=True):
        image = a.find("img", alt=True)
        text = " ".join((a.get_text(" ", strip=True) or a.get("aria-label")
                         or a.get("title") or (image and image.get("alt")) or "").split())
        href = a["href"].strip()
        if not href or href.startswith("#"):
            continue

        try:
            full_url = urldefrag(urljoin(base_url, href)).url
            parts = urlsplit(full_url)
            if (parts.scheme not in {"http", "https"} or not parts.hostname
                    or parts.username is not None or parts.port == 0):
                continue
        except ValueError:
            continue

        links.append({
            "text": text,
            "url": full_url
        })

    return links


def score_privacy_link(link):
    text = link["text"].lower().strip()
    path = urlsplit(link["url"]).path.lower()

    if any(
        label in text
        for label in ("cookie policy", "privacy settings", "privacy choices", "privacy center")
    ) and not any(label in text for label in ("privacy policy", "privacy notice")):
        return 0

    score = 0

    if "privacy policy" in text:
        score += 10

    elif "privacy notice" in text:
        score += 9

    elif text == "privacy":
        score += 8

    elif "privacy" in text:
        score += 6

    if "privacy-policy" in path:
        score += 5

    elif "privacy_policy" in path:
        score += 5

    elif "privacy" in path:
        score += 3

    if "data protection" in text:
        score += 5

    return score


def _unique_urls(candidates):
    """Keep the best ranked label for each document."""
    ranked = {}
    for candidate in candidates:
        ranked.setdefault(candidate["url"], candidate)
    return list(ranked.values())


def find_privacy_policy(links):
    candidates = []

    for link in links:
        score = score_privacy_link(link)

        if score > 0:
            candidates.append({
                "text": link["text"],
                "url": link["url"],
                "score": score
            })

    candidates.sort(
        key=lambda candidate: candidate["score"],
        reverse=True
    )

    return _unique_urls(candidates)

def find_cookie_policy(links):
    """Rank document links, not buttons for changing cookie preferences."""
    candidates = []
    for link in links:
        text = (link["text"] or "").strip().lower()
        path = urlsplit(link["url"]).path.lower().rstrip("/")
        if re.search(r"\bcookies? (?:policy|notice|statement)\b", text):
            score = 10
        elif re.search(r"\bcookies? (?:settings|preferences|choices)\b", text):
            continue
        elif re.fullmatch(r"cookies?(?:[-_](?:policy|notice|statement))?(?:\.(?:html?|aspx?|php))?",
                          path.rsplit("/", 1)[-1]):
            score = 5
        elif text in {"cookies", "how we use cookies", "our use of cookies"}:
            score = 4
        else:
            continue
        candidates.append({**link, "score": score})
    return _unique_urls(sorted(candidates, key=lambda candidate: candidate["score"], reverse=True))
