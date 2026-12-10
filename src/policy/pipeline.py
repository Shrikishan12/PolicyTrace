import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from requests import RequestException

from src.crawler.http_crawler import fetch_page_response
from src.crawler.policy_discovery import find_cookie_policy, find_links, find_privacy_policy
from src.policy.analysis_pipeline import analyze_policy_claims
from src.policy.extractor import extract_policy_text


OFFICIAL_POLICY_URLS = {
    "chatgpt.com": "https://openai.com/policies/privacy-policy/",
    "claude.ai": "https://www.anthropic.com/legal/privacy",
    "brave.com": "https://brave.com/privacy/website/",
    "amazon.com": "https://digprjsurvey.amazon.com/csad/help/node/GX7NJQ4ZB8MHFRNJ?theme=light",
}

# Provider policy URLs are fallbacks, not a substitute for link discovery.
OFFICIAL_COOKIE_POLICY_URLS = {
    "claude.ai": "https://www.anthropic.com/legal/cookies",
    "chatgpt.com": "https://openai.com/policies/cookie-policy/",
    "amazon.com": "https://digprjsurvey.amazon.com/csad/help/node/GVASXV5UZ64R4Y25",
}

COOKIE_POLICY_HEADING = re.compile(r"\bcookies? (?:policy|notice|statement)\b", re.I)

POLICY_HEADING = re.compile(
    r"\b(?:privacy (?:policy|notice|statement)|data protection (?:policy|notice))\b",
    re.IGNORECASE,
)


def normalize_web_url(value):
    """Accept an HTTP(S) URL or a domain with an optional path."""
    value = value.strip()
    if value.startswith("//"):
        value = "https:" + value
    elif "://" not in value:
        value = "https://" + value

    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Enter a domain or an HTTP(S) URL without credentials.")

    # Reading the port validates it when one is present.
    if parts.port is not None and parts.port == 0:
        raise ValueError("Enter a port between 1 and 65535.")
    return parts.geturl()


def has_policy_heading(html, pattern):
    soup = BeautifulSoup(html, "html.parser")
    return any(
        pattern.search(heading.get_text(" ", strip=True))
        for heading in soup.find_all(["title", "h1"])
    )


def is_privacy_policy_page(html):
    return has_policy_heading(html, POLICY_HEADING)


def is_cookie_policy_page(html, url=None):
    if has_policy_heading(html, COOKIE_POLICY_HEADING):
        return True
    amazon_cookie_url = OFFICIAL_COOKIE_POLICY_URLS["amazon.com"]
    if url and urlsplit(url)._replace(query="", fragment="").geturl().rstrip("/") == amazon_cookie_url:
        return has_policy_heading(html, re.compile(r"^(?:about )?cookies$", re.I))
    return False


def discover_cookie_policy(page, official_cookie_url, privacy_url):
    # Keep discovery on the observed site or its known provider. Do not probe guessed paths.
    sources = [page] if page is not None else []
    trusted_hosts = {
        urlsplit(url).hostname for url in (official_cookie_url, privacy_url, page.url if page else None)
        if url
    }
    checked = set()
    for source in sources:
        for link in find_cookie_policy(find_links(source.text, source.url))[:5]:
            url = link["url"]
            if url in checked or urlsplit(url).hostname not in trusted_hosts:
                continue
            checked.add(url)
            try:
                candidate = fetch_page_response(url)
                if is_cookie_policy_page(candidate.text, candidate.url):
                    return candidate, "linked"
            except RequestException:
                continue
    if official_cookie_url and official_cookie_url not in checked:
        try:
            candidate = fetch_page_response(official_cookie_url)
            if is_cookie_policy_page(candidate.text, candidate.url):
                return candidate, "provider fallback"
        except RequestException:
            pass
    return None, None


ADS_POLICY_HEADING = re.compile(
    r"\b(?:interest[- ]based ads|personalized advertising)(?: (?:notice|policy))?\b", re.I
)
DOCUMENT_LABEL = re.compile(
    r"\b(?:privacy (?:policy|notice|statement)|data protection (?:policy|notice)|"
    r"cookies? (?:policy|notice|statement)|interest[- ]based ads(?: notice)?|"
    r"privacy disclosures)\b", re.I
)


def discover_additional_policies(website_url, homepage, primary_page):
    """Read a bounded set of explicit, first-party links; never guess URLs."""
    website_host = urlsplit(website_url).hostname.removeprefix("www.")
    official_host = urlsplit(OFFICIAL_POLICY_URLS.get(website_host) or "").hostname
    root_hosts = {website_host}
    if official_host:
        root_hosts.add(official_host.removeprefix("www."))

    def trusted(url):
        host = urlsplit(url).hostname or ""
        return any(host == root or host.endswith("." + root) for root in root_hosts)

    seen = {primary_page.url.rstrip("/")}
    discovered = []
    skipped = []
    attempts = 0
    official_links = [[
        {"text": label, "url": url}
        for label, url in (
            ("Privacy Notice", OFFICIAL_POLICY_URLS.get(website_host)),
            ("Cookies Notice", OFFICIAL_COOKIE_POLICY_URLS.get(website_host)),
        )
        if url
    ]]
    linked = [
        find_links(source.text, source.url) for source in (primary_page, homepage) if source is not None
    ]
    for source_links in official_links + linked:
        for link in source_links:
            url = link["url"]
            description = link["text"]
            if url.rstrip("/") in seen or not trusted(url):
                continue
            if not (DOCUMENT_LABEL.search(description)
                    or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] in {"cookies", "ibanotice"}):
                continue
            seen.add(url.rstrip("/"))
            if attempts >= 5:
                skipped.append({"url": url, "reason": "document limit"})
                continue
            attempts += 1
            try:
                page = fetch_page_response(url)
            except RequestException:
                skipped.append({"url": url, "reason": "not reachable"})
                continue
            if not trusted(page.url):
                skipped.append({"url": url, "reason": "redirect outside audit hosts"})
                continue
            if page.url != url and page.url.rstrip("/") in seen:
                continue
            if is_cookie_policy_page(page.text, page.url):
                kind = "Cookie policy"
            elif is_privacy_policy_page(page.text):
                kind = "Privacy policy"
            elif has_policy_heading(page.text, ADS_POLICY_HEADING):
                kind = "Advertising notice"
            else:
                skipped.append({"url": url, "reason": "policy heading not verified"})
                continue
            seen.add(page.url.rstrip("/"))
            discovered.append((page, kind))
    return discovered, skipped


