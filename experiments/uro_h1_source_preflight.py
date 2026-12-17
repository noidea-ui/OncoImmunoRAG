"""URO-H1 metadata-only preflight. Run with --live once via guarded CI."""
import argparse
import datetime
import http.client
import json
import re
import ssl
import urllib.parse
import xml.etree.ElementTree as ET


PMIDS = ("27733243", "28131785", "30910346", "38839505")
PMCIDS = ("PMC6879315", "PMC8166422")
EU = "www.ebi.ac.uk"
PMC = "pmc-oa-opendata.s3.amazonaws.com"
S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
QUERY = "SRC:MED AND (" + " OR ".join("EXT_ID:" + i for i in PMIDS) + ")"
EU_PATH = "/europepmc/webservices/rest/search?" + urllib.parse.urlencode(
    {"query": QUERY, "format": "json", "resultType": "lite", "pageSize": 4}
)
LIMIT = 64 * 1024
LICENSES = frozenset({
    "CC0", "CC BY", "CC BY-SA", "CC BY-NC", "CC BY-ND", "CC BY-NC-SA",
    "CC BY-NC-ND", "TDM",
})
DOI_RE = re.compile(r"10\.[0-9]{4,9}/[a-z0-9._;()/:+-]{1,140}", re.I | re.ASCII)


class Rejected(Exception):
    """Fixed status only; never include provider response text."""


def pmc_list_path(pmcid):
    if pmcid not in PMCIDS:
        raise Rejected("unchecked_unapproved_id")
    return "/?" + urllib.parse.urlencode(
        {"list-type": "2", "prefix": f"{pmcid}.", "delimiter": "/", "max-keys": 5}
    )


def pmc_json_path(pmcid, version):
    if pmcid not in PMCIDS or type(version) is not int or not 1 <= version <= 99999:
        raise Rejected("unchecked_unapproved_version")
    return f"/metadata/{pmcid}.{version}.json"


def strict_json(data):
    def pairs(xs):
        result = {}
        for key, value in xs:
            if key in result:
                raise Rejected("unchecked_duplicate_field")
            result[key] = value
        return result

    try:
        return json.loads(data, object_pairs_hook=pairs)
    except (ValueError, RecursionError):
        raise Rejected("unchecked_json_schema") from None


def doi(value):
    return value.lower() if isinstance(value, str) and DOI_RE.fullmatch(value) else None


def approved_id(value, pattern):
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else None


def checked_date(value):
    if not approved_id(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}"):
        return None
    try:
        return datetime.date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def europe_rows(data):
    raw = strict_json(data)
    if not isinstance(raw, dict):
        raise Rejected("unchecked_europe_schema")
    group = raw.get("resultList")
    rows = group.get("result") if isinstance(group, dict) else None
    if type(raw.get("hitCount")) is not int or raw["hitCount"] != len(PMIDS):
        raise Rejected("unchecked_europe_hit_count")
    if not isinstance(rows, list) or len(rows) != len(PMIDS):
        raise Rejected("unchecked_europe_row_count")
    result = {}
    seen_doi = set()
    for r in rows:
        if not isinstance(r, dict):
            raise Rejected("unchecked_europe_row_schema")
        i = r.get("id")
        published = checked_date(r.get("firstPublicationDate"))
        d = doi(r.get("doi"))
        if (not isinstance(i, str) or i not in PMIDS or i in result or
                r.get("source") != "MED" or not d or d in seen_doi or not published or
                (r.get("pmid") is not None and r["pmid"] != i)):
            raise Rejected("unchecked_europe_identity_or_date")
        p = approved_id(r.get("pmcid"), r"PMC[1-9][0-9]{0,9}")
        if r.get("pmcid") is not None and p is None:
            raise Rejected("unchecked_europe_pmcid")
        raw_type = r.get("pubType")
        explicit_notice = isinstance(raw_type, str) and "retract" in raw_type.casefold()
        result[i] = {
            "pmid": i, "pmcid": p, "doi": d, "first_publication_date": published,
            "status": "retraction_signal" if explicit_notice else "bibliographic_identity_verified",
            "retraction": "explicit_signal" if explicit_notice else "not_assessed_from_lite",
        }
        seen_doi.add(d)
    if set(result) != set(PMIDS):
        raise Rejected("unchecked_europe_id_set")
    present = [row["pmcid"] for row in result.values() if row["pmcid"]]
    if len(set(present)) != len(present):
        raise Rejected("unchecked_europe_pmcid_collision")
    return result


