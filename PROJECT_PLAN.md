# PolicyTrace Project Plan

## Goal

Finish a working college-project prototype that traces a privacy-policy claim back to its source sentence and compares it with relevant browser evidence. A reader should be able to understand the policy wording, the structured interpretation, what happened during the audit, and which parts of the claim the test could assess.

## Current architecture

```text
Website domain or privacy policy URL
  ├─ Policy: Requests + BeautifulSoup → spaCy → validation and normalization
  │          → Groq review, with validated spaCy claims as a fallback
  └─ Browser audit: Playwright → requests and cookies → tldextract + Tracker Radar
                                        ↓
                           Evidence-aware Python alignment
                                        ↓
                            One readable terminal report
```

A recognized direct policy URL takes the policy path only. A domain runs policy discovery and keeps that domain as the browser target. The optional policy override pairs a website audit with a known policy. The Groq integration reviews structured claims. Plain-language explanations come from fixed templates.

## Checkpoint

| Work | Status |
|---|---|
| Policy discovery and direct input | Implemented. Live checks resolved Claude and ChatGPT to their official policies and ran direct analysis on Anthropic’s policy. |
| Claim extraction and reporting | Implemented. The report shows source wording, action, polarity, data, condition, recipient, and plain-language interpretation. Exact claim records are deduplicated in the analysis pipeline. Grouping multiple actions under one source sentence is pending. |
| Browser observation and tracker metadata | Implemented. Network and cookie observations are available in the browser pipeline, with Tracker Radar enrichment for third-party domains. |
| Consent label matching | Fixed and checked locally against supported labels and unrelated buttons. The browser skips action sessions when no recognized control is detected. |
| Consent comparison | Displayed in the CLI. Controlled test data verified confirmed clicks, activity that continued after Reject, and unavailable or failed actions. Claim-by-claim alignment uses the baseline. A live audit with both consent actions confirmed remains to be verified. |
| Evidence-aware alignment | Network activity, cookies, and direct data evidence are represented separately. Direct payload inspection is outside the current demo. The placeholder for direct evidence currently matches by action and needs stricter scope matching before it can support verification or a potential mismatch. |
| Delivery | CLI prototype first. File cleanup, final college report, slides, and optional product features follow. |

## Next steps

1. **Verify the consent comparison in a live browser.** Run against a controlled page with both consent buttons and known activity after each click. Verify that it agrees with the reported baseline, Accept, and Reject observations. Repeat with a page that has no recognized controls.
2. **Make acquisition and test failures visible.** The report now distinguishes failed browser sessions and unconfirmed clicks from a successful zero-activity run. Extend explicit failure reporting to policy acquisition and validate it with a failed policy fetch.
3. **Strengthen claim-to-evidence matching.** Check the action, data object, recipient, conditions, and source when evaluating any direct evidence. Test with synthetic evidence that matches and evidence that differs in one field. Continue to report requests and cookies as observations. A claim about submitted form data, for example, should remain unverified in a page-load-only audit.
4. **Group the report by source sentence.** Print the original wording once and show the individual actions underneath it. For each action, keep the structured fields, the plain-language interpretation, and the evidence-based result.
5. **Verify one repeatable end-to-end audit.** Run from VS Code on a site where the consent actions can be confirmed and on a site without a recognized banner. Hand-check a small sample of claims for action, negation, scope, and recipient. Check behavior when Groq is unavailable, including whether the local fallback completes with clear output.
6. **Review the file inventory and finish the college deliverables.** Identify the active modules, tests, configuration and dataset files, and earlier experiments. Check references before proposing any deletion and review removals with the project owner. Once the prototype is verified, use the actual architecture, screenshots, and test results in the college report and slides.

For each implementation step, explain the current behavior, the expected change in the output, which files it affects, and how the result will be verified. Work through one focused change at a time to keep the prototype easy to test and review.

## College deliverables

For AI-504, document how the crawler, spaCy extraction, Playwright observation, and Tracker Radar data produce the evidence in the demo. Describe the Groq prompt and structured review separately from the Python rules that determine the audit result. Use actual screenshots and expected-versus-observed test results in the submission. Confirm which optional LLM and agent components the course requires before adding them.

## Later scope

- SQLite for audit history and Streamlit for browsing the reports.
- Broader consent and policy discovery coverage across sites.
- A local report narrative with Ollama and LangChain if the course deliverable still calls for it. The prototype already uses Groq for structured claim review and Python templates for explanations.
- Agent orchestration after the audit and reporting workflow is stable.
