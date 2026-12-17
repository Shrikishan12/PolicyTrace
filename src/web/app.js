"use strict";
const $ = id => document.getElementById(id);

function add(parent, tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  parent.append(e);
  return e;
}
function link(parent, url) {
  if (!url || !/^https?:\/\//.test(url)) return;
  const a = add(parent, "a", url);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
}
function showServerStatus(state) {
  const notice = $("serverNotice");
  if (!notice) return;
  const messages = {
    changed: "Python files changed since this server started.",
    unknown: "This server could not check for Python changes.",
    legacy: "This server predates the dashboard version check."
  };
  const reason = messages[state || "legacy"];
  notice.hidden = !reason;
  notice.textContent = reason
    ? reason + " To load the latest code, press Ctrl+C in the PolicyTrace server window, reopen start_policytrace.cmd and refresh this page. Saved reports remain available."
    : "";
}

async function request(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("The dashboard server is unavailable. Open start_policytrace.cmd, keep the terminal open and reload this page.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data?.error || "Could not open this report.");
  if (url === "/history") showServerStatus(response.headers.get("X-PolicyTrace-Sources"));
  return data;
}
function alertUser(message) {
  $("progress").textContent = message;
  $("progress").className = "error";
}
async function refresh() {
  const list = await request("/history");
  const history = $("history");
  history.replaceChildren();
  if (!list.length) add(history, "p", "Your first report will appear here.");
  for (const item of list) {
    const button = add(history, "button", "Report " + item.id + " | " + item.title);
    add(button, "small", new Date(item.created).toLocaleString());
    button.onclick = () => {
      window.history.replaceState(null, "", "#report-" + item.id);
      loadSavedReport();
    };
  }
}
async function loadSavedReport() {
  const match = /^#report-([0-9]{1,12})$/.exec(location.hash);
  if (!match) return;
  try {
    const saved = await request("/history/" + match[1]);
    $("progress").textContent = "";
    show(saved);
  } catch (error) { alertUser(error.message); }
}
function download(data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:"application/json"}));
  const a = document.createElement("a");
  a.href = url;
  a.download = "PolicyTrace_" + data.created.replaceAll(":", "") + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const labels = {pre_consent:"Page load", accept:"After Accept", reject:"After Reject"};
function reportMode(data) {
  if (data.mode) return data.mode;
  if (data.browser_status === "POLICY_ONLY") return "policy_only";
  if (data.phases.find(p => p.phase === "pre_consent")?.status !== "OBSERVED")
    return "baseline_unavailable";
  if (!data.claims.length || data.policy_status !== "ANALYZED") return "observations_only";
  return data.claims.some(c => ["ANALYSIS_ERROR", "NOT_ASSESSED"].includes(c.status))
    ? "alignment_incomplete" : "claims_compared";
}

function claimCoverage(data) {
  const count = data.claims.length;
  if (count || data.policy_status === "ANALYZED" || data.total_claims > 0) {
    return {count, detail: count ? "" : "No extracted claims matched the selected scope."};
  }
  const reasons = {
    BLOCKED: "Access was blocked before a policy could be analyzed.",
    NOT_FOUND: "No readable policy was found.",
    NO_CLAIMS: "A policy was found, but the extractor returned no claims."
  };
  return {
    count: null,
    detail: reasons[data.policy_status] || "Policy analysis was unavailable."
  };
}

