"""
FacultyAdvance AI — service shell.

Deployed empty on day one so that the deployment pipeline is proven before there
is an application to lose. Every later deploy is a redeploy of something that
already works.
"""
import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

app = FastAPI(title="FacultyAdvance AI", version="0.1.0")

DATA_DIR = Path(os.environ.get("DATA_DIR", "facultyadvance_data"))


@app.get("/")
def index():
    """The single page. Plain HTML and vanilla JS: no build step to fail on stage."""
    page = Path(__file__).parent / "static" / "index.html"
    if not page.exists():
        raise HTTPException(404, "UI not present.")
    return FileResponse(page)


@app.get("/api/faculty")
def faculty_list():
    """The six synthetic faculty, for the selector."""
    import pandas as pd
    path = DATA_DIR / "faculty.csv"
    if not path.exists():
        raise HTTPException(503, "faculty.csv not mounted in this container.")
    fac = pd.read_csv(path)
    fac = fac.where(fac.notna(), None)
    return fac[["faculty_id", "faculty_name", "current_rank", "target_rank", "academic_track",
                "subspecialty", "distinction_area_sought", "com_portfolio_required"]].to_dict("records")


@app.get("/health")
def health():
    """Liveness probe. App Runner and Lightsail both poll this."""
    return {"status": "ok", "service": "facultyadvance-ai"}


@app.get("/readiness")
def readiness():
    """What the container can actually see. Useful the first time it runs in the cloud."""
    ris = DATA_DIR / "ris_exams.csv.gz"
    return {
        "data_dir": str(DATA_DIR),
        "ris_export_present": ris.exists(),
        "dicom_instances": len(list((DATA_DIR / "dicom").glob("*.dcm"))) if (DATA_DIR / "dicom").is_dir() else 0,
        # Presence only. The key itself is never returned, logged or echoed.
        "siim_key_configured": bool(os.environ.get("SIIM_API_KEY")),
    }


@app.get("/api/policy/search")
def policy_search(q: str, k: int = 5, level: str | None = None):
    """Retrieval over the UF promotion corpus. Returns passages verbatim with the
    document they came from, so every downstream claim can be checked."""
    from app.policy import get_index
    ix = get_index()
    if not ix.ready:
        raise HTTPException(503, "Policy corpus not present. Run fetch_policy_corpus.py.")
    return {"query": q, "corpus": ix.stats(), "hits": ix.search(q, k=k, level=level)}


@app.get("/api/scholarship/search")
def scholarship_search(family: str, given: str = ""):
    """Candidate ORCID iDs for a name. Several candidates is the honest answer when a
    surname is ambiguous — the user picks rather than this guessing."""
    from app.scholarship import resolve_orcid
    try:
        return {"query": {"family": family, "given": given}, "candidates": resolve_orcid(family, given)}
    except Exception as e:
        raise HTTPException(502, f"ORCID lookup failed: {type(e).__name__}")


@app.get("/api/scholarship/{orcid}")
def scholarship(orcid: str):
    """The scholarship sections of the dossier, built from public identifiers. No CV."""
    from app.scholarship import dossier_sections
    try:
        return dossier_sections(orcid, email=os.environ.get("CONTACT_EMAIL"))
    except Exception as e:
        raise HTTPException(502, f"Could not build from ORCID {orcid}: {type(e).__name__}")


# Parsed biosketches are held in the process and nowhere else: no file is written, no
# database row is created, and a restart discards them. A biosketch is personal data.
_BIOSKETCH: dict[str, dict] = {}


@app.post("/api/biosketch/{faculty_id}")
async def biosketch_upload(faculty_id: str, file: UploadFile = File(...)):
    """Read an NIH biosketch the faculty member already has and keep the parsed
    sections in memory for this faculty_id. Nothing is written to disk."""
    from app.biosketch import parse
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "Biosketch larger than 8 MB; that is not a biosketch.")
    try:
        parsed = parse(data, file.filename or "upload")
    except Exception as e:
        raise HTTPException(422, f"Could not read this file: {type(e).__name__}")
    _BIOSKETCH[faculty_id] = parsed
    return parsed


@app.delete("/api/biosketch/{faculty_id}")
def biosketch_forget(faculty_id: str):
    """Drop the parsed biosketch. Offered because the user should be able to."""
    return {"removed": _BIOSKETCH.pop(faculty_id, None) is not None}


