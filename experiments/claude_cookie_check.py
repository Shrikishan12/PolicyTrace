"""Compare one documented identifier in fresh, logged-out Claude sessions."""
import argparse
import json

from src.browser.behavior_pipeline import run_all_behavior_tests

URL = "https://claude.ai/login"
NAME = "_fbp"
DOMAIN = "claude.ai"
PURPOSE_SOURCE = "https://developers.facebook.com/documentation/ads-commerce/conversions-api/parameters/fbp-and-fbc"
POLICY_SOURCE = "https://www.anthropic.com/legal/cookies"


def matches(cookie):
    return cookie.get("name") == NAME and cookie.get("domain", "").lstrip(".").lower() == DOMAIN


def observation(behavior):
    choice = behavior.get("consent", {})
    jars = behavior.get("cookies", {})
    before = jars.get("after_page_load")
    after = jars.get("after_action")
    clicked = choice.get("status") == "clicked" and choice.get("clicked") is True
    return {
        "http_status": behavior.get("http_status"),
        "final_page": behavior.get("final_page"),
        "consent_status": choice.get("status", "not_run"),
        "button": choice.get("matched_label"),
        "button_clicked": clicked,
        "controls_after_click": choice.get("post_click_controls"),
        "before_choice": any(map(matches, before)) if before is not None else None,
        "after_click": any(map(matches, after)) if clicked and after is not None else None,
        "first_observed_after_click": (
            any(map(matches, jars.get("new_after_action", []))) if clicked and after is not None else None
        ),
    }


def self_test():
    marker = {"name": "anthropic-consent-preferences", "domain": ".claude.ai"}
    target = {"name": NAME, "domain": ".claude.ai", "value": "must not be reported"}
    wrong_host = {"name": NAME, "domain": ".unrelated.example"}
    assert matches(target) and not matches(marker) and not matches(wrong_host)
    sample = {"consent": {"status": "clicked", "clicked": True},
              "cookies": {"after_page_load": [], "after_action": [target],
                          "new_after_action": [target]}}
    result = observation(sample)
    assert not result["before_choice"] and result["after_click"] and result["first_observed_after_click"]
    assert "must not be reported" not in json.dumps(result)
    sample["cookies"]["after_page_load"] = [target]
    sample["cookies"]["new_after_action"] = []
    result = observation(sample)
    assert result["before_choice"] and result["after_click"] and not result["first_observed_after_click"]
    sample["consent"] = {"status": "NOT_TESTABLE", "clicked": False}
    assert observation(sample)["after_click"] is None
    print("PASS: exact name and domain, unknown/choice cookies excluded, pre-existing and new separated, unconfirmed actions not assessed.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="Run only offline classification checks")
    args = parser.parse_args()
    self_test()
    if args.test:
        return
    observations = run_all_behavior_tests(URL)
    print(json.dumps({
        "experiment_target": f"{NAME} on {DOMAIN}",
        "purpose_reference": PURPOSE_SOURCE,
        "site_policy": POLICY_SOURCE,
        "scope": "No login; browser cookie presence only; no cookie values, saved-choice check, payload inspection, or violation verdict.",
        "observations": {key: observation(observations.get(key, {}))
                         for key in ("pre_consent", "accept", "reject")},
    }, indent=2))


if __name__ == "__main__":
    main()
