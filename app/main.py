"""
FacultyAdvance AI — service shell.

Deployed empty on day one so that the deployment pipeline is proven before there
is an application to lose. Every later deploy is a redeploy of something that
already works.
"""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI(title="FacultyAdvance AI", version="0.1.0")

DATA_DIR = Path(os.environ.get("DATA_DIR", "facultyadvance_data"))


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


@app.get("/api/portfolio/{faculty_id}")
def portfolio(faculty_id: str):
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
