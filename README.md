# PolicyTrace

PolicyTrace compares public privacy statements with cookies and network requests observed in a signed out browser. It runs locally and does not determine legal compliance.

## Windows setup

Use the existing virtual environment if it is already configured. For a fresh setup run these commands in the project folder.

~~~powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m spacy download en_core_web_sm
.\venv\Scripts\python.exe -m playwright install chromium
~~~

## Run an audit

Open start_policytrace.cmd and keep the console open. Enter a public website. Supply a direct policy URL in the optional field when automatic discovery fails. Select All claims to include statements outside cookie use. A policy document entered by itself runs text analysis only.

For the command line run the following from the project root.

~~~powershell
.\venv\Scripts\python.exe -m src.alignment.alignment_engine www.gov.uk
~~~

The browser attempts separate visits for the initial page and consent choices. An unavailable visit cannot establish the absence of cookies. A click alone cannot establish saved consent. A matching cookie name cannot prove what happened to personal information.

### Partial browser visits

After an HTTP 200 response, PolicyTrace waits up to 20 seconds for the document to finish parsing. If the wait expires on a readable page from the requested site, it shows the available cookie names and request counts for that interval. The report marks the visit as partial, skips consent actions and leaves all policy claims unassessed. A zero applies only to that interval. An unavailable value means the measurement could not be made. Run a new audit to check the site again. Saved reports retain their original results.

The dashboard stores local reports in data/audits.sqlite3. The local DuckDuckGo Tracker Radar lookup uses src/data/trackers/tracker-radar/domains/US. Preserve both directories. Keep credentials in your local environment and out of Git. Groq review is optional.

## Explain evidence with Groq

Open a website report, including one from history, and choose **Explain evidence with Groq**. The report shows locally computed facts alongside short explanations. The model cannot write to the evidence or change finding statuses. Review the original evidence before relying on the wording.

Set GROQ_API_KEY in your local environment or in a private .env file in the project root. Restart the server after changing the configuration. GROQ_MODEL optionally selects a Groq model with structured JSON support. The explanation request sends aggregate counts, visit outcomes, fixed limitations and a generic example of a supported policy promise when available. It excludes website URLs, original policy text, cookie and domain names, and raw request records. If Groq is unavailable, local explanations are labelled separately. Successful AI explanations are stored with the original report and included in JSON exports and printouts.

The CLI flag --explain requests the summary after an audit. The separate --groq flag sends policy sentences for extraction review. Neither flag is required for an ordinary audit.

## Local files

The dashboard creates its history database on first use. Keep audit reports, credentials, virtual environments and local backups out of Git. The public project contains the website auditing application. Saved reports from earlier versions can still be opened on the original computer.
