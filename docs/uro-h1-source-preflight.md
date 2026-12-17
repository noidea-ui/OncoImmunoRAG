# URO-H1 public source metadata preflight

This branch is a one-off infrastructure check, not a held-out score or a clinical
result. It uses only approved source identifiers, without reading reference
answers. It checks PubMed identifiers and version-specific PMC metadata; it never
retrieves any article XML, abstract, PDF, image, or body. The AWS ListObjectsV2
protocol itself uses an XML envelope containing prefix names, not article XML.

- One Europe PMC official MED search for the four exact PMIDs, JSON
  `resultType=lite` and pageSize=4. Exact unique records, source, DOI and complete
  dates are required; status is independently assessed only where the provider
  metadata signals it. Lack of a retraction signal in lite does **not** establish
  that an article has not been retracted.
- One anonymous complete AWS PMC list per allowed PMCID, with the exact accession
  followed by a period and delimiter `/`. Empty, paginated, invalid or ambiguous
  listings produce an unchecked status, not proof the article is absent. Only
  a single established numeric version enables its exact JSON metadata GET.
- Version JSON must match the requested PMCID/version and the validated Europe
  PMC PMID/DOI. Verified/eligible status also needs the independent PMCID cross-check
  and known version-level retraction, open access and manuscript flags. TDM,
  restrictive CC licenses, unknown licenses and retraction signals are separate
  statuses. Version-level manuscript status does not establish an NIHMS accession;
  the latter is only checked if the provider includes it. Candidate flags do not
  automatically approve any full-text download, indexing or redistribution.
- No redirects, retries, pagination, credentials, proxy fallback, or alternate
  endpoints. The one live step is only enabled on its initial push from a known
  parent, after non-root offline synthetic tests. The program attempts at most
  five metadata requests and emits sanitized identifiers, dates and status
  fields only. An upstream block is a valid preflight outcome, not a failed
  benchmark. No live payloads or gold are written to files/artifacts.

Public documentation: [Europe PMC REST lite](https://dev.europepmc.org/RestfulWebService),
[PMC official AWS access and version definitions](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/),
[NIH/NLM PMC Cloud schema and terms](https://pmc-oa-opendata.s3.amazonaws.com/README.txt).
Acknowledge NLM as the provider of PMC Cloud data; no affiliation or endorsement
is implied. If an exact identity, license, or version cannot be established
within this budget, keep that source unchecked pending a separately approved
check rather than switching routes.
