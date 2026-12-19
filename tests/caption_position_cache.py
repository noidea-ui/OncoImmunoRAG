"""Offline proof of bounded, verified-snapshot, caption-position-only memoization."""

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from time import perf_counter
import re

import pdfplumber

from scripts.pdf_grid_on_demand import MAX_BYTES, candidate
from tests.replay_explicit_caption_page_synthetic import CaptionShapeIndex
from tests.replay_fda_auto_page import K, PageRank, trusted_page_texts
from tests.replay_fda_caption_keys_once import physical_lines


SCOPE_PART = re.compile(r"[A-Za-z0-9._-]{1,64}")
DIGEST = re.compile(r"[a-f0-9]{64}")
LABEL = re.compile(r"[0-9]{1,4}[A-Z]?")
PROFILES = {"physical-line-default":3,"physical-line-wide-gap":6}
EXTRACTOR_REV = "physical-lines-caption-shape-r1"


@dataclass(frozen=True)
class Pin:
    report: str
    version: str
    expected_digest: str
    expected_pages: int


@dataclass(frozen=True)
class VerifiedKey:
    digest: str
    scope: tuple[str,str]
    pages: int
    profile: str
    x_tolerance: int
    package_version: str
    revision: str


@dataclass(frozen=True)
class CaptionPositions:
    """No page texts, PdfReader, raw bytes or table contents retained."""

    complete: bool
    rows: tuple[tuple[str,tuple[tuple[int,int], ...]], ...]

    def detached_index(self,key):
        index = CaptionShapeIndex([],scope=key.scope,expected_page_count=key.pages)
        index.complete = self.complete
        index.label_positions = {label:list(positions) for label,positions in self.rows}
        return index


class CaptionCache:
    def __init__(self, *, capacity=2, position_limit=8):
        if type(capacity) is not int or not 1 <= capacity <= 8:
            raise ValueError("Invalid cache capacity")
        if type(position_limit) is not int or not 1 <= position_limit <= 512:
            raise ValueError("Invalid cache position limit")
        self._capacity = capacity
        self._position_limit = position_limit
        self._entries = OrderedDict()

    def get(self,key):
        found = self._entries.get(key)
        if found is not None:
            self._entries.move_to_end(key)
        return found

    def remember(self,key,index):
        if not index.complete or index.scope != key.scope:
            return False
        if sum(map(len,index.label_positions.values())) > self._position_limit:
            return False
        rows = []
        for label,positions in index.label_positions.items():
            if LABEL.fullmatch(label) is None:
                raise ValueError("Invalid caption identifier")
            if any(type(p) is not int or type(n) is not int or not 1 <= p <= key.pages or n < 1
                   for p,n in positions):
                raise ValueError("Invalid caption ordinal metadata")
            rows.append((label,tuple((p,n) for p,n in positions)))
        self._entries[key] = CaptionPositions(True,tuple(rows))
        self._entries.move_to_end(key)
        while len(self._entries) > self._capacity:
            self._entries.popitem(last=False)
        return True

    def keys(self):
        return tuple(self._entries)


def verified_key(data,pin,requested_scope,profile):
    bound = (pin.report,pin.version)
    if (type(requested_scope) is not tuple or bound != requested_scope
            or any(not isinstance(part,str) or SCOPE_PART.fullmatch(part) is None for part in bound)):
        raise ValueError("Unbound report or version")
    if (not isinstance(profile,str) or profile not in PROFILES or type(pin.expected_pages) is not int or pin.expected_pages < 1
            or not isinstance(pin.expected_digest,str) or DIGEST.fullmatch(pin.expected_digest) is None
            or type(data) is not bytes or len(data)>MAX_BYTES or not data.startswith(b"%PDF-")):
        raise ValueError("Unsupported profile or snapshot pin")
    digest = sha256(data).hexdigest()
    if digest != pin.expected_digest:
        raise ValueError("Snapshot bytes do not match pin")
    return VerifiedKey(digest,bound,pin.expected_pages,profile,PROFILES[profile],pdfplumber.__version__,EXTRACTOR_REV)


def _full_physical_lines(data,key):
    if key.profile == "physical-line-default":
        return physical_lines(data,key.pages)  # previous exact extractor
    with pdfplumber.open(BytesIO(data)) as doc:
        if len(doc.pages)!=key.pages or [p.page_number for p in doc.pages] != list(range(1,key.pages+1)):
            raise ValueError("Physical-line inventory did not match the fixed snapshot")
        return [
            "\n".join(line["text"] for line in page.extract_text_lines(
                layout=False,return_chars=False,x_tolerance=key.x_tolerance))
            for page in doc.pages
        ]


@dataclass
class CallCounter:
    physical_extractor_calls: int = 0


def route(data, pin, scope, profile, query, *, cache, counter):
    key = verified_key(data,pin,scope,profile)
    # Exact same baseline, never cached: verifies actual physical page count
    # and parses shared BM25 input. The optimization is only the physical-line scan.
    raw = trusted_page_texts(data,key.digest,key.pages)
    baseline = PageRank(raw).rank(query)
    started = perf_counter()
    saved = None if cache is None else cache.get(key)
    extraction_ms = None
    if saved is not None:
        index = saved.detached_index(key)
        path = "hit"
    else:
        started_extractor = perf_counter()
        counter.physical_extractor_calls += 1
        lines = _full_physical_lines(data,key)
        extraction_ms = round((perf_counter()-started_extractor)*1000,3)
        index = CaptionShapeIndex(lines,scope=key.scope,expected_page_count=key.pages)
        path = "off" if cache is None else "miss_cached" if cache.remember(key,index) else "miss_no_store"
    index_wall_ms = round((perf_counter()-started)*1000,3)

    pages,priority = index.rank_with_promotion(baseline,query,requested_scope=scope)
    if len(pages)>K or any(type(p) is not int or p<1 or p>key.pages for p in pages):
        raise ValueError("Candidate page budget violated")
    # Call the same existing geometry inspector for every chosen page.
    # Kept only in this result, never in the metadata cache.
    stable = {"scope":list(scope),"pages":pages,"priority":priority,
              "regions":[candidate(data,key.digest,p) for p in pages]}
    metrics = {"path":path,"physical_extract_ms":extraction_ms,"cache_index_wall_ms":index_wall_ms}
    return stable,metrics
