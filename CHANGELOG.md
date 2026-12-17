# Plain language evidence explanations

Added an optional Groq explanation to the dashboard and CLI. The new feature explains the audit after collection. It keeps counts and verdicts under local control and labels local fallback text separately. Stored reports can be explained without visiting the site again.

# Partial browser visits

When the first page responds with HTTP 200 but does not finish loading within 20 seconds, PolicyTrace can report the cookies and requests seen on a readable page from the requested site. Partial captures skip consent clicks and policy comparison. Blocked visits and verification screens remain excluded. Older saved reports are unchanged.

# Website only cleanup

Separated development and demonstration files from live audits. Removed the demo controls and server routes. Retained saved reports, Tracker Radar data and optional runtime imports. See PolicyTrace_Archive/changes.json for the exact file list.

# PolicyTrace change log

## 16 December 2026 · Separate cookie claims

* Verified the focused checks and all four dashboard demos. In GOV.UK
  report 37, the two providers appeared separately and retained their own
  cookie evidence after reload. In SDJIC report 38, both observed third
  party domains matched Tracker Radar despite missing policy coverage.
  See `INTEGRATION_AUDIT.md` for the measurements and limitations.

* Split explicit cookie identifiers and supported cookie phrases after
  claim validation and before deduplication. Preserve the source sentence
  on each object, including when optional review is active.
* Scoped each extracted object's evidence to its own name or category.
  Kept the previous partial match behavior for combined inputs.
* Added six offline tests, including a real spaCy extraction of the
  mixed provider sentence observed in GOV.UK reports 31 and 32.
  The existing Windows verification filter includes these tests.

## 16 December 2026 · Partial cookie evidence

* Added exact cookie lists and recognition of two measurement providers
  within a single declaration. Each finding identifies only the observed
  subset. The source and visit remain attached to each matching cookie.
* Replaced generic personal data explanations for unmatched affirmative
  cookie claims with reasons covering conditions, other services,
  settings, named cookies and missing provider evidence.
* Kept unrelated tracking requests in browser observations and out of
  cookie findings. Added nine regression tests and expanded the Windows
  verification launcher. Existing reports retain their original results.
* Added handling for interrupted dashboard responses. Only connection
  resets, broken pipes and aborted connections during the write are caught.
  Added regression tests for disconnects and propagation of other errors.

## 16 December 2026 · Browser protocol recovery

* Verified all three GOV.UK visits in report 31 on the restarted server.
  The dashboard assessed 18 claims, linked one to cookie evidence and
  marked 17 inconclusive. Tracker Radar matched the single third party
  domain observed after Accept.

* Focused tests passed on the project machine. Live Myntra report 30
  confirmed that a reset after protocol recovery leaves browser evidence
  unavailable. No policy comparison could be made.

* After repeated HTTP/2 navigation errors in Myntra reports 27 and 28,
  changed the second attempt to request HTTP/1.1 for that specific error.
  Added a separate policy rendering diagnostic and three regression tests.
* Reopened SDJIC report 29 in Brave. Both observed third party domains
  retained their DuckDuckGo Tracker Radar matches. No policy was found.

## 16 December 2026 · Dashboard version check

* Added `verify_and_start.cmd` to run focused checks from the project
  environment before launching the dashboard.

* Added a notice for Python changes since startup and for servers without
  a version check. History stays accessible. Added an HTTP regression test
  covering current, changed and unavailable source timestamps.

## 16 December 2026 · Live audit recovery

* Added a fresh session retry for temporary first response failures with a
  combined navigation budget of 60 seconds. Saved reports carry a safe
  failure code and retry reason when applicable.
* Added optional rendering of a sparse primary policy before claim extraction.
  The original text is retained if rendering fails or validation rejects it.
* Clarified policy document counts and network failures in the dashboard.
  Added offline regression cases in `tests/test_recovery.py`.

## 2026-12-16 Distinguish unavailable claims from zero results

The owner ran all seven integration tests successfully in 0.257 seconds.
The dashboard now displays Unavailable if the policy request was blocked,
discovery failed or extraction returned no claims. A completed analysis
with no claims in the selected scope can still show zero. The underlying
historical records are unchanged.

Checked saved reports 21 (HTTP 403), 22 (no claims and failed browser
capture), 17 (measured zero third party requests at load) and 20 (no policy).
Fresh BMU report 23 returned HTTP 200 with three cookies, 54 site requests
and ten third party requests. It still lacked per domain tracker details.
Verify with a restarted Python process before drawing conclusions about
the live tracker detail projection.

## 2026-12-16 Module review and Tracker Radar reporting

The owner ran the offline inventory on 76 modules with zero parse errors.
The scan flagged three functions without static references and six groups of
identical function bodies. See [INTEGRATION_AUDIT.md](INTEGRATION_AUDIT.md)
for decisions. No experiment or legacy module was removed.