function renderOverview(top, data, assessed) {
  const mode = reportMode(data);
  const coverage = claimCoverage(data);
  const base = data.phases.find(p => p.phase === "pre_consent");
  const related = data.claims.filter(c => c.status === "OBSERVED_RELATED_COOKIE").length;
  const unknown = data.claims.filter(c => ["NOT_VERIFIABLE_WITH_CURRENT_TEST",
    "INSUFFICIENT_EVIDENCE"].includes(c.status)).length;
  const titles = {
    observations_only: "Browser observations only",
    partial_baseline: "Partial browser visit",
    baseline_unavailable: "Browser visit unavailable",
    policy_only: "Policy analysis only",
    alignment_incomplete: "Comparison incomplete",
    claims_compared: "Policy and browser comparison"
  };
  const notice = add(top, "div", null, "overview " + (data.potential_mismatches ? "attention" : mode));
  add(notice, "strong", titles[mode] || "Audit summary");
  let note;
  if (mode === "observations_only") {
    note = coverage.detail + " Browser observations are available below. No policy comparison was possible.";
  } else if (mode === "partial_baseline") {
    note = "The page responded but did not finish loading. Counts cover only the captured part of this visit. PolicyTrace skipped consent clicks and left policy claims unassessed.";
  } else if (mode === "baseline_unavailable") {
    const visit = base?.http === 403
      ? "The website refused the browser visit (HTTP 403)."
      : "No usable page load was captured.";
    note = [visit, coverage.detail, "No policy comparison was possible."].filter(Boolean).join(" ");
  } else if (mode === "policy_only") {
    note = "This address opened a policy document. Enter the website address to measure browser activity.";
  } else {
    note = assessed + " of " + data.claims.length +
      (data.claims.length === 1 ? " claim assessed. " : " claims assessed. ") +
      unknown + " inconclusive. " + data.potential_mismatches +
      (data.potential_mismatches === 1 ? " potential mismatch. " : " potential mismatches. ") +
      "Related cookies alone cannot confirm how information was used.";
  }
  add(notice, "p", note);
  const metrics = add(top, "div", null, "metrics");
  for (const [name, value] of [
    ["Claims in scope", coverage.count],
    ["With related cookies", assessed ? related : null],
    [mode === "partial_baseline" ? "Cookies observed so far" : "Cookies at load", base?.cookies?.length],
    ["Third party requests", base?.third_party]
  ]) {
    const cell = add(metrics, "div");
    add(cell, "span", name);
    add(cell, "strong", value ?? "Unavailable", value == null ? "unavailable" : "");
  }
  if (data.total_claims > data.claims.length)
    add(top, "p", (data.total_claims - data.claims.length) + " claims outside the selected scope.");
}

// Include the domain rows in a PDF even when a long list starts collapsed.
const collapsedRadar = new Set();
window.addEventListener("beforeprint", () => {
  for (const group of document.querySelectorAll("#report .radar:not([open])")) {
    collapsedRadar.add(group);
    group.open = true;
  }
});
window.addEventListener("afterprint", () => {
  for (const group of collapsedRadar) group.open = false;
  collapsedRadar.clear();
});

function renderTrackerDetails(parent, phases) {
  const measured = phases.filter(p => Array.isArray(p.tracker_details));
  if (!measured.length) {
    if (phases.some(p => p.third_party > 0))
      add(parent, "p", "This saved report has no Tracker Radar details. Restart the dashboard server after updating Python files, then run a fresh audit.");
    return;
  }
  const visits = measured.filter(p => p.tracker_details.length);
  if (!visits.length) return;
  add(parent, "h3", "Third party services");
  add(parent, "p", "Tracker Radar describes domains. Categories and fingerprinting signals do not prove what happened during this visit. Prevalence is the share of sites in the reference dataset.");
  for (const phase of visits) {
    const rows = phase.tracker_details;
    const matched = rows.filter(row => row.matched).length;
    const group = add(parent, "details", null, "radar");
    group.open = rows.length <= 8;
    add(group, "summary", (labels[phase.phase] || phase.phase) + " · " + matched + " of " + rows.length + " domains matched");
    if (!matched) add(group, "p", "No records available. Check local dataset coverage before interpreting this result.");
    const table = add(add(group, "div", null, "scroll"), "table");
    const header = add(add(table, "thead"), "tr");
    for (const title of ["Domain and owner", "Requests", "Dataset evidence"]) add(header, "th", title);
    const body = add(table, "tbody");
    for (const row of rows) {
      const tr = add(body, "tr");
      const site = add(tr, "td");
      add(site, "strong", row.domain);
      add(tr, "td", row.requests);
      const evidence = add(tr, "td");
      if (!row.matched) {
        add(evidence, "span", "No record available");
        continue;
      }
      add(site, "small", row.owner || "Owner unknown");
      if (typeof row.owner_policy === "string" && /^https:\/\//i.test(row.owner_policy)) {
        const link = add(site, "a", "Owner privacy policy");
        link.href = row.owner_policy;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }
      add(evidence, "span", (row.categories || []).join(", ") || "No category listed");
      const source = (row.sources || []).join(", ") || "Tracker Radar";
      add(evidence, "small", [source, row.matched_domain].filter(Boolean).join(" · "));
      if (Number.isFinite(row.prevalence))
        add(evidence, "small", "Dataset prevalence " + (row.prevalence * 100).toLocaleString(undefined, {maximumFractionDigits: 4}) + "%");
      if (row.fingerprinting === true) add(evidence, "small", "Fingerprinting signal in dataset");
    }
  }
}