@app.get("/api/readiness/{faculty_id}")
def readiness_assessment(faculty_id: str, orcid: str | None = None,
                         supplement: bool = False, research: bool = True):
    """Confront the derived portfolio with the elements the COM requires."""
    import pandas as pd
    from app.policy import get_index
    from app.readiness import assess

    fac_path = DATA_DIR / "faculty.csv"
    if not fac_path.exists():
        raise HTTPException(503, "faculty.csv not mounted in this container.")
    fac = pd.read_csv(fac_path)
    row = fac[fac.faculty_id == faculty_id]
    if row.empty:
        raise HTTPException(404, f"No faculty member {faculty_id}.")
    faculty = row.iloc[0].where(row.iloc[0].notna(), None).to_dict()
    portfolio = portfolio_endpoint(faculty_id)
    import json as _json
    portfolio = _json.loads(portfolio.body)
    scholarship_data = None
    research_data = None
    if orcid:
        from app.scholarship import dossier_sections, orcid_works
        try:
            scholarship_data = dossier_sections(orcid, email=os.environ.get("CONTACT_EMAIL"))
        except Exception as e:
            scholarship_data = {"error": f"{type(e).__name__}"}
        if research:
            research_data = _research_for(orcid)
    supp = None
    if supplement:
        import json as _j
        path = DATA_DIR / "dossier_supplements" / f"{faculty_id}.json"
        if path.exists():
            supp = _j.loads(path.read_text())
    return assess(faculty, portfolio, index=get_index(), scholarship=scholarship_data,
                  biosketch=_BIOSKETCH.get(faculty_id), supplement=supp,
                  research=research_data)


def _research_for(orcid: str) -> dict:
    """The research layer: authorship position, citations, federal funding.

    Kept behind one helper because both the readiness assessment and the standalone
    endpoint need it, and because the Crossref pass is the slowest call in the service.
    """
    from app.scholarship import orcid_works
    from app.research import profile as research_profile

    try:
        prof = orcid_works(orcid)
    except Exception as e:
        return {"error": f"{type(e).__name__}", "detail": str(e)[:160]}
    name = (prof.get("name") or "").strip()
    parts = name.split()
    family = parts[-1] if parts else ""
    given = parts[0] if len(parts) > 1 else None
    try:
        return research_profile(prof, family=family, given=given)
    except Exception as e:
        return {"error": f"{type(e).__name__}", "detail": str(e)[:160]}


@app.get("/api/research/{orcid}")
def research_endpoint(orcid: str):
    """Authorship position, citation counts and federal funding, from public sources."""
    out = _research_for(orcid)
    if out.get("error") and not out.get("authorship"):
        raise HTTPException(502, f"Could not assemble a research profile: {out['error']}")
    return out


@app.get("/api/dossier/{faculty_id}")
def dossier_supplement(faculty_id: str):
    """What the candidate and the chair submit — the elements no system holds."""
    import json as _j
    path = DATA_DIR / "dossier_supplements" / f"{faculty_id}.json"
    if not path.exists():
        raise HTTPException(404, f"No supplement on file for {faculty_id}.")
    return _j.loads(path.read_text())


@app.get("/api/portfolio/{faculty_id}")
def portfolio_endpoint(faculty_id: str):
    """Clinical and educational evidence derived from the RIS export.

    This is the endpoint the imaging evidence layer grows into. It reads the
    local export today; once the SIIM loader has run it reads the same facts
    back over FHIR and DICOMweb.
    """
    import pandas as pd

    ris_path = DATA_DIR / "ris_exams.csv.gz"
    if not ris_path.exists():
        raise HTTPException(503, "RIS export not mounted in this container.")
    ris = pd.read_csv(ris_path)
    d = ris[ris.faculty_id == faculty_id]
    if d.empty:
        raise HTTPException(404, f"No exams for faculty_id {faculty_id}.")
    return JSONResponse({
        "faculty_id": faculty_id,
        "window": {"from": d.exam_datetime.min(), "to": d.exam_datetime.max()},
        "scope_of_practice": {
            "exams": int(len(d)),
            "wrvu": round(float(d.wrvu.sum())),
            "modality_mix_pct": (d.modality.value_counts(normalize=True) * 100).round(1).to_dict(),
            "complex_pct": round(100 * float((d.complexity == "complex").mean()), 1),
            "nights_weekends_pct": round(100 * float(d["shift"].isin(["night", "weekend"]).mean()), 1),
        },
        "quality_of_care_metrics": {
            "structured_report_pct": round(100 * float(d.structured_report.mean()), 1),
            "rads_lexicon_pct": round(100 * float(d.rads_lexicon.notna().mean()), 1),
            "peer_reviews_submitted": int(d.peer_review_submitted.sum()),
            "median_turnaround_min": round(float(d.turnaround_minutes.median())),
        },
        "educational_evidence": {
            "resident_cases": int(d.resident_involved.sum()),
            "teaching_attestations": int(d.teaching_attestation.sum()),
            "distinct_residents": int(d.resident_id.dropna().nunique()),
            "teaching_file_cases": int(d.teaching_file_contributed.sum()),
        },
        "not_derivable_from_imaging_systems": [
            "interdisciplinary evaluations", "patient satisfaction scores",
            "commitment to ongoing growth in clinical performance", "clinical leadership",
            "professional contributions", "awards and honors",
            "annual letters of evaluation", "the Chair's letter",
        ],
        "not_applicable": {
            "clinical referrals":
                "The COM Clinical Portfolio template excuses hospital-based practices, "
                "naming radiologists, from this element.",
        },
    })
