"""Download exactly one archived ZIP; do not interpret XML in the online stage."""

import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path

HOST = "https://dailymed.nlm.nih.gov/dailymed/"
URLS = (
    HOST + "getFile.cfm?type=zip&setid=6fa682c9-a312-4932-9831-f286908660ee&version=46",
    HOST + "getArchivalFile.cfm?archive_id=988631",
)
LIMIT = 32 * 1024 * 1024


class FixedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if newurl not in URLS:
            raise ValueError("unapproved redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch() -> bytes:
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), FixedRedirect())
    for url in URLS:
        try:
            with client.open(url, timeout=35) as response:
                if response.status != 200 or response.url not in URLS:
                    raise ValueError("unexpected response")
                body = response.read(LIMIT + 1)
                if len(body) > LIMIT or not body.startswith(b"PK\x03\x04"):
                    raise ValueError("invalid bounded ZIP")
                print("source", response.url, "bytes", len(body),
                      "zip_sha256", hashlib.sha256(body).hexdigest())
                return body
        except (ValueError, OSError, urllib.error.URLError) as exc:
            print("source_unavailable", url, type(exc).__name__, getattr(exc, "code", None))
    raise SystemExit("The approved version is unavailable; no latest fallback")


if __name__ == "__main__":
    with Path(sys.argv[1]).open("xb") as target:
        target.write(fetch())
