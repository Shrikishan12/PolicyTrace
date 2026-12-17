"""Recognize common verification screens without treating footer links as content."""

import re

from bs4 import BeautifulSoup


def is_verification_screen(title, text):
    title = " ".join((title or "").lower().split())
    if title in {"robot check", "captcha", "verify you are human", "human verification"}:
        return True
    # Restrict prompts to opening text on short screens. A full policy may
    # describe CAPTCHAs or mention verification in a paragraph.
    body = " ".join((text or "").lower().split())
    if len(body) > 1600:
        return False
    return bool(re.search(
        r"enter the characters you see below|"
        r"click the button below to continue shopping|"
        r"we (?:just )?need to make sure you['’]re not a robot|"
        r"verify (?:that )?you are (?:a )?human (?:to continue|by completing)|"
        r"checking (?:your browser|if the site connection is secure)|"
        r"performing security verification",
        body[:600],
    )) or (title in {"just a moment...", "just a moment…"}
           and ("verify" in body or "enable javascript and cookies" in body))


def verification_html(html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    return is_verification_screen(title, (soup.body or soup).get_text(" ", strip=True))