function renderCookieDetails(parent, phases) {
  const inventory = new Map();
  for (const p of phases) {
    for (const cookie of p.cookies || []) {
      const key = JSON.stringify([cookie.name, cookie.domain]);
      let row = inventory.get(key);
      if (!row) {
        row = {cookie, visits: []};
        inventory.set(key, row);
      }
      if (!row.visits.includes(p.phase)) row.visits.push(p.phase);
      row.info ||= p.cookie_details?.find(item => item.name === cookie.name &&
        item.domain === String(cookie.domain || "").toLowerCase().replace(/^\.+/, ""));
    }
  }
  if (!inventory.size) return;
  const details = add(parent, "details", null, "inventory");
  details.open = inventory.size <= 6;
  add(details, "summary", "New cookies by visit (" + inventory.size + ")");
  const table = add(add(details, "div", null, "scroll"), "table");
  const header = add(add(table, "thead"), "tr");
  for (const col of ["Name and domain", "First observed during", "Name reference"])
    add(header, "th", col);
  const body = add(table, "tbody");
  for (const {cookie, visits, info} of inventory.values()) {
    const tr = add(body, "tr");
    const identity = add(tr, "td");
    add(identity, "code", cookie.name);
    add(identity, "small", cookie.domain);
    add(tr, "td", visits.map(v => labels[v] || v).join(", "));
    const cell = add(tr, "td");
    if (info?.reference && /^https?:\/\//.test(info.reference)) {
      const a = add(cell, "a", info.documented_as);
      a.href = info.reference;
      a.target = "_blank";
      a.rel = "noreferrer noopener";
    } else {
      cell.textContent = "Unconfirmed";
    }
  }
  add(details, "p", "Each visit starts fresh. Names suggest a category but cannot confirm actual use.");
}

function claimFilters(root, data) {
  const bar = add(root, "div", null, "claim-tools");
  const heading = add(bar, "h2", "Policy claims");
  const select = add(bar, "select");
  select.setAttribute("aria-label", "Filter claims by finding");
  add(select, "option", "All findings").value = "";
  const counts = new Map();
  for (const c of data.claims) counts.set(c.status, (counts.get(c.status) || 0) + 1);
  for (const [key, n] of counts) {
    const label = key.replaceAll("_", " ").toLowerCase();
    add(select, "option", label[0].toUpperCase() + label.slice(1) + " (" + n + ")").value = key;
  }
  const entries = [];
  function filter() {
    let n = 0;
    const visible = new Set();
    for (const {group, card, status} of entries) {
      card.hidden = !!select.value && select.value !== status;
      if (!card.hidden) { visible.add(group); n++; }
    }
    for (const {group} of entries) group.hidden = !visible.has(group);
    heading.textContent = "Policy claims (" + n + " of " + data.claims.length + ")";
  }
  select.onchange = filter;
  return entries;
}

function explanationPanel(parent, data) {
  if (data.demo || !data.report_id) return;
  const panel = add(parent, "div", null, "plain-evidence");
  const heading = add(panel, "div", null, "heading");
  add(heading, "h3", "What does this mean?");
  const button = add(heading, "button", "Explain evidence with Groq", "link");
  button.type = "button";
  const info = add(panel, "p", "Sends counts, outcomes and a general policy example when available. Site addresses, original policy text, cookie names and raw requests stay local.", "explain-info");
  const content = add(panel, "div");
  content.setAttribute("aria-live", "polite");
  function draw(result) {
    content.replaceChildren();
    button.hidden = result.generated;
    button.textContent = "Retry with Groq";
    info.hidden = result.generated;
    if (result.notice) add(content, "p", result.notice, "explain-info");
    for (const item of result.cards) {
      const row = add(content, "div", null, "plain-row");
      add(row, "strong", item.title);
      add(row, "p", item.fact, "plain-fact");
      add(row, "p", item.meaning);
      add(row, "small", item.source === "Groq" ? "AI explanation" : "Local explanation");
    }
    if (result.generated)
      add(content, "p", "Groq explains the observations in plain language. Check the original evidence below for accuracy.", "explain-credit");
  }
  if (data.explanation) draw(data.explanation);
  button.onclick = async () => {
    button.disabled = true;
    button.textContent = "Explaining…";
    try {
      const result = await request("/explain", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({report_id: data.report_id})});
      data.explanation = result;
      draw(result);
    } catch (error) {
      button.textContent = "Retry with Groq";
      info.textContent = error.message + " The original audit is unchanged.";
    } finally {
      button.disabled = false;
    }
  };
}

