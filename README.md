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

The dashboard stores local reports in data/audits.sqlite3. The local DuckDuckGo Tracker Radar lookup uses src/data/trackers/tracker-radar/domains/US. Preserve both directories. Keep credentials in your local environment and out of Git. Groq review is optional.

## Local files

The dashboard creates its history database on first use. Keep audit reports, credentials, virtual environments and local backups out of Git. The public project contains the website auditing application. Saved reports from earlier versions can still be opened on the original computer.
