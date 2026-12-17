"""Bounded second-level discovery for sites with policy directories or site maps."""
import re
from urllib.parse import urlsplit

from requests import RequestException

from src.crawler.page_checks import verification_html
from src.crawler.policy_discovery import find_links, find_cookie_policy, find_privacy_policy


_HUBS = (
    {"site map", "sitemap", "policies", "our policies", "website policies", "legal",
     "legal information", "privacy centre", "privacy center"},
    {"documents", "important links", "disclosures", "mandatory disclosures", "resources",
     "terms of use", "terms and conditions"},
    {"contact", "contact us", "about", "about us", "institute"},
)


def _origin(url):
    try:
        parts = urlsplit(url)
        if parts.scheme in {"https", "http"} and parts.hostname and parts.username is None:
            return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        pass
    return None


def _hub_rank(link):
    label = " ".join(link["text"].lower().split())
    slug = urlsplit(link["url"]).path.rstrip("/").split("/")[-1].lower()
    slug = re.sub(r"[-_]+", " ", slug.split(".")[0])
    for rank, names in enumerate(_HUBS):
        if label in names or slug in names:
            return rank
    return None


def discover_from_navigation(homepage, fetch, privacy_heading, cookie_heading, *, scope):
    """Follow at most three HTML hubs and three explicit policy candidates, without recursion."""
    origin = _origin(homepage.url)
    if not origin or verification_html(homepage.text):
        return None
    seen = {homepage.url.rstrip("/")}
    remaining = 3

    def eligible(url):
        return (_origin(url) == origin and url.rstrip("/") not in seen
                and not urlsplit(url).path.lower().endswith(
                    (".pdf", ".zip", ".doc", ".docx", ".xlsx", ".jpg", ".png")
                ))

    def read(url):
        seen.add(url.rstrip("/"))
        try:
            page = fetch(url)
        except RequestException:
            return None
        if _origin(page.url) != origin or verification_html(page.text):
            return None
        seen.add(page.url.rstrip("/"))
        return page

    hubs = []
    for link in find_links(homepage.text, homepage.url):
        rank = _hub_rank(link)
        if rank is not None and eligible(link["url"]):
            hubs.append((rank, link["url"]))

    attempts = 0
    for _, url in sorted(hubs, key=lambda pair: pair[0]):
        if attempts == 3 or remaining == 0:
            break
        if not eligible(url):
            continue
        attempts += 1
        hub = read(url)
        if hub is None:
            continue
        if privacy_heading(hub.text) or cookie_heading(hub.text, hub.url):
            return hub
        links = find_links(hub.text, hub.url)
        privacy = find_privacy_policy(links)
        cookies = find_cookie_policy(links)
        for candidate in (cookies + privacy if scope == "cookies" else privacy + cookies):
            if remaining == 0:
                break
            if not eligible(candidate["url"]):
                continue
            remaining -= 1
            page = read(candidate["url"])
            if page is not None and (privacy_heading(page.text) or cookie_heading(page.text, page.url)):
                return page
    return None