function show(data) {
  const root = $("report");
  root.hidden = false;
  root.replaceChildren();
  const top = add(root, "section");
  const head = add(top, "div", null, "heading");
  add(head, "h2", data.demo || data.target);
  const actions = add(head, "div", null, "report-actions");
  add(actions, "button", "Print / PDF", "link").onclick = () => window.print();
  add(actions, "button", "Export JSON", "link").onclick = () => download(data);
  add(top, "p", new Date(data.created).toLocaleString() + " · " +
    (data.demo ? "Local browser demo" : data.scope === "all" ? "All claims" : "Cookie claims"));
  const assessed = data.claims.filter(c => c.status !== "NOT_ASSESSED").length;
  renderOverview(top, data, assessed);
  explanationPanel(top, data);
  add(top, "h3", "Policy sources");
  add(top, "p", [data.policy_status, data.discovery, data.policy_error].filter(Boolean).join(" · "));
  for (const doc of data.documents) {
    const row = add(top, "div");
    link(row, doc.url);
    add(row, "small", doc.kind + (doc.claims ? " (" + doc.claims + ")" : " (no claims extracted)"));
  }
  for (const doc of data.skipped) add(top, "p", "Skipped " + doc.url + " (" + doc.reason + ")");
  if (data.phases.length) {
    add(top, "h3", "Browser evidence");
    if (data.browser_status === "BLOCKED")
      add(top, "p", "The website blocked this visit. No browser findings are available.", "error");
    if (data.browser_status === "NOT_TESTABLE" && !data.phases.some(p => p.status === "clicked"))
      add(top, "p", "No direct consent choices were recognized on page load.");
    for (const phase of data.phases) {
      if (phase.retry_reason) {
        const transport = phase.retry_transport === "HTTP/1.1" ? " with HTTP/1.1" : "";
        add(top, "p", labels[phase.phase] + " retried" + transport + " after " + phase.retry_reason + ". Only the second visit is reported.");
      }
      if (phase.status === "PARTIAL") {
        add(top, "p", "Capture stopped " + (phase.error_stage || "while the page was loading") +
          ". A zero covers only this interval. Unavailable means the measurement could not be made.");
        continue;
      }
      if (phase.status !== "browser_test_failed") continue;
      const step = phase.error_stage ? " while " + phase.error_stage : "";
      const message = phase.error === "TimeoutError"
        ? "The browser timed out" + step + ". Retry this site. Earlier reports may lack the exact stage."
        : phase.error === "PermissionError"
        ? "Access was denied" + step + ". Restart the dashboard with start_policytrace.cmd."
        : step.includes("first page response")
        ? "The browser could not load the page. " + (phase.error?.startsWith("ERR_") ? phase.error + ". " : "") + "Check whether the URL opens on this network. No activity was measured."
        : "Browser capture failed" + step + ". Check page access and Chromium installation.";
      add(top,"p",labels[phase.phase] + " | " + message,"error");
    }
    const table = add(add(top,"div",null,"scroll"),"table");
    const header = add(add(table,"thead"),"tr");
    const cols = ["Visit","Result","New cookies"];
    if (!data.demo) cols.push("Site requests", "Third party requests");
    for (const col of cols) add(header,"th",col);
    const body = add(table,"tbody");
    for (const p of data.phases) {
      const tr = add(body,"tr");
      add(tr,"td",labels[p.phase]);
      const state = {OBSERVED: "Observed", PARTIAL: "Partial visit", NOT_TESTABLE: "No recognized choice",
        clicked: "Clicked", not_run: "Not run", BLOCKED: "Blocked",
        browser_test_failed: "Visit failed", click_failed: "Click failed"};
      add(tr,"td",[state[p.status] || p.status, p.status === "PARTIAL" ? null : p.error, p.http && "HTTP " + p.http, p.button].filter(Boolean).join(" · "));
      add(tr,"td",p.cookies?.length ?? "Unavailable");
      if (!data.demo) {
        add(tr,"td",p.first_party ?? "Unavailable");
        add(tr,"td",p.third_party ?? "Unavailable");
      }
    }
    renderCookieDetails(top, data.phases);
    renderTrackerDetails(top, data.phases);
    for (const p of data.phases) {
      if (p.still_present?.length) {
        const existing = add(top,"details");
        add(existing,"summary",labels[p.phase]+" | Cookies still present ("+p.still_present.length+")");
        add(existing,"p",p.still_present.map(c=>c.name+" ("+c.domain+")").join(", "));
        add(existing,"p","These cookies existed before the click. Their values and use were not checked.");
      }
      if (p.continued_tracking_domains?.length)
        add(top,"p",labels[p.phase]+" | Tracking related requests seen both before and after the click from "+p.continued_tracking_domains.join(", "));
      if (p.tracking_domains?.length) add(top,"p",labels[p.phase]+" · Likely tracking domains include "+p.tracking_domains.join(", "));
      if (p.third_party_domains?.length) {
        const details = add(top,"details");
        add(details,"summary",labels[p.phase]+" · Third party domains");
        add(details,"p",p.third_party_domains.join(", "));
      }
      if (p.controls === "recognised_controls_still_visible") add(top,"p",labels[p.phase]+" · Consent controls remained visible.");
    }
    add(top,"p",data.demo ? "This demo only measures the named test cookie. It does not capture network requests." :
      "Action rows count new cookies and requests after each click. A click does not confirm the site saved the choice.");
  } else add(top,"p","Policy text only. No browser test was requested.");
  if (!data.claims.length && data.scope === "cookies" && data.total_claims)
    add(top,"p","Choose All claims to inspect the remaining policy statements.");
  const entries = data.claims.length ? claimFilters(root, data) : [];
  const groups = new Map();
  for (const c of data.claims) {
    const key = JSON.stringify([c.source, c.sentence]);
    if (!groups.has(key)) {
      const group = add(root, "section");
      add(group,"div","Policy wording","tag");
      add(group,"blockquote",c.sentence);
      link(group,c.source);
      groups.set(key,group);
    }
    const section = groups.get(key);
    const group = add(section, "article", null, "claim-card");
    entries.push({group: section, card: group, status: c.status});
    add(group,"h3",c.id + " · " + c.status.replaceAll("_"," "),c.status === "POTENTIAL_MISMATCH" ? "warn" : "");
    add(group,"div",c.interpretation);
    if (c.reason) add(group,"p",c.reason);
    for (const e of c.evidence) {
      add(group,"p",[e.phase || c.phase, e.name, e.domain, e.purpose].filter(Boolean).join(" · "));
      if (e.reference) link(group,e.reference);
    }
    const details = add(group,"details");
    add(details,"summary","Structured claim");
    const dl = add(details,"dl");
    for (const field of ["actor","action","polarity","data_object","condition","entity","qualifier"]) {
      add(dl,"dt",field.replace("_"," "));
      add(dl,"dd",c[field] || "Not specified");
    }
  }
  root.scrollIntoView({block:"start"});
}
$("audit").onsubmit = async event => {
  event.preventDefault();
  const button = $("run");
  button.disabled = true;
  button.textContent = "Running audit...";
  $("audit").setAttribute("aria-busy", "true");
  window.history.replaceState(null, "", location.pathname);
  $("report").hidden = true;
  $("progress").className = "pending";
  $("progress").textContent = "Reading public policies and checking browser activity. This may take a few minutes.";
  try {
    const data = {target:$("target").value.trim(), policy:$("policy").value.trim(), scope:$("scope").value};
    const result = await request("/audit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    $("progress").textContent = "";
    show(result);
    await refresh();
  } catch (error) { alertUser(error.message); }
  finally {
    button.disabled = false;
    button.textContent = "Start audit";
    $("audit").setAttribute("aria-busy", "false");
    $("progress").classList.remove("pending");
  }
};
refresh().then(loadSavedReport).catch(error => alertUser(error.message));
window.addEventListener("hashchange", loadSavedReport);
window.addEventListener("focus", () => refresh().catch(error => alertUser(error.message)));