def pmc_version(data, pmcid):
    # This is only the S3 listing envelope, not an article XML fetch.
    try:
        source = data.decode("utf-8-sig")
        if "<!doctype" in source.lower() or "<!entity" in source.lower():
            raise Rejected("unchecked_list_schema")
        root = ET.fromstring(source)
    except (UnicodeDecodeError, ET.ParseError):
        raise Rejected("unchecked_list_schema") from None
    tag = lambda key: S3_NS + key

    def one(name):
        matches = root.findall(tag(name))
        if len(matches) != 1:
            raise Rejected("unchecked_list_schema")
        return matches[0].text

    if (root.tag != tag("ListBucketResult") or one("Name") != "pmc-oa-opendata" or
            one("Prefix") != f"{pmcid}." or one("Delimiter") != "/"):
        raise Rejected("unchecked_list_identity")
    if one("IsTruncated") != "false" or root.findall(tag("NextContinuationToken")):
        raise Rejected("unchecked_list_truncated")
    dirs = root.findall(tag("CommonPrefixes"))
    if root.findall(tag("Contents")) or one("KeyCount") != str(len(dirs)):
        raise Rejected("unchecked_list_schema")
    if not dirs:
        raise Rejected("unchecked_no_version_listed")
    if len(dirs) != 1:
        raise Rejected("unchecked_ambiguous_version")
    names = dirs[0].findall(tag("Prefix"))
    folder = names[0].text if len(names) == 1 else None
    m = re.fullmatch(re.escape(pmcid) + r"\.([1-9][0-9]{0,4})/", folder or "")
    if not m:
        raise Rejected("unchecked_list_version")
    return int(m.group(1))


def tri(value):
    if value is True or (isinstance(value, str) and value.lower() == "yes"):
        return True
    if value is False or (isinstance(value, str) and value.lower() == "no"):
        return False
    return None


def clean_license(value):
    if not isinstance(value, str):
        return None
    value = value.strip().upper().replace("CC-", "CC ", 1).replace("CC 0", "CC0", 1)
    return value if value in LICENSES else None


def article_meta(data, pmcid, version, refs):
    r = strict_json(data)
    if not isinstance(r, dict):
        raise Rejected("unchecked_pmc_json_schema")
    id_str = r.get("pmid")
    if type(id_str) is int:
        id_str = str(id_str)
    ref = refs.get(id_str) if isinstance(id_str, str) else None
    v = r.get("version")
    same_ver = (type(v) is int and v == version) or (isinstance(v, str) and v == str(version))
    if (r.get("pmcid") != pmcid or not same_ver or not ref or
            ref["doi"] != doi(r.get("doi")) or ref["pmcid"] not in (None, pmcid) or
            any(row["pmcid"] == pmcid and row["pmid"] != id_str for row in refs.values())):
        raise Rejected("unchecked_pmc_identity_mismatch")
    retracted = tri(r.get("is_retracted"))
    manuscript = tri(r.get("is_manuscript"))
    opened = tri(r.get("is_pmc_openaccess"))
    license_code = clean_license(r.get("license_code"))
    bound_both = ref["pmcid"] == pmcid
    raw_ms = r.get("manuscript_id", r.get("nihmsid"))
    ms = approved_id(raw_ms, r"NIHMS[1-9][0-9]{0,9}")
    if retracted is True or ref["retraction"] == "explicit_signal":
        state = "not_eligible_retraction_signal"
    elif (retracted is None or manuscript is None or opened is None or not bound_both or
          (pmcid == "PMC8166422" and ms is not None and ms != "NIHMS1604787")):
        state = "unchecked_version_status_or_cross_identity"
    elif opened is True and license_code in {"CC0", "CC BY", "CC BY-SA"}:
        state = "license_metadata_candidate_review_terms_before_use"
    elif manuscript is True and license_code == "TDM":
        state = "tdm_only_review_terms_no_redistribution_assumed"
    elif opened is True and license_code in LICENSES - {"TDM"}:
        state = "license_restrictions_review_before_use"
    else:
        state = "unchecked_full_text_rights"
    return {
        "pmcid": pmcid, "version": version, "pmid": id_str, "doi": ref["doi"],
        "status": state, "cross_pmcid": "matched" if bound_both else "not_exposed_by_lite",
        "pmc_open_access_subset": opened, "is_author_manuscript": manuscript,
        "is_retracted_by_pmc_version_metadata": retracted, "license_code": license_code,
        "nihms_id": ms,
        "expected_nihms_id_check": (
            "unchecked_not_exposed" if ms is None else
            ("matched" if ms == "NIHMS1604787" else "does_not_match")
        ) if pmcid == "PMC8166422" else "not_applicable",
    }


