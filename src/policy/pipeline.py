import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from requests import RequestException
from requests.exceptions import ProxyError

from src.crawler.http_crawler import fetch_page_response
from src.crawler.policy_discovery import find_cookie_policy, find_links, find_privacy_policy
from src.policy.analysis_pipeline import analyze_policy_claims
from src.crawler.page_checks import verification_html
from src.policy.extractor import extract_policy_text
from src.policy.rendered_policy import primary_policy_text


OFFICIAL_POLICY_URLS = {
    "nhs.uk": "https://www.nhs.uk/our-policies/privacy-policy/",
    "amazon.in": "https://www.amazon.in/gp/help/customer/display.html?nodeId=GX7NJQ4ZB8MHFRNJ",
    "cookiebot.com": "https://www.cookiebot.com/en/privacy-policy/",
    "chatgpt.com": "https://openai.com/policies/privacy-policy/",
    "claude.ai": "https://www.anthropic.com/legal/privacy",
    "brave.com": "https://brave.com/privacy/website/",
    "amazon.com": "https://digprjsurvey.amazon.com/csad/help/node/GX7NJQ4ZB8MHFRNJ?theme=light",
}

# Provider policy URLs are fallbacks, not a substitute for link discovery.
OFFICIAL_COOKIE_POLICY_URLS = {
    "nhs.uk": (
        "https://www.nhs.uk/our-policies/choose-your-cookie-settings/"
        "details-about-cookies-on-the-nhs-website/"
    ),
    "claude.ai": "https://www.anthropic.com/legal/cookies",
    "chatgpt.com": "https://openai.com/policies/cookie-policy/",
    "amazon.com": "https://digprjsurvey.amazon.com/csad/help/node/GVASXV5UZ64R4Y25",
}

COOKIE_POLICY_HEADING = re.compile(
    r"\bcookies? (?:policy|notice|statement)\b|^(?:details about )?cookies on [\w.-]+\.[a-z]{2,}\b", re.I
)

POLICY_HEADING = re.compile(
    r"\b(?:privacy (?:policy|notice|statement)|data protection (?:policy|notice))\b",
    re.IGNORECASE,
)


def normalize_web_url(value):
    """Accept an HTTP(S) URL or a domain with an optional path."""
    if not isinstance(value, str):
        raise ValueError("Enter a domain or HTTP(S) URL.")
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
        or "\\" in value
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Enter a domain or an HTTP(S) URL without credentials.")

    # Reading the port validates it when one is present.
    if parts.port is not None and parts.port == 0:
        raise ValueError("Enter a port between 1 and 65535.")
    return parts.geturl()


def has_policy_heading(html, pattern, *, allow_secondary=True):
    soup = BeautifulSoup(html, "html.parser")
    headings = soup.find_all(["title", "h1"])
    # Some sites use h2 as the document title. Ignore banners and footers.
    if allow_secondary and not soup.find("h1"):
        heading = soup.select_one("main h2, article h2")
        if heading and not heading.find_parent(["dialog", "footer", "aside", "nav"]) and not (
            heading.find_parent(attrs={"role": ["dialog", "alertdialog"]})
        ):
            headings.append(heading)
    return any(pattern.search(" ".join(h.get_text(" ", strip=True).split()))
               for h in headings)


def is_privacy_policy_page(html, *, allow_secondary=True):
    if "nhs" in html.lower() and has_policy_heading(
        html, re.compile(r"^your privacy on the NHS website(?:\s*[-|]\s*NHS)?$", re.I)
    ):
        return True
    return has_policy_heading(html, POLICY_HEADING, allow_secondary=allow_secondary)


def is_cookie_policy_page(html, url=None, *, allow_secondary=True):
    if "nhs" in html.lower() and has_policy_heading(
        html, re.compile(r"^details about cookies on the NHS website(?:\s*[-|]\s*NHS)?$", re.I)
    ):
        return True
    if has_policy_heading(html, COOKIE_POLICY_HEADING, allow_secondary=allow_secondary):
        return True
    if has_policy_heading(html, re.compile(r"^(?:how we use cookies|our use of cookies)$", re.I),
                          allow_secondary=allow_secondary):
        return True
    amazon_cookie_url = OFFICIAL_COOKIE_POLICY_URLS["amazon.com"]
    if url and urlsplit(url)._replace(query="", fragment="").geturl().rstrip("/") == amazon_cookie_url:
        return has_policy_heading(html, re.compile(r"^(?:about )?cookies$", re.I))
    return False


def discover_cookie_policy(page, official_cookie_url, privacy_url, errors=None):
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
            except RequestException as error:
                if errors is not None:
                    errors.append(fetch_status(error))
                continue
    if official_cookie_url and official_cookie_url not in checked:
        try:
            candidate = fetch_page_response(official_cookie_url)
            if is_cookie_policy_page(candidate.text, candidate.url):
                return candidate, "provider fallback"
        except RequestException as error:
            if errors is not None:
                errors.append(fetch_status(error))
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
                    or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] in {"cookies", "cookie-details", "cookie-policy", "cookie-notice", "ibanotice"}):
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
            if verification_html(page.text):
                skipped.append({"url": url, "reason": "verification screen"})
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


def fetch_status(error):
    status = getattr(error.response, "status_code", None)
    return "BLOCKED" if status in {401, 403, 429} else "FETCH_FAILED"


def fetch_failure_message(error, stage):
    status = getattr(error.response, "status_code", None)
    if status:
        return f"The {stage} request returned HTTP {status}."
    if isinstance(error, ProxyError):
        return f"The network proxy could not connect for the {stage} request."
    return f"Could not complete the {stage} request ({type(error).__name__})."


