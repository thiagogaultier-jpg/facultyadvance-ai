"""
research.py — the scholarly record, measured instead of asserted.

The first version of this service read an ORCID iD and reported how many works it
held. That is a count of rows, not an account of a research career, and a promotion
committee would not accept it. This module adds the three things a committee actually
reads, each from a public source that can be checked by hand:

  * authorship position — first, last or middle, from Crossref author lists, matched
    on the ORCID iD the publisher deposited where it exists and on family name where
    it does not;
  * citation counts and h-index — from Crossref `is-referenced-by-count`;
  * federally administered research funding — from NIH RePORTER.

What it still refuses to do is judge the research. There is no quality score here, no
ranking of one faculty member against another, no predicted outcome. Citation counts
are reported with the boundary of their source attached, because a number whose
provenance is hidden is worse than no number. For subspecialty-normalised standing the
service points at the published percentile calculators of Yousem and Radmard rather
than rebuilding them from data we have no licence to redistribute.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import Counter

CROSSREF = "https://api.crossref.org/works"
REPORTER = "https://api.reporter.nih.gov/v2/projects/search"
PERCENTILE_RESOURCE = {
    "name": "Radiology subspecialty academic percentile calculators",
    "authors": "Yousem DM, Radmard M",
    "citation": "AJR Am J Roentgenol 2026;227(1):e2634752",
    "doi": "10.2214/AJR.26.34752",
    "url": "https://github.com/dyousem1/radiology_calculators",
    "why": ("Normalises a faculty member's output against peers in the same radiology "
            "subspecialty and rank. This service deep-links it rather than reproducing "
            "it: the underlying data is Scopus-derived and the repository declares no "
            "licence."),
}
_UA = {"User-Agent": "FacultyAdvance-AI/1.0 (RSNA 2026 hackathon; research use)"}
_CACHE: dict[str, dict] = {}


def _post_json(url: str, body: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={**_UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _crossref_batch(dois: list[str], timeout: int = 90) -> list[dict]:
    """Crossref takes a comma-separated doi filter, so works arrive in batches."""
    flt = ",".join("doi:" + d for d in dois)
    url = (f"{CROSSREF}?rows={len(dois)}"
           "&select=DOI,author,is-referenced-by-count,issued,container-title,type&filter="
           + urllib.parse.quote(flt, safe=":,"))
    with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=timeout) as r:
        return json.loads(r.read())["message"]["items"]


def crossref_records(dois: list[str], batch: int = 20, retries: int = 3) -> dict[str, dict]:
    """Resolve DOIs to Crossref metadata. Partial resolution is normal and is reported."""
    out: dict[str, dict] = {}
    for start in range(0, len(dois), batch):
        chunk = dois[start:start + batch]
        for attempt in range(retries):
            try:
                for item in _crossref_batch(chunk):
                    out[item["DOI"].lower()] = item
                break
            except Exception:
                time.sleep(1.0 * (attempt + 1))
        time.sleep(0.3)
    return out


def _is_author(entry: dict, orcid: str, family: str) -> tuple[bool, bool]:
    """(matched, matched_on_orcid) — the ORCID path is the one we trust."""
    deposited = (entry.get("ORCID") or "").rstrip("/").split("/")[-1]
    if deposited and orcid and deposited == orcid:
        return True, True
    fam = (entry.get("family") or "").strip().lower()
    return (bool(fam) and bool(family) and fam == family.lower()), False


def bibliometrics(records: dict[str, dict], orcid: str, family: str,
                  recent_years: int = 5, this_year: int | None = None) -> dict:
    this_year = this_year or time.gmtime().tm_year
    cutoff = this_year - recent_years + 1
    place = Counter()
    by_year = Counter()
    lead_by_year = Counter()
    venues = Counter()
    cites: list[int] = []
    on_orcid = 0
    top: list[tuple[int, str, str, int | None]] = []

    for doi, item in records.items():
        authors = item.get("author") or []
        year = ((item.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        count = item.get("is-referenced-by-count", 0) or 0
        cites.append(count)
        if year:
            by_year[year] += 1
        title = (item.get("container-title") or [None])[0]
        if title:
            venues[title] += 1
        top.append((count, doi, title or "", year))

        if not authors:
            place["no author list deposited"] += 1
            continue
        hits = [(i, _is_author(a, orcid, family)) for i, a in enumerate(authors)]
        mine = [(i, by_id) for i, (ok, by_id) in hits if ok]
        if not mine:
            place["author not located"] += 1
            continue
        if any(by_id for _, by_id in mine):
            on_orcid += 1
        idx = mine[0][0]
        label = "first" if idx == 0 else ("last" if idx == len(authors) - 1 else "middle")
        place[label] += 1
        if label in ("first", "last") and year:
            lead_by_year[year] += 1

    cites.sort(reverse=True)
    h_index = sum(1 for i, c in enumerate(cites) if c >= i + 1)
    resolved = place["first"] + place["last"] + place["middle"]
    lead = place["first"] + place["last"]
    top.sort(reverse=True)

    return {
        "works_with_crossref_metadata": len(records),
        "authorship": {
            "first author": place["first"],
            "last author": place["last"],
            "middle author": place["middle"],
            "author not located in the deposited list": place["author not located"],
            "no author list deposited": place["no author list deposited"],
            "resolved": resolved,
            "first or last": lead,
            "first or last, share of resolved": round(lead / resolved, 3) if resolved else None,
            "matched on a deposited ORCID iD": on_orcid,
        },
        "citations": {
            "total": sum(cites),
            "h_index": h_index,
            "most cited single work": cites[0] if cites else 0,
            "top works": [
                {"citations": c, "doi": d, "venue": v, "year": y} for c, d, v, y in top[:5]
            ],
        },
        "recency": {
            "window": f"{cutoff}-{this_year}",
            "works in window": sum(v for k, v in by_year.items() if k and k >= cutoff),
            "first or last author in window": sum(
                v for k, v in lead_by_year.items() if k and k >= cutoff),
        },
        "by_year": {str(y): by_year[y] for y in sorted(by_year) if y and y >= this_year - 11},
        "principal venues": [{"venue": v, "works": n} for v, n in venues.most_common(6)],
    }


def nih_funding(family: str, given: str | None = None, limit: int = 50) -> dict:
    """US federally administered awards. Silence here is not absence of funding."""
    pi: dict = {"last_name": family}
    if given:
        pi["first_name"] = given
    body = {
        "criteria": {"pi_names": [pi]},
        "include_fields": ["ProjectNum", "ProjectTitle", "FiscalYear", "AwardAmount",
                           "AgencyIcAdmin", "ActivityCode", "PrincipalInvestigators"],
        "limit": limit,
    }
    try:
        payload = _post_json(REPORTER, body)
    except Exception as exc:
        return {"source": "NIH RePORTER", "error": f"{type(exc).__name__}", "detail": str(exc)[:160]}

    results = payload.get("results") or []
    years = sorted({r.get("fiscal_year") for r in results if r.get("fiscal_year")})
    items = [
        {
            "project": r.get("project_num"),
            "title": (r.get("project_title") or "").strip(),
            "fiscal_year": r.get("fiscal_year"),
            "agency": (r.get("agency_ic_admin") or {}).get("abbreviation"),
            "activity_code": r.get("activity_code"),
            "award_amount": r.get("award_amount"),
        }
        for r in sorted(results, key=lambda x: x.get("fiscal_year") or 0, reverse=True)
    ]
    return {
        "source": "NIH RePORTER",
        "matched_on": "principal investigator name",
        "project_records": (payload.get("meta") or {}).get("total", len(results)),
        "distinct_project_numbers": len({i["project"].split("-")[0] for i in items if i["project"]}),
        "fiscal_years": f"{years[0]}-{years[-1]}" if years else None,
        "total_awarded_in_matched_records": sum(i["award_amount"] or 0 for i in items),
        "items": items[:8],
    }


def profile(scholarship: dict, family: str, given: str | None = None,
            with_funding: bool = True) -> dict:
    """Assemble the research layer from an already-resolved ORCID profile."""
    orcid = scholarship.get("orcid") or ""
    key = f"{orcid}|{family}|{given}|{with_funding}"
    if key in _CACHE:
        return _CACHE[key]

    dois = sorted({
        (w.get("doi") or "").lower().strip()
        for w in (scholarship.get("works") or [])
        if w.get("doi")
    })
    records = crossref_records(dois) if dois else {}
    out = {
        "orcid": orcid,
        "dois_on_the_orcid_record": len(dois),
        "resolved_in_crossref": len(records),
        **bibliometrics(records, orcid, family),
        "peer_comparison": PERCENTILE_RESOURCE,
        "sources": [
            "ORCID public API — which works belong to this person",
            "Crossref REST API — author lists, citation counts, venues, dates",
            "NIH RePORTER v2 — federally administered research awards",
        ],
        "caveats": [
            ("Citation counts come from Crossref, which counts only references deposited "
             "with Crossref by the citing publisher. They are a floor, and they are lower "
             "than the Scopus or Web of Science figure for the same work. Use them for "
             "shape, not for a cut-off."),
            ("The h-index is reported because promotion packets routinely carry one, not "
             "because it measures the worth of a body of work. It rewards volume and age "
             "and it is not comparable across subspecialties."),
            (f"Authorship position was matched on a publisher-deposited ORCID iD for "
             f"part of the record and on family name for the rest; a common surname can "
             f"therefore be over-counted. The two figures are reported separately."),
            ("Research quality is not assessed. Nothing here reads a paper, judges a "
             "finding or weighs a journal. These are counts, and a committee reads them "
             "alongside the work itself."),
        ],
    }
    if with_funding and family:
        out["funding"] = nih_funding(family, given)
        out["caveats"].append(
            "NIH RePORTER holds awards administered by NIH and the other agencies that "
            "report to it. Foundation, society, industry, intramural, departmental and "
            "non-US funding do not appear there, so an empty result is not evidence that "
            "a faculty member is unfunded — it means the dossier has to carry that.")
    _CACHE[key] = out
    return out