Unified the tracker decision in the browser and alignment code. Cached
lookups per hostname per request batch. Added per visit domain details to
the report, dashboard, print view and CLI. Historical reports stay unchanged.
Corrected finding totals for statuses outside the original summary list.
Added offline tests for tracker integration and the inventory script.

Nine isolated JavaScript checks passed. BMU reports 19 and 20 opened with
the older fields. The shell sandbox blocked execution of the new Python
tests. A fresh server run is required to check the new report fields.

## 2026-12-16 General website coverage

* Discovery uses accessible labels and image descriptions on otherwise
  empty links, ranks unique URLs and recognizes more cookie document paths.
  A leading content heading can identify a linked policy when it has no h1.
  A secondary heading alone cannot turn the starting page into a policy.
* Consent detection checks additional cookie banner containers and exact
  labels for accepting optional cookies or keeping necessary cookies only.
  A click is still recorded separately from any evidence of saved consent.
* The alignment engine recognizes additional Google Analytics wording and
  direct statements naming a cookie on the audited host. Name matches use
  case sensitive identifiers and measured phases without copying values.
  They are related observations and cannot verify purpose or transmission.
* The user ran the initial nine tests in tests/test_general_sites.py on
  Windows. All nine passed in 0.100 seconds. The local command sandbox
  could not launch Python to independently repeat the suite.
* Live dashboard report 17 captured both GOV.UK choices, 23 claims,
  four related cookie findings and 19 inconclusive findings. Report 18
  retained four cookies and two third party requests for SDJIC. The
  crawler found no readable policy and neither choice was recognized.
* After report 17, added a filter for mirrored consent options and a tenth
  test. Three pairs accounted for C05, C06, C08, C09 and C10. The saved
  report predates this filter. A JavaScript check of the new expressions
  passed 12 cookie name examples and 10 preference label examples.
  The tenth Python test and a fresh live run with this filter are pending.

## 2026-12-15 Dashboard verification

Ran the local early cookie demo and two live audits through the dashboard.
The demo flagged one potential mismatch. SDJIC returned HTTP 200, four
cookies and two third party requests. No readable policy or direct consent
controls were detected, so the report retained browser observations only.
GOV.UK captured both clicks. Four of 23 cookie claims had related cookies
and 19 remained inconclusive. These results describe individual visits.

Verified saved reports after refresh, an older report and the finding filter.
Fixed overflow at a 375 pixel viewport and checked both live reports again.
Brave opened the JSON save dialog and rendered a ten page print preview.
Both dialogs were cancelled. No exported files were inspected or printed.


## 2026-12-15 | Dashboard integration

Kept the existing Python server, local demos, alignment engine and SQLite
history. The stored report now includes its audit mode and documented
cookie names with their reference links. Missing network and cookie
snapshots are no longer displayed as measured zeros. Older reports infer
the mode from saved fields.

The dashboard shows claim and observation counts, distinguishes missing
policies from missing visits and groups new cookies by name and domain.
Added finding filters, a print option, a running indicator and responsive
report styles. JSON export retains the full report when filtering.

Added report tests and an offline Chromium dashboard test using a temporary
database. Seven isolated JavaScript checks passed with example data for
report modes, counts and filtering. The Windows runner failed before Python
started, so the Python suite has not been verified here.

## 2026-12-15 | SDJIC public website audit

The user's original alignment command reached www.sdjic.org with HTTP 200
and recorded 62 first party requests, two third party requests and four
cookies on the initial visit. Two names matched Google Analytics conventions.
The browser recorded requests to www.google-analytics.com and
www.googletagmanager.com. No consent action was tested and the crawler did
not find a readable policy. No claim comparison or payload analysis was possible.

The alignment CLI now labels measured visits with no in-scope claims as
OBSERVATIONS_ONLY and lists matched cookie categories separately from policy
findings. This applies across sites. Added reporting assertions and a fictional
college regression case. The new output has not yet been run locally.

## 2026-12-15 | Custom public websites

Removed the sample list restriction from verify_coverage.py. Custom URLs
and domains now work as command inputs, including one custom target with
--quick. Added scope and direct policy options. The original alignment CLI
shares the policy navigation fallback for linked HTML directory pages.
New JSON rows separate browser observations from claim comparison and
include newly observed cookie names and baseline third party domains.
Google Analytics cookie patterns can be related to direct affirmative
statements from matching website hosts. Generic vendor patterns carry a
vendor reference instead of a site policy attribution.

SDJIC's homepage, site map, documents and contact page were reviewed
manually. No privacy notice was identified on these pages. This does not
establish that the college has no policy. Added four regression tests
using fictional college domains. Python execution and live capture are
pending because the Windows execution environment failed to start.

