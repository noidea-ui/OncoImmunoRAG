"""NCBI PubMed E-utilities client for OncoImmunoRAG.

Provides two thin wrappers over the public Entrez API:
    * ``search_pubmed(query, max_results=10, ...)`` → list[PubMedHit]
    * ``fetch_details(pmid, ...)`` → PubMedDetail (incl. abstract)

No API key required for low-volume use (<3 req/sec) but we always pass
``tool`` and ``email`` per NCBI's etiquette policy. The client uses
``requests`` directly; search/summary use JSON, and article details use
the documented PubMed EFetch XML format.

Example:
    >>> hits = search_pubmed("pembrolizumab bladder cancer", max_results=5)
    >>> for h in hits:
    ...     print(h.pmid, h.year, h.title[:80])
    >>> d = fetch_details(hits[0].pmid)
    >>> print(d.abstract[:200])
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from xml.etree import ElementTree

import requests

_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_TOOL = "OncoImmunoRAG"
_EMAIL = "research@oncoimmunorag.local"  # per their etiquette policy


@dataclass
class PubMedHit:
    """Lightweight record returned by ``esearch`` (title/author/year may be
    populated by the convenience fetch in :func:`search_pubmed`)."""

    pmid: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str = ""
    year: str = ""
    abstract: str = ""

    def short_label(self) -> str:
        first_author = self.authors[0].split()[0] if self.authors else "?"
        return f"{first_author} {self.year} ({self.journal})"


@dataclass
class PubMedDetail:
    """Full record returned by ``efetch``."""

    pmid: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str = ""
    year: str = ""
    abstract: str = ""
    mesh_terms: list[str] = field(default_factory=list)
    publication_types: list[str] = field(default_factory=list)
    doi: str = ""


# ----------------------------------------------------------------------
# Internal helpers
# ----------------------------------------------------------------------
def _get(url: str, params: dict[str, Any], timeout: int = 30) -> dict:
    """GET helper; raises RuntimeError on transport / parse failure."""
    try:
        resp = requests.get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError("PubMed request failed") from exc
    if resp.status_code != 200:
        raise RuntimeError(f"PubMed HTTP {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise RuntimeError("PubMed returned a non-JSON response") from exc


def _esearch(query: str, retmax: int, mindate: str, maxdate: str) -> list[str]:
    """Hit ``esearch.fcgi`` and return a list of PMIDs."""
    params = {
        "db": "pubmed",
        "term": query,
        "retmax": str(retmax),
        "retmode": "json",
        "sort": "relevance",
        "mindate": mindate,
        "maxdate": maxdate,
        "datetype": "pdat",
        "tool": _TOOL,
        "email": _EMAIL,
    }
    payload = _get(f"{_BASE}/esearch.fcgi", params)
    idlist = ((payload or {}).get("esearchresult") or {}).get("idlist") or []
    return [str(x) for x in idlist]


def _esummary(pmids: list[str]) -> list[dict]:
    """Hit ``esummary.fcgi`` for human-readable fields.
    Note: ``esummary`` is preferred over ``efetch`` for header metadata because
    it returns well-structured JSON and parses ``pubdate`` cleanly."""
    if not pmids:
        return []
    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "json",
        "tool": _TOOL,
        "email": _EMAIL,
    }
    payload = _get(f"{_BASE}/esummary.fcgi", params)
    result = (payload or {}).get("result") or {}
    # The ``result`` dict mixes uids as keys with summary objects; skip the
    # special 'uids' list entry.
    out: list[dict] = []
    for pmid in pmids:
        rec = result.get(pmid)
        # Keep one slot per PMID; a partial upstream response must not
        # shift the next paper's metadata into the wrong result.
        out.append(rec if isinstance(rec, dict) else {})
    return out


def _efetch(pmid: str) -> PubMedDetail:
    """Read one explicitly identified article via the documented XML API."""
    params = {"db": "pubmed", "id": pmid, "retmode": "xml", "tool": _TOOL, "email": _EMAIL}
    try:
        response = requests.get(f"{_BASE}/efetch.fcgi", params=params, timeout=30)
    except requests.RequestException as exc:
        raise RuntimeError("PubMed EFetch transport failed") from exc
    if response.status_code != 200:
        raise RuntimeError(f"PubMed EFetch HTTP {response.status_code}")
    return _parse_efetch_xml(response.content, pmid)


def _publication_year(*fields: object) -> str:
    for value in fields:
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            match = re.search(r"(?<!\d)[12]\d{3}(?!\d)", str(value))
            if match:
                return match.group()
    return ""


def _parse_efetch_xml(payload: bytes, pmid: str) -> PubMedDetail:
    """Parse only the matching PubMed record, preserving inline abstract markup."""
    if len(payload) > 8_000_000:
        raise RuntimeError("PubMed EFetch response exceeds the size limit")
    try:
        xml = payload.decode("utf-8-sig")
        if re.search(r"<!ENTITY|<!DOCTYPE[^>]*\[", xml, flags=re.IGNORECASE):
            raise RuntimeError("PubMed XML contains unsupported entity declarations")
        root = ElementTree.fromstring(xml)
    except (UnicodeError, ElementTree.ParseError) as exc:
        raise RuntimeError("PubMed EFetch returned invalid XML") from exc

    for citation in root.findall(".//MedlineCitation"):
        if (citation.findtext("PMID") or "").strip() != pmid:
            continue
        article = citation.find("Article")
        if article is None:
            break
        detail = PubMedDetail(pmid=pmid)

        def text(element):
            return "".join(element.itertext()).strip() if element is not None else ""

        detail.title = text(article.find("ArticleTitle"))
        detail.journal = text(article.find("Journal/Title"))
        detail.year = _publication_year(
            article.findtext("Journal/JournalIssue/PubDate/Year"),
            article.findtext("Journal/JournalIssue/PubDate/MedlineDate"),
        )
        parts = []
        for node in article.findall("Abstract/AbstractText"):
            value = text(node)
            if value:
                label = node.get("Label")
                parts.append(f"{label}: {value}" if label else value)
        detail.abstract = "\n\n".join(parts)
        for author in article.findall("AuthorList/Author"):
            name = text(author.find("CollectiveName")) or " ".join(
                x for x in (text(author.find("LastName")), text(author.find("Initials"))) if x
            )
            if name:
                detail.authors.append(name)
        detail.mesh_terms = [
            value
            for node in citation.findall("MeshHeadingList/MeshHeading/DescriptorName")
            if (value := text(node))
        ]
        detail.publication_types = [
            value
            for node in article.findall("PublicationTypeList/PublicationType")
            if (value := text(node))
        ]
        for node in article.findall("ELocationID"):
            if node.get("EIdType") == "doi" and (value := text(node)):
                detail.doi = value
                break
        return detail
    raise RuntimeError("PubMed EFetch did not include an article matching the requested PMID")


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------
def search_pubmed(
    query: str,
    *,
    max_results: int = 10,
    mindate: str = "2021/01/01",
    maxdate: str | None = None,
    field_filter: str | None = "Title/Abstract",
    lang: str = "eng",
    fetch_summaries: bool = True,
) -> list[PubMedHit]:
    """Run ``esearch`` + (optionally) ``esummary`` and return a list of hits.

    Args:
        query: Free-text PubMed query, e.g. "pembrolizumab BCG unresponsive".
        max_results: Max PMIDs to return (capped at NCBI's per-request limit).
        mindate: Earliest date (``YYYY/MM/DD``); default ``2021/01/01``.
        maxdate: Latest date; defaults to today.
        field_filter: When set (default ``Title/Abstract``), restricts the
            term-matching to those fields via ``[Title/Abstract]`` tag.
        lang: Restrict language; default ``eng``.
        fetch_summaries: When True (default), also run ``esummary`` to
            populate title/authors/year/journal in each hit.

    Raises:
        RuntimeError: on transport / parse failure (surfaced to UI as
            "PubMed 服务异常，请稍后重试").
    """
    if not query or not query.strip():
        raise ValueError("query must be a non-empty string")

    term = query.strip()
    if field_filter:
        # ``[Title/Abstract]`` is a PubMed tag restricting the search fields.
        term = f"({term})[{field_filter}]"
    if lang:
        term = f"{term} AND ({lang}[Language])"

    pmids = _esearch(
        term,
        retmax=max_results,
        mindate=mindate,
        maxdate=date.today().strftime("%Y/%m/%d") if maxdate is None else maxdate,
    )
    if not pmids:
        return []
    hits = [PubMedHit(pmid=p) for p in pmids]
    if fetch_summaries:
        # NCBI requests polite use: ≤3 req/sec without API key. We have at
        # most ~2 calls per ``search_pubmed`` invocation (esearch + esummary),
        # so a single 0.4-second sleep is sufficient.
        time.sleep(0.4)
        try:
            summaries = _esummary(pmids)
        except RuntimeError:
            return hits
        for hit, summary in zip(hits, summaries, strict=False):
            hit.title = (summary.get("title") or "").strip()
            hit.journal = (summary.get("source") or summary.get("fulljournalname") or "").strip()
            # ``pubdate`` is often "2024 Jan" or "2024"
            hit.year = _publication_year(summary.get("pubdate"), summary.get("epubdate"))
            hit.authors = [
                a.get("name", "") for a in (summary.get("authors") or []) if a.get("name")
            ]
    return hits


def fetch_details(
    pmid: str,
    *,
    sleep_seconds: float = 0.4,
) -> PubMedDetail:
    """Run ``efetch`` for a single PMID and return a :class:`PubMedDetail`.

    The detail record includes the abstract text — that's what the GRADE
    evaluator needs. When the abstract is empty (proceedings, in-revision
    records, etc.), :attr:`PubMedDetail.abstract` is ``""`` and the UI
    should warn the user to upload the full PDF instead.
    """
    if not pmid or not str(pmid).strip():
        raise ValueError("pmid must be a non-empty string")
    pmid = str(pmid).strip()
    if sleep_seconds > 0:
        time.sleep(sleep_seconds)
    return _efetch(pmid)


__all__ = [
    "PubMedHit",
    "PubMedDetail",
    "search_pubmed",
    "fetch_details",
]
