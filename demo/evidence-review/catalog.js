/* Deliberately small, hand-curated metadata. No patient data, excerpts, or result values. */
(function (root) {
  "use strict";
  const ev = {
    id: "ev302-esmo-open-2025", nct: "NCT04223856", alias: "EV-302",
    title: "Exploratory subgroup analyses of EV-302",
    version: "ESMO Open, August 2025", cutoff: "2023-08-08",
    condition: "Locally advanced or metastatic urothelial cancer",
    setting: "First-line", intervention: "Enfortumab vedotin plus pembrolizumab",
    comparator: "Platinum-based chemotherapy",
    url: "https://www.sciencedirect.com/science/article/pii/S2059702925014139",
    doi: "10.1016/j.esmoop.2025.105544", identity: "explicit NCT in report metadata",
  };
  const cm = {
    nct: "NCT02632409", alias: "CheckMate 274",
    condition: "High-risk muscle-invasive urothelial carcinoma",
    setting: "Post-surgery adjuvant", intervention: "Nivolumab", comparator: "Placebo",
    identity: "explicit NCT in report metadata", cutoff: null,
  };
  const jco = {
    ...cm, id: "cm274-jco-expanded",
    title: "Adjuvant Nivolumab in High-Risk Muscle-Invasive Urothelial Carcinoma: Expanded Efficacy From CheckMate 274",
    version: "JCO, online October 2024 (2025 issue)",
    url: "https://ascopubs.org/doi/10.1200/JCO.24.00340", doi: "10.1200/JCO.24.00340",
  };
  const ann = {
    ...cm, id: "cm274-ann-oncol-update",
    title: "Adjuvant nivolumab versus placebo for high-risk muscle-invasive urothelial carcinoma: 5-year efficacy and ctDNA results from CheckMate 274",
    version: "Annals of Oncology, 2026 issue (5-year minimum follow-up; not a 5-year landmark)",
    url: "https://www.sciencedirect.com/science/article/pii/S0923753425049300",
    doi: "10.1016/j.annonc.2025.09.139",
  };
  const fictional = {
    condition: "Example condition", setting: "First-line", intervention: "Example treatment A",
    comparator: "Example comparator B", population: "Intention-to-treat",
    endpoint: "Overall survival", identity: "synthetic registry ID (not a real trial)", url: null, doi: null,
  };
  const catalog = {
    id: "oe-workbench-catalog-1",
    public: [
      {...ev, key: "ev302-f3b", population: "With liver metastases", endpoint: "Overall survival", locator: "Figure 3B"},
      {...ev, key: "ev302-f3d", population: "Without liver metastases", endpoint: "Overall survival", locator: "Figure 3D"},
      {...ev, key: "ev302-f3a", population: "With liver metastases", endpoint: "Progression-free survival (BICR)", locator: "Figure 3A"},
      {...ev, key: "ev302-f3c", population: "Without liver metastases", endpoint: "Progression-free survival (BICR)", locator: "Figure 3C"},
      {...jco, key: "cm274-jco-1b", population: "Intention-to-treat", endpoint: "Overall survival (interim)", locator: "Figure 1B"},
      {...jco, key: "cm274-jco-2b", population: "Tumor PD-L1 ≥1%", endpoint: "Overall survival (interim)", locator: "Figure 2B"},
      {...ann, key: "cm274-ann-2a-itt", population: "Intention-to-treat", endpoint: "Overall survival (interim)", locator: "Figure 2A · ITT"},
      {...ann, key: "cm274-ann-2a-pdl1", population: "Tumor PD-L1 ≥1%", endpoint: "Overall survival (interim)", locator: "Figure 2A · PD-L1 ≥1%"},
    ],
    synthetic: [
      {...fictional, key: "demo-a1-overall", id: "demo-a1", nct: "NCT00000001", alias: "DEMO-A",
        title: "DEMO-A · Primary report", version: "Synthetic primary report", cutoff: "2025-01-15", locator: "Synthetic table 2"},
      {...fictional, key: "demo-a2-overall", id: "demo-a2", nct: "NCT00000001", alias: "Example Study A",
        title: "Example Study A · Follow-up report", version: "Synthetic follow-up report", cutoff: "2025-08-20", locator: "Synthetic table 4"},
      {...fictional, key: "demo-a2-marker", id: "demo-a2", nct: "NCT00000001", alias: "Example Study A",
        title: "Example Study A · Follow-up report", version: "Synthetic follow-up report", cutoff: "2025-08-20",
        population: "Marker-positive subgroup", endpoint: "Progression-free survival", locator: "Synthetic figure 2B"},
      {...fictional, key: "demo-b1-overall", id: "demo-b1", nct: "NCT00000002", alias: "DEMO-A",
        title: "DEMO-A · Separate trial using the same display name", version: "Synthetic primary report", cutoff: "2025-04-01",
        comparator: "Example comparator C", locator: "Synthetic figure 1"},
      {...fictional, key: "demo-unsourced", id: "demo-u1", nct: null, alias: "DEMO-A",
        title: "DEMO-A · Registry and anchor not established", version: "Synthetic unbound report", cutoff: null,
        identity: "Unresolved (no explicit registry ID)", comparator: null, population: null, locator: null},
    ],
  };
  for (const mode of ["public", "synthetic"]) {
    for (const row of catalog[mode]) Object.freeze(row);
    Object.freeze(catalog[mode]);
  }
  Object.freeze(catalog);
  if (typeof module !== "undefined" && module.exports) module.exports = catalog;
  else root.EvidenceCatalog = catalog;
})(globalThis);