## 2026-12-15 | First confirmed GOV.UK claim links

The user's 17:32 UTC run captured the baseline and both clicks with no reported
coverage gaps. Four of 23 claims had related cookie evidence. C03, C12 and C13
each matched _ga and _ga_S5RQ7FTGVR. C04 matched lux_uid. All seven links came
from three distinct names newly observed after Accept. The Reject visit listed
only cookies_preferences_set among new documented cookies. Eleven findings
had insufficient evidence and eight were not verifiable with the current test.

The 17:26 UTC run lacked the Google Analytics observations. The difference
between runs cannot be attributed to the matcher alone. The summaries do not
show whether C03, C12 and C13 represent distinct promises.

After the run, normalized descriptive visit labels in new JSON claim links to
pre_consent, accept and reject. This leaves previous reports and finding counts
unchanged. Added a regression test for mixed labels. Local execution pending.

## 2026-12-15 | GOV.UK measurement cookie evidence

The user's live run at 17:26 UTC captured both clicks. The documented names
were cookies_policy at load, cookies_preferences_set and lux_uid after Accept,
and cookies_preferences_set after Reject. These are newly observed names in
separate visits. The original 23 findings remained inconclusive (11 insufficient
evidence and 12 not verifiable). The JSON did not include individual policy quotes.

The matcher now distinguishes direct SpeedCurve cookie statements from Google
Analytics statements. The coverage output links related cookies to numbered
claims and phases. It does not infer saved preference values or transmission.
Added two regression tests using the reported pattern and representative claims.
The updated matcher still needs a local run. No historical finding was relabeled.

## 2026-12-15 | One command for a focused live check

Added `python .\verify_coverage.py --quick` to run the offline coverage tests
and then a single GOV.UK audit. The console separates initial and newly
observed postclick cookies. The JSON summary includes selected documented
cookie names per phase, excluding values. A direct affirmative GOV.UK
Google Analytics cookie claim can receive related evidence if a documented
identifier is observed on the matching host. This does not verify actual use.

Added four tests covering phase attribution, cookie value exclusion, unmatched
hosts, unconfirmed actions, conditional claims and missing measurements.
The Windows command runner failed before Python started. The expanded suite
and the new live command still need execution.

## 2026-12-15 | First ten site live run

The user supplied ten JSONL rows. Seven policies were analyzed, eight baseline
visits returned measurements and six sites produced at least one cookie claim.
All 43 claims received a finding. Seven indicated observed activity, twelve
had insufficient evidence and twenty four could not be verified by this test.
No finding confirmed or contradicted a claim. These counts measure coverage,
with no ground truth labels for accuracy.

| Site | Policy | Baseline | Cookie claims | Consent actions |
| --- | --- | --- | ---: | --- |
| Amazon India | Blocked | Blocked, HTTP 202 | 0 | Neither run |
| GOV.UK | Analyzed | Observed | 23 | Both clicked |
| Cookiebot | Blocked | Observed | 0 | Both visits failed |
| VTPoddar | Analyzed | Failed, HTTP 200 | 0 | Neither run |
| Brave | Analyzed | Observed | 1 | Neither run |
| Mozilla | Analyzed | Observed | 5 | Neither run |
| BBC | Analyzed | Observed | 3 | Neither run |
| NHS | Missing | Observed | 0 | Neither run |
| Python | Analyzed | Observed | 9 | Neither run |
| Wikipedia | Analyzed | Observed | 2 | Neither run |

Only GOV.UK returned every requested observation. All 23 of its findings
were inconclusive. Review the claim wording and evidence reasons before
changing the matching rules.

After this run, added the NHS website policy and cookie document fallbacks,
recognized their headings and added an offline summary of existing reports.
New records distinguish the baseline measurement from the consent status
and include limited error details by phase. Four additional offline tests
are pending execution. The original 13 passed before these changes.

## 2026-12-15 | Offline coverage tests passed

The user ran `python -m unittest discover -s tests -p test_live_coverage.py -v`
in the local Windows project. All 13 tests passed in 21.904 seconds.
The suite checks the Amazon India notice fallback with sample HTML,
verification screen detection, missing measurements, consent coverage,
alignment calls and cookie value redaction in the report.

The tests use controlled inputs. Live policy retrieval, browser observations
and claim comparisons across the ten public sites still need verification.

## 2026-12-14 | Live audit coverage and Amazon India

The original Amazon India report showed no policy, three first party requests,
five third party requests and one cookie. Neither consent action was observed.
The privacy notice and its cookie section were verified manually in a browser.
The original report does not establish whether a verification screen was served.

Added the India notice as a policy fallback and checks for common verification
screens in the browser and policy pipeline. The CLI lists observed cookie names,
domains and landing HTTP status. Missing documents now explain why alignment
was skipped. Added offline regression cases and a ten site coverage command
that writes one aggregate JSON record per site, including missing stages.