def analyze_website_policy(website_url, policy_url=None, scope="all", multi_document=False):
    result = {
        "website_url": website_url,
        "scope": scope,
        "privacy_policy_url": None,
        "policy_text": "",
        "claims": [],
    }
    try:
        website_url = normalize_web_url(website_url)
        result["website_url"] = website_url

        policy_page = None
        homepage = None
        if policy_url is not None:
            policy_page = fetch_page_response(normalize_web_url(policy_url))
            result["policy_discovery"] = "manual override"
        else:
            hostname = urlsplit(website_url).hostname.removeprefix("www.")
            official_url = OFFICIAL_POLICY_URLS.get(hostname)
            official_cookie_url = OFFICIAL_COOKIE_POLICY_URLS.get(hostname)
            try:
                homepage = fetch_page_response(website_url)
            except RequestException:
                if not official_url and not (scope == "cookies" and official_cookie_url):
                    raise
                homepage = None

            if homepage is not None and (
                is_privacy_policy_page(homepage.text) or is_cookie_policy_page(homepage.text, homepage.url)
            ):
                policy_page = homepage
                result["policy_only"] = True
                result["policy_discovery"] = "direct policy URL"
            else:
                candidates = (
                    find_privacy_policy(find_links(homepage.text, homepage.url))
                    if homepage is not None else []
                )
                privacy_url = candidates[0]["url"] if candidates else official_url
                if scope == "cookies":
                    policy_page, method = discover_cookie_policy(homepage, official_cookie_url, privacy_url)
                    if policy_page is not None:
                        result["policy_discovery"] = method
                if policy_page is None:
                    # A product overview can contain privacy language without
                    # actually being the policy. Validate the fetched document.
                    privacy_sources = []
                    if hostname in {"brave.com", "amazon.com"} and official_url:
                        # The homepage can link multiple product policies; start
                        # with the one that governs the website being audited.
                        is_linked = homepage is not None and any(
                            link["url"].rstrip("/") == official_url.rstrip("/")
                            for link in find_links(homepage.text, homepage.url)
                        )
                        privacy_sources.append((official_url, "linked" if is_linked else "provider fallback"))
                    if candidates:
                        privacy_sources.append((privacy_url, "linked"))
                    if official_url and not any(url == official_url for url, _ in privacy_sources):
                        privacy_sources.append((official_url, "provider fallback"))

                    for source_url, source_method in privacy_sources:
                        try:
                            candidate = fetch_page_response(source_url)
                        except RequestException:
                            continue
                        if not is_privacy_policy_page(candidate.text):
                            continue
                        policy_page = candidate
                        result["policy_discovery"] = (
                            f"privacy fallback (no Cookie Policy found; {source_method})"
                            if scope == "cookies" else source_method
                        )
                        break
                if policy_page is None:
                    print("[ERROR] Policy not found. Use --policy-url if you know the address.")
                    return result

        result["policy_kind"] = "Cookie policy" if is_cookie_policy_page(policy_page.text, policy_page.url) else "Privacy policy"
        result["privacy_policy_url"] = policy_page.url
        result["policy_text"] = extract_policy_text(policy_page.text)
        if not result["policy_text"]:
            print("[ERROR] Privacy policy text is empty.")
            return result

        result["claims"] = analyze_policy_claims(result["policy_text"], scope=scope)
        primary_url = result["privacy_policy_url"]
        result["claims"] = [{**claim, "source_url": primary_url} for claim in result["claims"]]
        result["policy_documents"] = [{
            "url": primary_url, "kind": result["policy_kind"], "claims": len(result["claims"]),
        }]
        if multi_document and not policy_url and not result.get("policy_only"):
            additional, skipped = discover_additional_policies(website_url, homepage, policy_page)
            result["policy_coverage"] = "Public documents linked from the starting page and primary policy (up to five extra fetches)."
            result["policy_documents_skipped"] = skipped
            for page, kind in additional:
                text = extract_policy_text(page.text)
                if not text:
                    result["policy_documents_skipped"].append({"url": page.url, "reason": "no text extracted"})
                    continue
                # Keep the existing per-audit model budget: only the primary
                # document gets selective reviews, the rest use local extraction.
                claims = analyze_policy_claims(text, scope=scope, review_limit=0)
                result["policy_documents"].append({
                    "url": page.url, "kind": kind, "claims": len(claims),
                })
                result["claims"].extend({**claim, "source_url": page.url} for claim in claims)
    except Exception as ex:
        print(f"[ERROR] Website policy analysis failed: {ex}")

    return result
