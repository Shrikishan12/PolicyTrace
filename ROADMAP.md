# PolicyTrace Roadmap

**Goal:** Compare a website's exact privacy or cookie policy wording with what a fresh browser session actually observes. Show what could not be tested instead of guessing.

**How it fits together:** Policy text → claim extraction (spaCy, optional Groq) → browser observations (Playwright) → alignment report. The browser records evidence; the report compares that evidence with the claim.

## V1 · Reliable audit (current)
- [x] Verify the two localhost demos with `python .\verify_demo.py` from the project root with the virtual environment active. One waits for consent; the other sets a demo advertising cookie before any choice.
- [x] Try a fresh, logged-out visit to ChatGPT.com with Groq off. The browser received HTTP 403, so cookie presence and consent behavior were not verified.
- [x] Record access blocks such as HTTP 403 as `BLOCKED` in the browser pipeline; the report skips unavailable evidence and verdicts.
- [x] Report `NOT_TESTABLE` for unconfirmed consent choices on accessible pages. Evidence not observed in a successful capture does not establish compliance.
- [x] Verified both cookie demos, a local HTTP 403, and a page without consent controls. Zero LLM calls.

**Done when:** Both demos still pass, the 403 test reports `BLOCKED` without a clean verdict, and unconfirmed choices are never reported as clicked.

## V2 · Better policy extraction
- Build a small set of labeled sentences, starting with the college policy's voluntary-information clause.
- Test empty, condition-dropping, and meaning-reversing Groq responses offline first. Keep the validated rule-based claims when the review is unusable.
- Review only ambiguous public policy sentences. Start with a three-call audit cap, cache repeats, and stop optional review on a rate-limit response. Never send chats, cookie values, or raw browser logs.

**Done when:** The labeled tests show whether review retains the correct meaning, and the audit still finishes if the model is unavailable.

## V3 · Simple web app
- Enter a URL and see the exact claim, source link, browser evidence by phase, and a plain-language result.
- Keep the scope clear: public, logged-out observations, not legal verdicts. Preserve `BLOCKED` and `NOT_TESTABLE` in the UI.

**Done when:** Someone else can run a demo audit and trace each result to the policy wording and browser evidence without reading the code.
