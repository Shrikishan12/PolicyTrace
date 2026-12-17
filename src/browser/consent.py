import re
from time import monotonic


ACCEPT_TEXTS = [
    "Accept All",
    "Accept",
    "Allow All",
    "Allow",
    "I Agree",
    "Agree",
    "Accept Cookies",
    "Accept All Cookies",
    "Accept additional cookies", "Allow all cookies", "Accept optional cookies",
]

REJECT_TEXTS = [
    "Reject All",
    "Reject",
    "Decline",
    "Deny",
    "Reject Cookies",
    "Reject All Cookies",
    "Reject additional cookies", "Reject optional cookies", "Decline all cookies",
    "Use necessary cookies only", "Only necessary cookies",
]


ACCEPT_TEXTS.extend(["Allow optional cookies", "Agree to all cookies"])
REJECT_TEXTS.extend([
    "Decline all", "Deny all", "Reject non-essential cookies",
    "Reject nonessential cookies", "Necessary cookies only",
    "Essential cookies only", "Accept necessary cookies only",
    "Accept essential cookies only",
])

# Recognise known consent containers plus semantic cookie dialogs.
CONSENT_CONTAINERS = (
    '#onetrust-banner-sdk, #onetrust-pc-sdk, #CybotCookiebotDialog, '
    '.govuk-cookie-banner, [data-module="govuk-cookie-banner"], '
    '#didomi-notice, #didomi-popup, [data-cookie-consent], '
    '[aria-label*="cookie consent" i], [aria-label*="cookie banner" i], '
    '[aria-label*="cookie preferences" i], [aria-label*="cookie settings" i]'
)
COOKIE_CONTEXT = re.compile(r"\bcookies?\b", re.IGNORECASE)
PREFERENCE_TEXTS = (
    "Cookie preferences", "Cookie settings", "Manage cookies",
    "Manage cookie preferences", "Customize cookie settings",
)
SCOPED_PREFERENCE_TEXTS = ("Customize", "Manage preferences", "More options")


def exact_button_labels(texts):
    return re.compile(r"^\s*(?:" + "|".join(r"\s+".join(map(re.escape, text.split())) for text in texts) + r")\s*$", re.IGNORECASE)


def unique_button(scope, texts):
    """Return an unambiguous visible match, or do nothing."""
    matches = [
        control for control in scope.get_by_role(
            "button", name=exact_button_labels(texts)
        ).all()
        if control.is_visible() and control.is_enabled()
    ]
    if len(matches) != 1:
        return None
    control = matches[0]
    label = control.get_attribute("aria-label") or control.inner_text(timeout=500)
    return {"found": True, "label": " ".join(label.split()) or texts[0], "control": control}


def consent_scopes(frame):
    explicit = frame.locator(CONSENT_CONTAINERS)
    dialogs = frame.locator("dialog, [role=dialog], [role=alertdialog]").filter(has_text=COOKIE_CONTEXT)
    banners = frame.locator(
        '#cookie-banner, #cookie-consent, #cookie-notice, .cookie-banner, '
        '.cookie-consent, .cookie-notice, [role="region"][aria-label*="cookie" i]'
    ).filter(has_text=COOKIE_CONTEXT)
    return explicit.or_(dialogs).or_(banners).all()


def find_consent_control(page, action):
    """Find a visible consent control without clicking it."""
    if action == "accept":
        texts, other = ACCEPT_TEXTS, REJECT_TEXTS
    elif action == "reject":
        texts, other = REJECT_TEXTS, ACCEPT_TEXTS
    else:
        raise ValueError("action must be 'accept' or 'reject'")

    for frame in page.frames:
        try:
            for scope in consent_scopes(frame):
                match = unique_button(scope, texts)
                if match:
                    return match

            # Some sites render unmarked banners. Require both explicitly
            # cookie-labelled opposite choices in the same frame. Never
            # fall back to generic Accept, Agree, or Reject page-wide.
            specific = [label for label in texts if "cookie" in label.lower()]
            opposite = [label for label in other if "cookie" in label.lower()]
            if unique_button(frame, opposite):
                match = unique_button(frame, specific)
                if match:
                    return match
        except Exception:
            # Detached/replaced frames can be searched again on the next poll.
            continue
    return {"found": False, "label": None, "control": None}


def find_preferences_control(page):
    """Find a settings opener, not a generic confirmation or navigation link."""
    for frame in page.frames:
        try:
            for scope in consent_scopes(frame):
                match = unique_button(scope, PREFERENCE_TEXTS + SCOPED_PREFERENCE_TEXTS)
                if match:
                    return match
            match = unique_button(frame, PREFERENCE_TEXTS)
            if match:
                return match
        except Exception:
            continue
    return None


def open_consent_preferences(page):
    match = find_preferences_control(page)
    if not match:
        return {"status": "not_found", "label": None}
    try:
        match["control"].click(timeout=2000)
        return {"status": "opened", "label": match["label"]}
    except Exception:
        return {"status": "open_failed", "label": match["label"]}


def detect_consent_actions(page):
    """Report which recognised consent choices are visible on the page."""
    return [
        action
        for action in ("accept", "reject")
        if find_consent_control(page, action)["found"]
    ]


def wait_for_consent_actions(page, action, timeout_ms=5000, check_preferences=False):
    """Allow late-rendering banners without guessing or forcing a click."""
    deadline = monotonic() + timeout_ms / 1000
    while True:
        snap = detect_consent_actions(page)
        if action in snap or (action is None and snap):
            return snap
        if check_preferences and action is None and find_preferences_control(page):
            return snap
        remaining_ms = int((deadline - monotonic()) * 1000)
        if remaining_ms <= 0:
            return snap
        page.wait_for_timeout(min(250, remaining_ms))


def click_consent(page, action):
    """Click a recognised consent control and preserve audit details."""
    match = find_consent_control(page, action)

    if not match["found"]:
        return {
            "action": action,
            "clicked": False,
            "status": "not_found",
            "matched_label": None,
        }

    try:
        match["control"].click(timeout=2000)
        return {
            "action": action,
            "clicked": True,
            "status": "clicked",
            "matched_label": match["label"],
        }
    except Exception:
        return {
            "action": action,
            "clicked": False,
            "status": "click_failed",
            "matched_label": match["label"],
        }