The Windows execution environment prevented the initial Python run.
See the December 15 entry for the subsequent local test results.

## 2026-12-14 | Live website audit instructions

Added a GOV.UK example to the original alignment command help and README.
Documented the difference between the browser target and an optional policy URL.
The live homepage displayed both consent actions and linked to the cookie policy.
No consent choices were changed during this manual check. The Windows command
runner failed before Python launched, so no new automated audit was recorded.

This file tracks changes, evidence and decisions. Add a dated entry for each meaningful change. Include what changed, why, how it was checked, which metrics moved, any limitations and what remains. Use the [evaluation notes](experiments/PolicyIE.md) for commands and methodology.

## 2026-12-14 | Cookie promise and observed consent timing

The demo verifier now passes all three visits to the matcher and selects the
advertising cookie denial instead of assuming it is the first finding.
The matcher reports `observed_related_cookie` with phase `after Accept` only
when a known advertising cookie first appears after a confirmed Accept click,
is absent before any choice across visits and is absent after a confirmed
Reject click. Both controls must close. This is a timing observation, not a
legal conclusion. Existing early cookie and post rejection mismatch checks
remain in place.

Eight offline Python tests cover the timing decision and incomplete evidence.
A separate JavaScript simulation matched the expected outcomes in 15 scenarios.
The Windows sandbox failed before Python started. The actual Python tests and
Playwright demos remain unverified. From the project root, run

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -p test_consent_timing.py
.\venv\Scripts\python.exe .\verify_demo.py --end-to-end
```

## 2026-12-14 | Accuracy review and new evaluation data

**Tracking.** Linked this log from the README. Added automatic accuracy reporting and append only metric history to the two PolicyIE experiment commands. Added an offline dataset checker and tests for history, overlapping labels and mismatched tokens. Model predictions and the dashboard are unchanged.

**Decision.** Keep the existing rules in the dashboard. Keep the classifier separate while we investigate sharing false positives. No model was retrained in this review.

**Results.** Each category is a separate yes or no question about the same 4,097 PolicyIE development sentences. Accuracy counts correct positive and negative predictions. F1 balances precision and recall. The rule changes used this development data. The classifier used five validation folds grouped by policy. The comparison is exploratory.

| Category | Method | Accuracy | Precision | Recall | F1 | False positives | Missed positives |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Collection and use | Rules | 85.2% | 56.3% | 81.3% | 66.5% | 469 | 139 |
| Collection and use | Classifier | 88.7% | 65.5% | 79.8% | 71.9% | 313 | 150 |
| Sharing | Rules | 95.3% | 72.9% | 69.5% | 71.2% | 88 | 104 |
| Sharing | Classifier | 94.4% | 64.0% | 75.1% | 69.1% | 144 | 85 |

The classifier made 145 fewer collection errors and 37 more sharing errors. Only 341 sentences have a sharing label. Always predicting no sharing would achieve 91.7% accuracy and zero recall. The positive and negative examples have equal total weight in training, and the model uses a 0.5 threshold for both topics. Test alternative thresholds on development predictions before selecting one. The counts alone cannot establish the cause of any individual error.

**Data.** Prepared [PI-Extract](https://github.com/um-rtcl/piextract_dataset) as a separate local research dataset. Checked all eight annotation files, aligned tokens, preserved overlapping labels and counted 3,035 training and 1,029 validation sentence records. There are 20 exact sentence texts in both splits, affecting 29 validation rows. Keep the original files separate from PolicyIE. See the [dataset notes](experiments/PIExtract.md).

**Verification.** Recomputed metrics from the previous confusion counts. Parsed PI-Extract in a separate calculation environment. Windows could not start the local Python sandbox. Local Python tests and model reproduction remain pending.

## 2026-12-13 | Classifier experiment

Trained separate TF-IDF logistic regression classifiers for collection and sharing. Held out entire policies during cross validation. Saved the experimental model locally. The reference run used JavaScript. Added a NumPy implementation and tests. The 1,001 PolicyIE test sentences are reserved.

## 2026-12-13 | Extraction improvements

Filtered navigation, headings and visitor instructions. Improved passive actors, recipients, negation and consent conditions. Separated confidentiality from retention. Collection F1 moved from 62.1% to 63.6% and then 66.5%. Sharing F1 moved from 66.8% to 68.1% and then 71.2%. The previous run passed 51 offline tests. The Windows environment blocked browser test setup.

## Earlier MVP work

Added local audit history, a dashboard, demo pages and live coverage checks. Browser observations include the initial visit, acceptance and rejection where controls are available. Missing coverage remains visible. A report cannot establish legal compliance.
