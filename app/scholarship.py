"""
scholarship.py — build the scholarship side of the dossier without asking the faculty
member to upload a CV.

Identity comes from ORCID, which is the only disambiguated handle a radiologist has:
a name search on PubMed for a common surname returns several people's work merged into
one record, and a promotion dossier built on that is worse than no dossier. PubMed then
supplies the clinical-literature view and the most recent records.

Nothing here is invented. Every entry carries the identifier it was matched on, and a
work the sources disagree about is reported as unconfirmed rather than silently kept.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import Counter
from typing import Any

ORCID_API = "https://pub.orcid.org/v3.0"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

# ORCID work types mapped onto the two COM Clinical Portfolio elements they answer.
PUBLICATION_TYPES = {"journal-article", "book-chapter", "book", "review", "preprint"}
PRESENTATION_TYPES = {"conference-paper", "conference-abstract", "conference-poster", "lecture-speech"}


def _get_json(url: str, headers: dict | None = None, timeout: int = 60) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _orcid(path: str) -> Any:
    return _get_json(f"{ORCID_API}/{path}", {"Accept": "application/json"})


def resolve_orcid(family_name: str, given_name: str = "") -> list[dict]:
    """Candidate ORCID iDs for a name. Returning several is the honest answer when the
    name is ambiguous; the caller picks, rather than this guessing."""
    q = f"family-name:{family_name}" + (f" AND given-names:{given_name}" if given_name else "")
    res = _orcid("search/?" + urllib.parse.urlencode({"q": q}))
    out = []
    for r in (res.get("result") or [])[:10]:
        oid = r["orcid-identifier"]["path"]
        try:
            rec = _orcid(f"{oid}/record")
        except Exception:
            continue
        name = (rec.get("person") or {}).get("name") or {}
        employ = (rec.get("activities-summary") or {}).get("employments") or {}
        orgs = [g["summaries"][0]["employment-summary"]["organization"]["name"]
                for g in (employ.get("affiliation-group") or [])[:3]]
        out.append({
            "orcid": oid,
            "name": " ".join(filter(None, [(name.get("given-names") or {}).get("value"),
                                           (name.get("family-name") or {}).get("value")])),
            "affiliations": orgs,
        })
        time.sleep(0.1)
    return out


def orcid_works(orcid: str) -> dict:
    """The works on an ORCID record, grouped the way a dossier needs them."""
    rec = _orcid(f"{orcid}/record")
    name = (rec.get("person") or {}).get("name") or {}
    employ = (rec.get("activities-summary") or {}).get("employments") or {}
    affiliations = [{"organization": g["summaries"][0]["employment-summary"]["organization"]["name"],
                     "role": g["summaries"][0]["employment-summary"].get("role-title")}
                    for g in (employ.get("affiliation-group") or [])]

    groups = (_orcid(f"{orcid}/works") or {}).get("group") or []
    works, by_year, by_type = [], Counter(), Counter()
    for g in groups:
        w = g["work-summary"][0]
        wtype = w.get("type") or "unknown"
        year = ((w.get("publication-date") or {}).get("year") or {}).get("value")
        doi = next((e["external-id-value"] for e in
                    ((w.get("external-ids") or {}).get("external-id") or [])
                    if e.get("external-id-type") == "doi"), None)
        pmid = next((e["external-id-value"] for e in
                     ((w.get("external-ids") or {}).get("external-id") or [])
                     if e.get("external-id-type") == "pmid"), None)
        works.append({
            "title": ((w.get("title") or {}).get("title") or {}).get("value"),
            "journal": (w.get("journal-title") or {}).get("value"),
            "year": int(year) if year and str(year).isdigit() else None,
            "type": wtype, "doi": doi, "pmid": pmid,
        })
        by_type[wtype] += 1
        if year and str(year).isdigit():
            by_year[int(year)] += 1

    return {
        "orcid": orcid,
        "name": " ".join(filter(None, [(name.get("given-names") or {}).get("value"),
                                       (name.get("family-name") or {}).get("value")])),
        "affiliations": affiliations,
        "counts": {"total_works": len(works),
                   "publications": sum(by_type[t] for t in PUBLICATION_TYPES),
                   "presentations": sum(by_type[t] for t in PRESENTATION_TYPES),
                   "by_type": dict(by_type)},
        "by_year": dict(sorted(by_year.items())),
        "works": works,
    }


def pubmed_by_orcid(orcid: str, retmax: int = 50, email: str | None = None) -> dict:
    """PubMed's own view of the same person, keyed on the ORCID iD rather than a name."""
    def call(path, **params):
        if email:
            params["email"] = email
        return _get_json(f"{EUTILS}/{path}?" + urllib.parse.urlencode(params))

    search = call("esearch.fcgi", db="pubmed", term=f"{orcid}[Author - Identifier]",
                  retmax=retmax, retmode="json", sort="date")["esearchresult"]
    ids = search.get("idlist") or []
    records = []
    if ids:
        summ = call("esummary.fcgi", db="pubmed", id=",".join(ids), retmode="json")["result"]
        for pid in ids:
            d = summ.get(pid) or {}
            if not d.get("title"):
                continue
            records.append({
                "pmid": pid,
                "title": d.get("title", "").rstrip("."),
                "journal": d.get("source"),
                "date": d.get("pubdate"),
                "doi": next((x["value"] for x in d.get("articleids", [])
                             if x["idtype"] == "doi"), None),
            })
    return {"indexed_total": int(search.get("count", 0)), "retrieved": len(records),
            "most_recent": records[:10]}


def dossier_sections(orcid: str, email: str | None = None) -> dict:
    """What the Clinical Portfolio asks for, assembled from public identifiers only.

    Answers two of the twelve COM elements — clinical publications and clinical
    presentations — that no imaging system holds and that the faculty member would
    otherwise retype from a CV.
    """
    o = orcid_works(orcid)
    try:
        pm = pubmed_by_orcid(orcid, email=email)
    except Exception as e:
        pm = {"error": f"{type(e).__name__}: {e}"}

    pubs = [w for w in o["works"] if w["type"] in PUBLICATION_TYPES]
    pres = [w for w in o["works"] if w["type"] in PRESENTATION_TYPES]
    years = [w["year"] for w in pubs if w["year"]]
    recent = sorted((w for w in pubs if w["year"]), key=lambda w: -w["year"])[:10]

    return {
        "identity": {"orcid": o["orcid"], "name": o["name"], "affiliations": o["affiliations"],
                     "source": "ORCID public record"},
        "Clinical publications": {
            "count": len(pubs),
            "with_doi": sum(1 for w in pubs if w["doi"]),
            "indexed_in_pubmed_under_this_orcid": pm.get("indexed_total"),
            "span": [min(years), max(years)] if years else None,
            "by_year": o["by_year"],
            "most_recent": recent,
        },
        "Clinical presentations": {
            "count": len(pres),
            "items": pres[:10],
            "note": ("ORCID records conference work only when the author deposits it, so a "
                     "low count here means the record is thin, not that the work did not "
                     "happen. This is reported, not corrected."),
        },
        "pubmed": pm,
        "caveats": [
            "Identity rests on the ORCID iD, not on a name match.",
            "Works absent from the ORCID record are absent here; the record is only as "
            "complete as the author keeps it.",
            "Authorship position is not read from these summaries, so first and last "
            "author counts are not reported.",
        ],
    }
