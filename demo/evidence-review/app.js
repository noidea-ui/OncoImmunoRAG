/* The UI and exported receipt use only deterministic catalog metadata. */
(function (root) {
  "use strict";
  const CORE_FIELDS = Object.freeze({
    condition: "Condition", setting: "Treatment setting", population: "Population",
    intervention: "Intervention", comparator: "Comparator", endpoint: "Endpoint",
  });
  const REPORT_FIELDS = Object.freeze({version: "Report version", cutoff: "Analysis cutoff"});
  const FIELDS = Object.freeze({...CORE_FIELDS, ...REPORT_FIELDS});
  const UNKNOWN = "Not verified";
  const own = (o, k) => Object.hasOwn(o, k);
  const text = (value) => typeof value === "string" ? value.trim() : "";
  const norm = (value) => text(value).normalize("NFKC").toLowerCase();
  const validNct = (value) => typeof value === "string" && /^NCT[0-9]{8}$/.test(value);
  // Only bibliographic destinations independently identified for this dataset.
  // Never synthesize a fragment from a manuscript's figure number or panel letter.
  const PAPERS = Object.freeze({
    "ev302-esmo-open-2025": ["NCT04223856", "10.1016/j.esmoop.2025.105544", "https://www.sciencedirect.com/science/article/pii/S2059702925014139"],
    "cm274-jco-expanded": ["NCT02632409", "10.1200/JCO.24.00340", "https://ascopubs.org/doi/10.1200/JCO.24.00340"],
    "cm274-ann-oncol-update": ["NCT02632409", "10.1016/j.annonc.2025.09.139", "https://www.sciencedirect.com/science/article/pii/S0923753425049300"],
  });
  const LOCATIONS = Object.freeze({
    "ev302-f3a": ["ev302-esmo-open-2025","Figure 3A","With liver metastases","Progression-free survival (BICR)"],
    "ev302-f3b": ["ev302-esmo-open-2025","Figure 3B","With liver metastases","Overall survival"],
    "ev302-f3c": ["ev302-esmo-open-2025","Figure 3C","Without liver metastases","Progression-free survival (BICR)"],
    "ev302-f3d": ["ev302-esmo-open-2025","Figure 3D","Without liver metastases","Overall survival"],
    "cm274-jco-1b": ["cm274-jco-expanded","Figure 1B","Intention-to-treat","Overall survival (interim)"],
    "cm274-jco-2b": ["cm274-jco-expanded","Figure 2B","Tumor PD-L1 ≥1%","Overall survival (interim)"],
    "cm274-ann-2a-itt": ["cm274-ann-oncol-update","Figure 2A · ITT","Intention-to-treat","Overall survival (interim)"],
    "cm274-ann-2a-pdl1": ["cm274-ann-oncol-update","Figure 2A · PD-L1 ≥1%","Tumor PD-L1 ≥1%","Overall survival (interim)"],
  });
  function navigation(row) {
    if (!row || !own(PAPERS, row.id) || !own(LOCATIONS, row.key)) return null;
    const [nct, doi, article] = PAPERS[row.id];
    const [report, locator, population, endpoint] = LOCATIONS[row.key];
    if (row.id !== report || row.nct !== nct || row.doi !== doi || row.url !== article ||
        row.locator !== locator || row.population !== population || row.endpoint !== endpoint) return null;
    const figure = /^(Figure [0-9]+)/.exec(locator)[1];
    return {href:article, destination:"article", figure, locator, nativeFigureVerified:false,
      label:"Open article", hint:"Article-level link. Find " + figure + " in the paper, then check " +
        locator + " (" + population + "; " + endpoint + "). No verified direct figure or panel link."};
  }
  function sourceURL(row) { return navigation(row)?.href ?? null; }

  function options(rows) {
    return Object.fromEntries(Object.keys(FIELDS).map(
      key => [key, [...new Set(rows.map(r => text(r[key])).filter(Boolean))].sort()]));
  }

  function review(catalog, mode, rawScope = {}, keyword = "") {
    if (!["public", "synthetic"].includes(mode) || !own(catalog, mode)) throw Error("Unknown catalog mode");
    const rows = catalog[mode];
    const valid = options(rows);
    const filters = {};
    let invalid = false;
    for (const key of Object.keys(rawScope)) {
      if (!own(FIELDS, key)) { invalid = true; continue; }
      const entered = text(rawScope[key]);
      if (!entered) continue;
      if (!valid[key].includes(entered)) { invalid = true; continue; }
      filters[key] = entered;
    }
    const query = norm(keyword).slice(0, 80);
    let unknownExcluded = 0;
    let mismatchedExcluded = 0;
    const matches = [];
    if (!invalid) {
      for (const row of rows) {
        const haystack = norm([row.title, row.alias, row.nct, row.locator].filter(Boolean).join(" "));
        if (query && !haystack.includes(query)) continue;
        const checks = Object.entries(filters).map(([field, value]) => ({
          field, status: !text(row[field]) ? "unresolved" : row[field] === value ? "match" : "mismatch",
        }));
        if (checks.some(c => c.status === "mismatch")) { mismatchedExcluded++; continue; }
        if (checks.some(c => c.status === "unresolved")) { unknownExcluded++; continue; }
        matches.push({row, checks});
      }
    }
    const families = new Map(), unbound = [];
    for (const item of matches) {
      const key = item.row.nct;
      if (!validNct(key)) { unbound.push(item); continue; }
      if (!families.has(key)) families.set(key, []);
      families.get(key).push(item);
    }
    const docs = items => new Set(items.map(x => x.row.id)).size;
    return {
      mode, filters, keywordApplied: Boolean(query), invalid, unknownExcluded, mismatchedExcluded,
      reports: docs(matches), locations: matches.length,
      groups: [...families].map(([nct, entries]) => ({nct, entries, reports: docs(entries),
        aliases: [...new Set(entries.map(i => i.row.alias).filter(Boolean))]})),
      unbound, unboundReports: docs(unbound),
    };
  }

  function contrast(left, right) {
    const relation = !validNct(left?.nct) || !validNct(right?.nct) ? "unresolved"
      : left.nct === right.nct ? "same explicit NCT" : "different explicit NCTs";
    const keys = ["alias", "version", "cutoff", ...Object.keys(CORE_FIELDS), "locator"];
    const details = right ? keys.map(field => ({
      field, left: text(left?.[field]) || null, right: text(right[field]) || null,
      status: !text(left?.[field]) || !text(right[field]) ? "unresolved"
        : left[field] === right[field] ? "same" : "different",
    })) : [];
    return {relation, details};
  }

  function makeReceipt(catalog, reviewState) {
    const approvedFilters = options(catalog[reviewState.mode]);
    const filters = Object.fromEntries(Object.entries(reviewState.filters).filter(
      ([k, v]) => own(approvedFilters, k) && approvedFilters[k].includes(v)));
    const allowed = new Map(catalog[reviewState.mode].map(x => [x.key, x]));
    function record(item) {
      const row = allowed.get(item.row.key);
      return {location_id: row.key, report_id: row.id, nct: validNct(row.nct) ? row.nct : null,
        version: row.version, analysis_cutoff: row.cutoff, population: row.population, comparator: row.comparator,
        endpoint: row.endpoint, source_location: row.locator, identity_status: row.identity,
        doi: sourceURL(row) ? row.doi : null,
        destination_level: navigation(row)?.destination ?? null, native_figure_link_verified: false,
        scope_match: Object.keys(filters).map(k => ({field: k, status: row[k] === filters[k] ? "match" : "unresolved"})),
      };
    }
    const project = items => items.filter(i => allowed.has(i.row.key)).map(record);
    return {
      schema: "evidence-review-receipt-v1", catalog: catalog.id, mode: reviewState.mode,
      intended_use: "Prototype discovery receipt, not adjudicated evidence or medical advice.",
      filters, literal_search_used: reviewState.keywordApplied, literal_search_included: false,
      unknown_scope_excluded: reviewState.unknownExcluded, mismatch_excluded: reviewState.mismatchedExcluded,
      reports: reviewState.reports, locations: reviewState.locations, registry_families: reviewState.groups.length,
      families: reviewState.groups.map(g => ({nct: g.nct, reports: g.reports, locations: project(g.entries)})),
      unbound_locations: project(reviewState.unbound),
    };
  }

  function mount(doc, catalog) {
    const byId = id => doc.getElementById(id);
    const el = (tag, value, className) => {
      const node = doc.createElement(tag);
      if (value !== undefined) node.textContent = value;
      if (className) node.className = className;
      return node;
    };
    const modeNote = byId("mode-note"), form = byId("filters"), fields = byId("scope-fields");
    const input = byId("keyword"), rootResults = byId("families");
    const comparison = byId("comparison"), activeCompare = byId("compare-content");
    const selected = new Map();
    const metaLabels = {alias: "Report alias", version: "Report version", cutoff: "Analysis cutoff", locator: "Source location"};
    let mode = "synthetic", current;
    byId("export").setAttribute("aria-describedby", "receipt-note");

    function populate() {
      fields.replaceChildren();
      const reportFields = byId("report-scope-fields");
      reportFields.replaceChildren();
      for (const [k, list] of Object.entries(options(catalog[mode]))) {
        const label = el("label", FIELDS[k]); label.htmlFor = "scope-" + k;
        const select = el("select"); select.id = label.htmlFor; select.name = k;
        const empty = el("option", "Any"); empty.value = ""; select.appendChild(empty);
        for (const value of list) {
          const option = el("option", value); option.value = value; select.appendChild(option);
        }
        if (own(REPORT_FIELDS, k)) {
          select.setAttribute("aria-describedby", "report-scope-help");
          reportFields.append(label, select);
        } else fields.append(label, select);
      }
    }

    function source(container, row) {
      const target = navigation(row);
      if (target && mode === "public") {
        const link = el("a", target.label + " ↗", "source-link");
        link.href = target.href; link.target = "_blank"; link.rel = "noopener noreferrer";
        link.setAttribute("aria-label", "Open article in a new tab, not a figure link: " + row.title);
        container.append(link, el("p", target.hint, "muted"));
      } else {
        container.append(el("p", mode === "synthetic" ? "Synthetic entry. No publisher source." : "Publisher location not verified.", "muted"));
      }
    }

    function pairs(container, rows) {
      const dl = el("dl", undefined, "pairs");
      for (const [k, v] of rows) dl.append(el("dt", k), el("dd", v || UNKNOWN));
      container.append(dl);
    }

    function renderCompare() {
      comparison.hidden = selected.size === 0;
      activeCompare.replaceChildren();
      const [a, b] = selected.values();
      if (!a) return;
      if (!b) {
        activeCompare.append(el("p", "One source location selected. Select a second to compare."));
        return;
      }
      const diff = contrast(a, b);
      const note = diff.relation === "same explicit NCT"
        ? "Same registered trial. Two source locations do not constitute independent trials."
        : diff.relation === "different explicit NCTs"
          ? "Different registered trials. Similar display names do not establish a match."
          : "Trial identity unresolved. Do not combine these entries.";
      activeCompare.append(el("p", note));
      const differences = diff.details.filter(x => x.status === "different").map(x => metaLabels[x.field] || FIELDS[x.field]);
      const unresolved = diff.details.filter(x => x.status === "unresolved").map(x => metaLabels[x.field] || FIELDS[x.field]);
      activeCompare.append(el("p", (differences.length ? "Differences: " + differences.join(", ") + ". " : "")
        + (unresolved.length ? "Unverified: " + unresolved.join(", ") + "." : ""), "muted"));
      const grid = el("div", undefined, "comparison-grid");
      for (const row of [a, b]) {
        const tile = el("div", undefined, "compare-report");
        tile.append(el("h4", row.title));
        pairs(tile, [["Registry", row.nct], ...diff.details.map(item => [
          metaLabels[item.field] || FIELDS[item.field], row[item.field],
        ])]);
        source(tile, row); grid.append(tile);
      }
      activeCompare.append(grid);
    }

    function syncCompareBoxes() {
      for (const box of rootResults.querySelectorAll("input[type=checkbox]")) {
        box.checked = selected.has(box.value);
        box.disabled = selected.size >= 2 && !box.checked;
      }
    }

    function card({row, checks}) {
      const entry = el("article", undefined, "card");
      entry.dataset.location = row.key;
      const head = el("div", undefined, "card-head");
      const title = el("h4", row.title);
      const label = el("label", undefined, "select-report");
      const box = el("input"); box.type = "checkbox"; box.value = row.key;
      box.setAttribute("aria-label", "Compare " + row.title + " at " + (row.locator || "unverified location"));
      label.append(box, doc.createTextNode(" Compare")); head.append(title, label);
      box.addEventListener("change", () => {
        if (box.checked && selected.size < 2) selected.set(row.key, row);
        else selected.delete(row.key);
        syncCompareBoxes(); renderCompare();
      });
      const loc = row.locator || "Source location unverified";
      entry.append(head, el("p", row.version + " · " + loc, "muted"),
        el("p", (row.population || "Population unverified") + " · " + (row.endpoint || "Endpoint unverified")));
      entry.append(el("p", checks.length ? "Matches " + checks.length + " selected scope field(s)."
        : "Listed without a structured scope match.", "muted"));
      const expandable = el("details");
      expandable.append(el("summary", "Review source details"));
      pairs(expandable, [["Reported alias", row.alias], ["Registration", row.nct], ["Identity", row.identity],
        ["Report version", row.version], ["Analysis cutoff", row.cutoff],
        ...Object.entries(CORE_FIELDS).map(([key, title]) => [title, row[key]]),
        ["Source location", row.locator], ["DOI", row.doi]]);
      entry.append(expandable); source(entry, row);
      return entry;
    }

    function group(title, description, aliasNote, entries, unresolved) {
      const pane = el("section", undefined, "group");
      const head = el("div", undefined, "group-head");
      head.append(el("h3", title), el("span", description, unresolved ? "badge unknown" : "badge"));
      pane.append(head);
      if (aliasNote) pane.append(el("p", aliasNote, "muted"));
      for (const row of entries) pane.append(card(row));
      return pane;
    }

    function run() {
      selected.clear(); renderCompare();
      const scope = Object.fromEntries(Object.keys(FIELDS).map(k => [k, byId("scope-" + k).value]));
      current = review(catalog, mode, scope, input.value);
      const n = Object.keys(REPORT_FIELDS).filter(key => own(current.filters, key)).length;
      const badge = byId("report-scope-count");
      badge.hidden = n === 0;
      badge.textContent = n ? n + " active" : "";
      byId("result-count").textContent = current.reports + " report(s) · " + current.locations
        + " catalog entry/entries · " + current.groups.length + " explicit registry family group(s)"
        + (current.unboundReports ? " · " + current.unboundReports + " unbound report(s)" : "");
      const filtered = Object.entries(current.filters).map(([k, v]) => FIELDS[k] + ": " + v);
      if (current.keywordApplied) filtered.push("Literal search applied (text not retained in receipt)");
      byId("active-scope").textContent = filtered.length ? filtered.join(" · ") : "No filters selected";
      byId("unresolved").replaceChildren();
      if (current.unknownExcluded) byId("unresolved").append(el("p", current.unknownExcluded
        + " catalog entry/entries were excluded because at least one requested field was unverified."));
      if (current.mismatchedExcluded) byId("unresolved").append(el("p", current.mismatchedExcluded
        + " catalog entry/entries are outside the selected scope. A scope mismatch is not contradictory evidence."));
      rootResults.replaceChildren();
      for (const item of current.groups) {
        rootResults.append(group(item.nct, item.reports + " report(s) in one trial family",
          item.aliases.length > 1 ? "Different report aliases: " + item.aliases.join(" / ") + "." : (item.aliases[0] || ""),
          item.entries, false));
      }
      if (current.unbound.length) rootResults.append(group("Unbound records", "Registry not verified",
        "Unbound records are not assigned to a trial family or counted as independent trials.", current.unbound, true));
      if (!current.locations) {
        const empty = el("div", undefined, "empty");
        empty.append(el("h3", "No catalog entries match your scope"),
          el("p", "Try removing one filter. An empty result does not mean relevant research is unavailable."));
        rootResults.append(empty);
      }
      syncCompareBoxes();
    }

    function setMode(value) {
      mode = value; input.value = "";
      byId("report-scope").open = false;
      modeNote.textContent = mode === "public"
        ? "Publisher bibliography and figure locations only; no clinical adjudication."
        : "Fictional data for exploring trial grouping, comparisons, and unknown fields.";
      populate(); run();
    }
    for (const radio of doc.querySelectorAll("input[name=mode]")) {
      radio.addEventListener("change", () => { if (radio.checked) setMode(radio.value); });
    }
    form.addEventListener("submit", e => { e.preventDefault(); run(); });
    byId("reset").addEventListener("click", () => { input.value = ""; populate(); run(); });
    byId("clear-compare").addEventListener("click", () => {
      selected.clear(); syncCompareBoxes(); renderCompare();
      rootResults.querySelector("input[type=checkbox]")?.focus();
    });
    byId("export").addEventListener("click", () => {
      const receipt = makeReceipt(catalog, current);
      const url = URL.createObjectURL(new Blob([JSON.stringify(receipt, null, 2) + "\n"], {type: "application/json"}));
      const link = el("a"); link.href = url; link.download = "evidence-review-receipt.json";
      doc.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    setMode(mode);
  }

  const api = {FIELDS, options, review, contrast, makeReceipt, sourceURL, navigation};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else if (root.document && root.EvidenceCatalog) mount(root.document, root.EvidenceCatalog);
})(globalThis);
