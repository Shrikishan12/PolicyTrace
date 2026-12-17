"""Recover text from a selected policy whose initial HTML is a script shell."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from src.crawler.page_checks import verification_html
from src.browser.protocol_retry import navigation_error, transport_options
from src.policy.extractor import extract_policy_text


POLICY_PROSE = re.compile(
    r"\b(?:collect(?:s|ed|ing)?|stor(?:e|es|ed|ing)|shar(?:e|es|ed|ing)|"
    r"process(?:es|ed|ing)?|us(?:e|es|ed|ing)|retain(?:s|ed)?|disclos(?:e|es|ed)|"
    r"set(?:s)?|protect(?:s|ed)?)\b", re.I,
)


def needs_render(html, text):
    if len(text) >= 3500 or (len(text) >= 180 and POLICY_PROSE.search(text)):
        return False
    if "<script" not in html.lower() or verification_html(html):
        return False
    soup = BeautifulSoup(html, "html.parser")
    return bool(soup.select_one(
        '#root, #app, #__next, #__nuxt, [data-reactroot], [ng-app], '
        'script[type="module"], script[src], script#__NEXT_DATA__'
    ))


def _document(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
        return None
    return parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), parts.query


def _render_html(url, *, http1=False):
    from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, timeout=10000, **transport_options(http1))
        try:
            page = browser.new_page()
            response = page.goto(url, wait_until="commit", timeout=20000)
            if (response is None or not 200 <= response.status < 300
                    or _document(page.url) != _document(url)):
                return ""
            try:
                page.wait_for_function(
                    """() => {
                        const root = document.querySelector('main,[role=main],article') || document.body;
                        const text = root?.innerText || '';
                        return document.readyState !== 'loading' && text.length >= 300 &&
                            /cookies?|personal (data|information)/i.test(text) &&
                            /collect|process|retain|store|use|share|disclose|set /i.test(text);
                    }""",
                    timeout=32000,
                    polling=250,
                )
            except BrowserTimeout:
                # Short policies may be complete even without 300 characters.
                pass
            return page.content() if _document(page.url) == _document(url) else ""
        finally:
            browser.close()


def primary_policy_text(page, validate):
    """Return the best available policy text and a safe provenance note."""
    original = extract_policy_text(page.text)
    if not needs_render(page.text, original) or not _document(page.url):
        return original, ""
    transport = ""
    try:
        try:
            html = _render_html(page.url)
        except Exception as exc:
            if navigation_error(exc) != "ERR_HTTP2_PROTOCOL_ERROR":
                raise
            transport = " (HTTP/1.1 retry)"
            html = _render_html(page.url, http1=True)
        if html and not verification_html(html) and validate(html):
            rendered = extract_policy_text(html)
            if len(rendered) > len(original) and POLICY_PROSE.search(rendered):
                return rendered, "browser rendered policy" + transport
    except Exception as exc:
        # Rendering is optional. Keep the static source if Chromium cannot load it.
        code = navigation_error(exc)
        return original, f"policy rendering failed{transport} ({code}), used initial HTML"
    return original, "no additional policy text from browser" + transport
