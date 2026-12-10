import unittest

from playwright.sync_api import sync_playwright

from src.browser.consent import (
    click_consent, detect_consent_actions, open_consent_preferences,
)


class ConsentContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)

    def test_ignores_unrelated_generic_buttons(self):
        self.page.set_content("<button>Accept</button><button>Reject</button>")
        self.assertEqual(detect_consent_actions(self.page), [])
        self.assertFalse(click_consent(self.page, "accept")["clicked"])

    def test_picks_accept_inside_cookie_banner(self):
        self.page.set_content(
            '<button id="other" onclick="window.wrongClick=true">Accept</button>'
            '<div aria-label="Cookie consent"><button>Accept</button></div>'
        )
        self.assertTrue(click_consent(self.page, "accept")["clicked"])
        self.assertFalse(self.page.evaluate("Boolean(window.wrongClick)"))

    def test_reject_inside_preferences(self):
        self.page.set_content(
            '<button onclick="document.querySelector(\'#prefs\').hidden=false">Manage cookies</button>'
            '<div id="prefs" role="dialog" aria-label="Cookie preferences" hidden>'
            '<button>Reject All Cookies</button><button>Save choices</button></div>'
        )
        self.assertEqual(detect_consent_actions(self.page), [])
        self.assertEqual(open_consent_preferences(self.page)["status"], "opened")
        self.assertTrue(click_consent(self.page, "reject")["clicked"])
        self.assertFalse(click_consent(self.page, "accept")["clicked"])

    def test_unmarked_banner_requires_two_cookie_specific_choices(self):
        self.page.set_content("<button>Accept All Cookies</button>")
        self.assertEqual(detect_consent_actions(self.page), [])
        self.page.set_content("<button>Accept All Cookies</button><button>Reject All Cookies</button>")
        self.assertEqual(detect_consent_actions(self.page), ["accept", "reject"])
