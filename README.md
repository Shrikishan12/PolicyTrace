# PolicyTrace

PolicyTrace is a Python prototype for comparing what a website says in its privacy policy with what can be observed in a browser. It shows the original policy wording, the structured claims extracted from it, and what the browser evidence can establish for each claim.

## Run PolicyTrace

From the project folder in PowerShell, install the dependencies, spaCy model, and Playwright browser. If your existing virtual environment already has them, start with one of the audit commands below.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m spacy download en_core_web_sm
.\venv\Scripts\python.exe -m playwright install chromium
```

**Audit a website from a domain.** PolicyTrace adds HTTPS, follows redirects during policy discovery, and tries to locate the policy. It has official policy fallbacks for Claude and ChatGPT.

```powershell
.\venv\Scripts\python.exe -m src.alignment.alignment_engine claude.ai
```

**Analyze a policy directly.** A page recognized as a privacy policy produces a policy-only report without opening Playwright.

```powershell
.\venv\Scripts\python.exe -m src.alignment.alignment_engine anthropic.com/legal/privacy
```

**Supply a policy explicitly for a website audit.** The first argument stays the browser target. The policy comes from the address passed to `--policy-url`.

```powershell
.\venv\Scripts\python.exe -m src.alignment.alignment_engine claude.ai --policy-url https://www.anthropic.com/legal/privacy
```

The CLI also accepts `--url`. With no arguments it uses the college demo site, `vtpoddar.com`.

Set `GROQ_API_KEY` in the project’s `.env` to enable successful Groq review. The pipeline reviews only unclear or incomplete sentences, with at most three attempts per analysis and no automatic retries. It preserves validated local claims if review fails or changes their meaning and stops optional review on HTTP 429. Groq receives the policy sentence and its candidate claim fields. Browser observations stay outside that call.

## Check the two local demo pages

From the project folder, run the following command after installing the dependencies and Chromium.

```powershell
.\venv\Scripts\python.exe verify_demo.py
```

The script opens each page in a fresh browser session and checks the result before any consent click. Both pages load exclusively from the local server. The waiting page should show zero new cookies and `NOT_VERIFIABLE_WITH_CURRENT_TEST`. The early-cookie page should show the known demo advertising cookie and `POTENTIAL_MISMATCH`. Both pages should report zero third-party requests. The script supplies the claim directly and runs without a Groq key.

## How it works

| Stage | Current implementation |
|---|---|
| Policy discovery and extraction | Requests and BeautifulSoup fetch the page, rank privacy links, and extract the policy text. |
| Claim analysis | spaCy finds candidate actions in relevant sentences. Validation and action normalization produce structured claims. Groq reviews the sentence and candidates, with validated spaCy claims available as a fallback. |
| Browser observation | Playwright records page-load requests and cookies. If it recognizes consent controls, the pipeline can run separate Accept and Reject sessions and record whether each click succeeded. |
| Domain and tracker classification | `tldextract` compares registrable domains. The local DuckDuckGo Tracker Radar dataset provides available ownership and category metadata for third-party domains. Domain classification in the active browser flow uses the registrable domain. |
| Alignment and reporting | Python rules evaluate the claims against available evidence. Fixed templates explain each claim in plain language alongside the original wording and structured fields. |

The active CLI is [the alignment engine](src/alignment/alignment_engine.py). See [the project plan](PROJECT_PLAN.md) for the remaining steps.

## Reading the report

A claim can include an action, polarity, data object, condition, and recipient. `affirms` means the policy describes or permits the practice under the given scope. `denies` means the policy says the practice does not occur under that scope. One policy sentence can contain multiple actions, so the same sentence can currently appear under several claim IDs.

A request to an analytics domain shows network activity. A browser cookie shows cookie activity. Establishing that a particular data item was shared requires evidence that ties the item to the action, recipient, and applicable conditions. The prototype inspects request metadata and cookie activity. Direct payload inspection is outside the current demo scope.

| Report status | Meaning |
|---|---|
| `NOT_TESTABLE` | The browser found no recognized consent control. Accept and Reject are skipped in this case. Page-load activity can still be measured. |
| `OBSERVED_ACTIVITY` | Relevant browser activity was observed, with the strength of that evidence explained in the report. |
| `NOT_VERIFIABLE_WITH_CURRENT_TEST` | The current page-load test cannot evaluate the claim. |
| `INSUFFICIENT_EVIDENCE` | The run did not produce enough matching evidence to assess the claim. |

Results apply to the tested browser session, page, and observation window. Tracker Radar matches provide context for investigation. The report makes no legal compliance determination.

## Prototype status

- The policy-only path was verified live against Anthropic’s policy. The Claude and ChatGPT discovery paths resolved to their official policy pages. The local extraction check verifies that claims were generated. Claim accuracy still needs a hand-checked sample.
- Consent-button matching passed local checks for supported labels, capitalization and whitespace, and unrelated buttons. A full current browser run with a confirmed Accept and Reject remains to be verified.
- The CLI report shows the baseline and confirmed Accept and Reject outcomes. For a confirmed click it lists likely tracking domains observed afterward, domains first seen after the click, and newly created cookies. Claim-by-claim alignment uses the baseline. Failed or unavailable browser tests have explicit statuses.
- SQLite audit history, Streamlit, and the final college report and slides follow the working prototype.