def source_claims(claims, url, text):
    # Only an explicit, unqualified first-party declaration assigns a purpose.
    named = re.findall(
        r"(?:^|[.!?]\s+)Our advertising cookie is named ([A-Za-z0-9_-]+)\.(?=\s|$)",
        text,
    )
    return [{**claim, "source_url": url, "advertising_cookie_names": named} for claim in claims]


def analyze_website_policy(website_url, policy_url=None, scope="all", multi_document=False, review_limit=0):
    """Extract claims from verified policy documents for the selected site."""
    result = {
        "policy_status": "NOT_FOUND",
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
        stage = "policy document" if policy_url is not None else "starting page"
        if policy_url is not None:
            policy_page = fetch_page_response(normalize_web_url(policy_url))
            result["policy_discovery"] = "manual override"
        else:
            hostname = urlsplit(website_url).hostname.removeprefix("www.")
            official_url = OFFICIAL_POLICY_URLS.get(hostname)
            official_cookie_url = OFFICIAL_COOKIE_POLICY_URLS.get(hostname)
            try:
                homepage = fetch_page_response(website_url)
            except RequestException as error:
                result["policy_status"] = fetch_status(error)
                result["policy_error"] = fetch_failure_message(error, stage)
                if not official_url and not (scope == "cookies" and official_cookie_url):
                    raise
                homepage = None

            if homepage is not None and (
                is_privacy_policy_page(homepage.text, allow_secondary=False)
                or is_cookie_policy_page(homepage.text, homepage.url, allow_secondary=False)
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
                    failures = []
                    policy_page, method = discover_cookie_policy(homepage, official_cookie_url, privacy_url, failures)
                    if failures:
                        result["policy_status"] = failures[0]
                    if policy_page is not None:
                        result["policy_discovery"] = method
                if policy_page is None:
                    # A product overview can contain privacy language without
                    # actually being the policy. Validate the fetched document.
                    privacy_sources = []
                    if hostname in {"brave.com", "amazon.com", "cookiebot.com"} and official_url:
                        # The homepage can link multiple product policies; start
                        # with the one that governs the website being audited.
                        is_linked = homepage is not None and any(
                            link["url"].rstrip("/") == official_url.rstrip("/")
                            for link in find_links(homepage.text, homepage.url)
                        )
                        privacy_sources.append((official_url, "linked" if is_linked else "provider fallback"))
                    for link in candidates[:5]:
                        if not any(url.rstrip("/") == link["url"].rstrip("/") for url, _ in privacy_sources):
                            privacy_sources.append((link["url"], "linked"))
                    if official_url and not any(url == official_url for url, _ in privacy_sources):
                        privacy_sources.append((official_url, "provider fallback"))

                    for source_url, source_method in privacy_sources:
                        try:
                            candidate = fetch_page_response(source_url)
                        except RequestException as error:
                            result["policy_status"] = fetch_status(error)
                            result["policy_error"] = fetch_failure_message(error, "policy document")
                            continue
                        if not is_privacy_policy_page(candidate.text):
                            continue
                        policy_page = candidate
                        result["policy_discovery"] = (
                            f"privacy fallback (no Cookie Policy found; {source_method})"
                            if scope == "cookies" else source_method
                        )
                        break
                if policy_page is None and homepage is not None:
                    from src.crawler.policy_navigation import discover_from_navigation
                    policy_page = discover_from_navigation(
                        homepage, fetch_page_response, is_privacy_policy_page, is_cookie_policy_page,
                        scope=scope,
                    )
                    if policy_page is not None:
                        result["policy_discovery"] = "linked from site navigation"
                if policy_page is None:
                    result.setdefault("policy_error", "No readable policy found. Supply a direct policy URL.")
                    return result

        result.pop("policy_error", None)
        result["policy_kind"] = "Cookie policy" if is_cookie_policy_page(policy_page.text, policy_page.url) else "Privacy policy"
        if verification_html(policy_page.text):
            result["policy_status"] = "BLOCKED"
            result["policy_error"] = "A verification screen replaced the policy document."
            return result
        result["privacy_policy_url"] = policy_page.url
        def validate_rendered(html):
            if result["policy_kind"] == "Cookie policy":
                return is_cookie_policy_page(html, policy_page.url)
            return is_privacy_policy_page(html)

        result["policy_text"], rendering = primary_policy_text(policy_page, validate_rendered)
        if rendering:
            result["policy_discovery"] = " · ".join(filter(None, (
                result.get("policy_discovery"), rendering,
            )))
        if not result["policy_text"]:
            result.update(policy_status="EMPTY", policy_error="The policy contains no readable text.")
            return result

        result["claims"] = analyze_policy_claims(result["policy_text"], scope=scope, review_limit=review_limit)
        primary_url = result["privacy_policy_url"]
        result["claims"] = source_claims(result["claims"], primary_url, result["policy_text"])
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
                result["claims"].extend(source_claims(claims, page.url, text))
        result["policy_status"] = "ANALYZED" if result["claims"] else "NO_CLAIMS"
    except RequestException as error:
        result.update(policy_status=fetch_status(error), policy_error=fetch_failure_message(error, stage))
    except Exception as error:
        result.update(policy_status="ANALYSIS_ERROR", policy_error=(
            "Policy analysis failed. Check the English spaCy model and document size."
            if isinstance(error, RuntimeError) else f"Policy analysis failed ({type(error).__name__})."
        ))

    return result