class ApprovedTransport:
    def __init__(self):
        self.attempted = set()
        self.resolved_versions = {}

    def __call__(self, purpose, pmcid=None, version=None):
        token = (purpose, pmcid)
        if len(self.attempted) >= 5 or token in self.attempted:
            raise Rejected("unchecked_request_budget")
        if purpose == "europe" and pmcid is None and version is None:
            host, path, types = EU, EU_PATH, {"application/json"}
        elif purpose == "list" and version is None:
            host, path, types = PMC, pmc_list_path(pmcid), {"application/xml", "text/xml"}
        elif purpose == "metadata" and pmcid in self.resolved_versions and version == self.resolved_versions[pmcid]:
            host, path, types = PMC, pmc_json_path(pmcid, version), {"application/json", "application/octet-stream"}
        else:
            raise Rejected("unchecked_unapproved_route")
        self.attempted.add(token)
        conn = http.client.HTTPSConnection(host, timeout=9, context=ssl.create_default_context())
        try:
            conn.request("GET", path, headers={"Accept-Encoding": "identity", "Connection": "close"})
            response = conn.getresponse()
            if response.status != 200:  # no redirect, no retry, no response body reuse
                raise Rejected("unchecked_http_" + str(response.status))
            if response.headers.get_content_type() not in types:
                raise Rejected("unchecked_content_type")
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise Rejected("unchecked_body_budget")
            if purpose == "list":
                self.resolved_versions[pmcid] = pmc_version(data, pmcid)
            return data
        except (OSError, http.client.HTTPException):
            raise Rejected("unchecked_transport_error") from None
        finally:
            conn.close()


def run(request):
    try:
        refs = europe_rows(request("europe"))
    except Rejected as exc:
        # Without the whole MED batch there is no independent identity to join.
        return {"europe_pmc": {"status": str(exc), "records": []},
                "pmc_versions": [{"pmcid": i, "status": "unchecked_no_bibliographic_batch"} for i in PMCIDS]}
    output = {"europe_pmc": {"status": "four_exact_med_records_matched",
                              "records": [refs[i] for i in PMIDS]}, "pmc_versions": []}
    for pmcid in PMCIDS:
        version = None
        try:
            version = pmc_version(request("list", pmcid), pmcid)
            output["pmc_versions"].append(article_meta(request("metadata", pmcid, version), pmcid, version, refs))
        except Rejected as exc:
            output["pmc_versions"].append({"pmcid": pmcid, "version": version, "status": str(exc)})
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live", action="store_true", required=True, help="perform bounded metadata-only preflight")
    cli.parse_args()
    transport = ApprovedTransport()
    summary = run(transport)
    summary["https_request_attempts"] = len(transport.attempted)
    print(json.dumps(summary, indent=2, ensure_ascii=True))
